"""RTSP streams. Video only crosses the link while somebody is watching."""

from __future__ import annotations

import time

from homeassistant.components import ffmpeg
from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.stream import CONF_RTSP_TRANSPORT
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DEFAULT_RTSP_PORT, SIGNAL_DETECTION, STILL_CACHE_SECONDS
from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [Y623Camera(coordinator, "main"), Y623Camera(coordinator, "sub")]
    )


class Y623Camera(Y623Entity, Camera):
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator: Y623Coordinator, path: str) -> None:
        super().__init__(coordinator, f"camera_{path}")
        Camera.__init__(self)
        host = coordinator.config_entry.data[CONF_HOST]
        self._url = f"rtsp://{host}:{DEFAULT_RTSP_PORT}/{path}"
        self.stream_options[CONF_RTSP_TRANSPORT] = "tcp"
        self._attr_entity_registry_enabled_default = path == "main"
        self._image: bytes | None = None
        self._image_at = 0.0

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if not self._url.endswith("/main"):
            return

        @callback
        def grab() -> None:
            """Keep a picture of the detection while the phones are checked."""
            self.coordinator.config_entry.async_create_background_task(
                self.hass, self.async_camera_image(), "y623 detection still"
            )

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_DETECTION.format(self.coordinator.config_entry.entry_id),
                grab,
            )
        )

    @property
    def is_on(self) -> bool:
        return not self.cfg["privacy"]

    async def stream_source(self) -> str | None:
        return self._url if self.is_on else None

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        if not self.is_on:
            self._image = None
            return None
        # dashboards ask every few seconds; each still costs mobile data
        if (
            not self._image
            or self._image_at < self.coordinator.alert_at
            or time.monotonic() - self._image_at > STILL_CACHE_SECONDS
        ):
            started = time.monotonic()
            image = await ffmpeg.async_get_image(
                self.hass, f"-rtsp_transport tcp -i {self._url}"
            )
            if image:
                self._image, self._image_at = image, started
        return self._image
