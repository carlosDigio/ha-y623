"""Browse and play the SD card recordings.

Browsers cannot play MPEG-TS, so a segment is fetched from the camera only when
asked for and remuxed to MP4 inside Home Assistant. The video is copied; the
sound, if any, is converted to AAC.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
import shutil
import tempfile

from aiohttp import web

from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.media_player import MediaClass, MediaType
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import Y623Error
from .audio import RATE, extract_alaw
from .const import DOMAIN

PAGE = 50
KEEP = 3
NAME = re.compile(r"R\d{7}\.TS", re.IGNORECASE)


async def async_get_media_source(hass: HomeAssistant) -> Y623MediaSource:
    return Y623MediaSource(hass)


def _entries(hass: HomeAssistant):
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


def _coordinator(hass: HomeAssistant, entry_id: str):
    return next(
        (e.runtime_data for e in _entries(hass) if e.entry_id == entry_id), None
    )


def _folder(identifier: str | None, title: str, children=None) -> BrowseMediaSource:
    return BrowseMediaSource(
        domain=DOMAIN,
        identifier=identifier,
        media_class=MediaClass.DIRECTORY,
        media_content_type=MediaType.VIDEO,
        title=title,
        can_play=False,
        can_expand=True,
        children=children,
    )


class Y623MediaSource(MediaSource):
    name = "Grabaciones Y623"

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        parts = (item.identifier or "").split("/")
        if len(parts) != 3 or parts[1] != "rec" or not NAME.fullmatch(parts[2]):
            raise Unresolvable("Grabación desconocida")
        return PlayMedia(f"/api/y623/recording/{parts[0]}/{parts[2]}.mp4", "video/mp4")

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        if not item.identifier:
            return _folder(
                None, self.name, [_folder(e.entry_id, e.title) for e in _entries(self.hass)]
            )
        parts = item.identifier.split("/")
        coordinator = _coordinator(self.hass, parts[0])
        if coordinator is None:
            raise Unresolvable("Cámara no disponible")
        offset = int(parts[2]) if len(parts) == 3 and parts[1] == "older" else 0
        try:
            page = await coordinator.api.recordings(offset, PAGE)
        except Y623Error as err:
            raise Unresolvable(f"La cámara no responde: {err}") from err
        children = []
        for rec in page["items"]:
            when = dt_util.as_local(dt_util.utc_from_timestamp(rec["modified"]))
            suffix = " · grabando" if rec["active"] else ""
            children.append(
                BrowseMediaSource(
                    domain=DOMAIN,
                    identifier=f"{parts[0]}/rec/{rec['name']}",
                    media_class=MediaClass.VIDEO,
                    media_content_type="video/mp4",
                    title=f"{when:%d/%m/%Y %H:%M} ({rec['size'] / 1e6:.0f} MB){suffix}",
                    can_play=True,
                    can_expand=False,
                )
            )
        if offset + PAGE < page["total"]:
            children.append(_folder(f"{parts[0]}/older/{offset + PAGE}", "Anteriores"))
        return _folder(item.identifier, coordinator.config_entry.title, children)


class RecordingView(HomeAssistantView):
    """Serve one segment as MP4 (authenticated, signed URLs work)."""

    url = "/api/y623/recording/{entry_id}/{name}"
    name = "api:y623:recording"

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._lock = asyncio.Lock()  # the camera serves one download at a time
        self._dir: Path | None = None

    async def get(
        self, request: web.Request, entry_id: str, name: str
    ) -> web.StreamResponse:
        segment = name.removesuffix(".mp4")
        coordinator = _coordinator(self.hass, entry_id)
        if coordinator is None or not NAME.fullmatch(segment):
            return web.Response(status=404)
        async with self._lock:
            try:
                path = await self._fetch(coordinator, entry_id, segment)
            except Y623Error:
                return web.Response(status=502)
        return web.FileResponse(path, headers={"Content-Type": "video/mp4"})

    async def _fetch(self, coordinator, entry_id: str, segment: str) -> Path:
        run = self.hass.async_add_executor_job
        if self._dir is None:
            self._dir = Path(await run(tempfile.mkdtemp, None, "y623-"))
        target = self._dir / f"{entry_id}-{segment}.mp4"
        newest = (coordinator.data or {}).get("sd", {}).get("latest")
        if await run(target.exists) and segment != newest:
            return target
        source = target.with_suffix(".ts")
        part = target.with_suffix(".part")
        sound = target.with_suffix(".alaw")
        try:
            handle = await run(source.open, "wb")
            try:
                await coordinator.api.download(segment, handle)
            finally:
                await run(handle.close)
            audio_args = ()
            if await run(extract_alaw, source, sound):
                audio_args = (
                    "-f", "alaw", "-ar", str(RATE), "-ac", "1", "-i", str(sound),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "32k",
                )
            process = await asyncio.create_subprocess_exec(
                get_ffmpeg_manager(self.hass).binary,
                "-v", "error", "-y", "-i", str(source), *audio_args,
                "-c:v", "copy",
                "-movflags", "+faststart", "-f", "mp4", str(part),
            )
            if await process.wait():
                raise Y623Error("ffmpeg could not remux the segment")
            await run(part.replace, target)
        finally:
            await run(lambda: source.unlink(missing_ok=True))
            await run(lambda: part.unlink(missing_ok=True))
            await run(lambda: sound.unlink(missing_ok=True))
        await run(self._trim)
        return target

    def _trim(self) -> None:
        files = sorted(self._dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
        for old in files[:-KEEP]:
            old.unlink(missing_ok=True)
        if not files:
            shutil.rmtree(self._dir, ignore_errors=True)
