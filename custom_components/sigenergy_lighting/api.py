"""Lighting-only adapter for the pinned Sigenergy Cloud client."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from time import monotonic
from typing import Any

from sigenergy_cloud import SigenergyCloudClient
from sigenergy_cloud.errors import SigenergyCloudRateLimitError

ZONES = (1, 2)
READ_PATH = "device/station/light-board/light/info"
WRITE_PATH = "device/station/light-board"


@dataclass(frozen=True)
class LightingState:
    zone: int
    on: bool
    mode: int
    brightness: int
    rgb: str | None

    @classmethod
    def parse(cls, data: dict, station_id: str, zone: int) -> LightingState:
        if str(data["stationId"]) != station_id or int(data["type"]) != zone:
            raise ValueError("Lighting response does not match requested station/zone")
        selected = [item for item in data["lightModeVOList"] if item["status"] == 1]
        if len(selected) != 1:
            raise ValueError("Expected exactly one selected lighting effect")
        effect = selected[0]
        brightness = int(effect["brightness"])
        if not 0 <= brightness <= 100 or data["onSwitch"] not in (0, 1):
            raise ValueError("Unexpected lighting state")
        return cls(zone, bool(data["onSwitch"]), int(effect["showMode"]),
                   brightness, effect.get("rgb") or None)

    def payload(self, station_id: str, on: bool, brightness: int | None = None) -> dict:
        value = self.brightness if brightness is None else brightness
        if not 0 <= value <= 100:
            raise ValueError("Brightness must be 0–100")
        result = {"stationId": int(station_id), "type": self.zone,
                  "onSwitch": int(on), "showMode": self.mode, "brightness": value}
        if self.rgb is not None and not (self.zone == 1 and self.mode == 5):
            result["rgb"] = self.rgb
        return result


class LightingClient(SigenergyCloudClient):
    """Private API methods are isolated here; dependency is pinned."""

    async def read_zone(self, station_id: str, zone: int) -> LightingState:
        data = await self._data("GET", READ_PATH,
                                params={"stationId": station_id, "type": zone})
        return LightingState.parse(data, station_id, zone)

    async def write_zone(self, payload: dict) -> None:
        envelope = await self._envelope("POST", WRITE_PATH, json=payload)
        if envelope.get("data") is not True:
            raise ValueError("Cloud did not confirm lighting write")


class LightingController:
    """Serialize reads/writes, preserve preferences, and back off on rate limits."""
    def __init__(self, client: LightingClient, station_id: str):
        self.client = client
        self.station_id = station_id
        self._lock = asyncio.Lock()
        self._retry_after = 0.0

    def _check_rate_limit(self) -> None:
        if monotonic() < self._retry_after:
            raise SigenergyCloudRateLimitError("Lighting cloud rate-limit cooldown")

    async def _read(self, zone: int) -> LightingState:
        self._check_rate_limit()
        try:
            return await self.client.read_zone(self.station_id, zone)
        except SigenergyCloudRateLimitError:
            self._retry_after = monotonic() + 900
            raise

    async def read_all(self) -> dict[int, LightingState]:
        async with self._lock:
            return {zone: await self._read(zone) for zone in ZONES}

    async def set_light(self, zone: int, on: bool,
                        brightness: int | None = None) -> LightingState:
        if zone not in ZONES:
            raise ValueError("Unsupported lighting zone")
        async with self._lock:
            state = await self._read(zone)
            if state.on == on and (brightness is None or state.brightness == brightness):
                return state
            try:
                await self.client.write_zone(state.payload(self.station_id, on, brightness))
            except SigenergyCloudRateLimitError:
                self._retry_after = monotonic() + 900
                raise
            # Confirm using cloud readback instead of optimistic state.
            return await self._read(zone)
