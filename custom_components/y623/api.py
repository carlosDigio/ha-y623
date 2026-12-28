"""Client for y623d, the management API on the camera."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=15)


class Y623Error(Exception):
    """The camera could not be reached or rejected the request."""


class Y623AuthError(Y623Error):
    """The API token is not valid."""


class Y623Api:
    """Talk to y623d."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int, token: str
    ) -> None:
        self._session = session
        self._base = f"http://{host}:{port}"
        self._headers = {"Authorization": f"Bearer {token}"}

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with self._session.request(
                method,
                self._base + path,
                headers=self._headers,
                timeout=TIMEOUT,
                **kwargs,
            ) as resp:
                if resp.status == 401:
                    raise Y623AuthError("invalid token")
                if resp.status != 200:
                    raise Y623Error(f"HTTP {resp.status} for {path}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise Y623Error(str(err) or type(err).__name__) from err

    async def status(self) -> dict[str, Any]:
        """Return the whole camera state."""
        return await self._request("GET", "/api/status")

    async def set_config(self, **settings: Any) -> dict[str, Any]:
        """Change settings and return the resulting configuration."""
        data = {
            key: str(int(value)) if isinstance(value, (bool, int, float)) else value
            for key, value in settings.items()
        }
        return await self._request("POST", "/api/config", data=data)

    async def phones(self) -> list[dict[str, Any]]:
        """Known phones; the camera keeps looking for them for 10 s."""
        return (await self._request("GET", "/api/phones"))["phones"]

    async def reboot(self) -> None:
        await self._request("POST", "/api/reboot")

    async def restart_video(self) -> None:
        await self._request("POST", "/api/video/restart")

    async def recordings(self, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        return await self._request(
            "GET", "/api/recordings", params={"offset": offset, "limit": limit}
        )

    async def download(self, name: str, target) -> None:
        """Write one recording segment to an open binary file."""
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=60)
        loop = asyncio.get_running_loop()
        try:
            async with self._session.get(
                f"{self._base}/api/recordings/{name}",
                headers=self._headers,
                timeout=timeout,
            ) as resp:
                if resp.status != 200:
                    raise Y623Error(f"HTTP {resp.status} for {name}")
                async for chunk in resp.content.iter_chunked(256 * 1024):
                    await loop.run_in_executor(None, target.write, chunk)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise Y623Error(str(err) or type(err).__name__) from err
