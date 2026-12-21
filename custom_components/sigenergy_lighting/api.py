"""Lighting-only adapter for the pinned Sigenergy Cloud client."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
import re
from time import monotonic

from sigenergy_cloud import SigenergyCloudClient
from sigenergy_cloud.errors import SigenergyCloudAPIError, SigenergyCloudRateLimitError

ZONES = (1, 2)
READ_PATH = "device/station/light-board/light/info"
WRITE_PATH = "device/station/light-board"
# Names and parameter semantics only; never use this map to invent availability.
NAMES = {
    1: {1: "Charging & Discharging", 2: "Marquee", 3: "Breathing",
        4: "Constant", 5: "Ambient", 6: "Christmas", 7: "World Cup"},
    2: {1: "Battery SOC", 2: "Breathing", 3: "Marquee", 4: "Power Flow",
        5: "Constant", 7: "Ambient", 8: "Bonfire", 9: "Greedy Snake",
        10: "Pinball", 11: "Fireworks", 12: "Christmas", 13: "World Cup"},
}
SINGLE_RGB = {1: {3, 4}, 2: {2, 4, 5, 9}}
PALETTE = {1: {2, 7}, 2: {3, 13}}
CHRISTMAS = {1: 6, 2: 12}
WORLD_CUP = {1: 7, 2: 13}
CONSTANT = {1: 4, 2: 5}
RGB_PATTERN = re.compile(r"#[0-9a-fA-F]{8}")


def decode_rgb(value: str | None) -> tuple[int, int, int] | None:
    if not isinstance(value, str) or not RGB_PATTERN.fullmatch(value):
        return None
    return tuple(int(value[i:i + 2], 16) for i in (3, 5, 7))


def encode_rgb(value: tuple[int, int, int]) -> str:
    if len(value) != 3 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in value):
        raise ValueError("Invalid RGB colour")
    return "#FF" + "".join(f"{v:02X}" for v in value)


@dataclass(frozen=True)
class LightingMode:
    id: int
    name: str
    brightness: int
    rgb: str | None
    speed: int | None
    country: str | None

    @classmethod
    def parse(cls, zone: int, row: dict) -> LightingMode:
        mode_id = int(row["showMode"])
        brightness = int(row["brightness"])
        if not 0 <= brightness <= 100:
            raise ValueError("Invalid lighting brightness")
        name = str(row.get("displayName") or "").strip()
        return cls(mode_id, name or NAMES[zone].get(mode_id, f"Unknown effect ({mode_id})"),
                   brightness, row.get("rgb") or None, row.get("speed"),
                   row.get("countryName") or None)

    def supports_rgb(self, zone: int) -> bool:
        return self.id in SINGLE_RGB[zone]


@dataclass(frozen=True)
class LightingState:
    zone: int
    on: bool
    mode: int
    modes: tuple[LightingMode, ...]
    christmas_enabled: bool = False

    @classmethod
    def parse(cls, data: dict, station_id: str, zone: int) -> LightingState:
        if str(data["stationId"]) != station_id or int(data["type"]) != zone:
            raise ValueError("Lighting response does not match requested station/zone")
        rows = data["lightModeVOList"]
        selected = [row for row in rows if row["status"] == 1]
        if len(selected) != 1:
            raise ValueError("Expected exactly one selected lighting effect")
        if data["onSwitch"] not in (0, 1):
            raise ValueError("Unexpected lighting state")
        current = LightingMode.parse(zone, selected[0])
        modes = {current.id: current}
        for row in rows:
            mode = LightingMode.parse(zone, row)
            modes.setdefault(mode.id, mode)
        # Distinct numeric IDs must have distinct HA effect labels.
        counts = {m.name: sum(n.name == m.name for n in modes.values()) for m in modes.values()}
        modes = tuple(replace(m, name=f"{m.name} ({m.id})") if counts[m.name] > 1 else m
                      for m in modes.values())
        return cls(zone, bool(data["onSwitch"]), current.id, modes)

    @property
    def selected(self) -> LightingMode:
        return next(m for m in self.modes if m.id == self.mode)

    @property
    def brightness(self) -> int:
        return self.selected.brightness

    @property
    def rgb(self) -> str | None:
        return self.selected.rgb

    @property
    def choices(self) -> tuple[LightingMode, ...]:
        # World Cup needs a separate country/palette workflow; preserve existing
        # settings but do not activate an unconfigured seasonal mode.
        return tuple(m for m in self.modes if m.id == self.mode or (
            m.id != WORLD_CUP[self.zone] and
            (m.id != CHRISTMAS[self.zone] or self.christmas_enabled)))

    @property
    def effect_list(self) -> list[str]:
        return [m.name for m in sorted(self.choices, key=lambda m: m.id)]

    @property
    def supports_rgb(self) -> bool:
        return any(m.supports_rgb(self.zone) for m in self.choices)

    def target(self, effect: str | None, rgb: tuple[int, int, int] | None) -> LightingMode:
        mode = self.selected
        if effect is not None:
            mode = next((m for m in self.choices if m.name == effect), None)
            if mode is None:
                raise ValueError("Effect is not currently available")
        if rgb is not None and not mode.supports_rgb(self.zone):
            if effect is not None:
                raise ValueError("Selected effect does not support a single RGB colour")
            # Changing colour from a status/animation mode should never overwrite
            # its palette. Select a compatible mode advertised by the device.
            candidates = [m for m in self.choices if m.supports_rgb(self.zone)]
            mode = next((m for m in candidates if m.id == CONSTANT[self.zone]),
                        candidates[0] if candidates else None)
            if mode is None:
                raise ValueError("No RGB-capable effect is available")
        return mode

    def payload(self, station_id: str, on: bool, brightness: int | None = None,
                effect: str | None = None, rgb: tuple[int, int, int] | None = None) -> dict:
        mode = self.target(effect, rgb)
        value = mode.brightness if brightness is None else brightness
        if not 0 <= value <= 100:
            raise ValueError("Brightness must be 0–100")
        result = {"stationId": int(station_id), "type": self.zone,
                  "onSwitch": int(on), "showMode": mode.id, "brightness": value}
        unknown = mode.id not in NAMES[self.zone]
        if rgb is not None:
            result["rgb"] = encode_rgb(rgb)
        elif mode.rgb is not None and (mode.supports_rgb(self.zone) or
                                       mode.id in PALETTE[self.zone] or unknown):
            result["rgb"] = mode.rgb
        if (mode.id == WORLD_CUP[self.zone] or unknown) and mode.speed is not None:
            result["speed"] = mode.speed
        if self.zone == 2 and mode.country and (mode.id == WORLD_CUP[2] or unknown):
            result["countryName"] = mode.country
        return result


class LightingClient(SigenergyCloudClient):
    """Private API methods are isolated here; dependency is pinned."""

    async def read_zone(self, station_id: str, zone: int) -> LightingState:
        data = await self._data("GET", READ_PATH,
                                params={"stationId": station_id, "type": zone})
        return LightingState.parse(data, station_id, zone)

    async def christmas_enabled(self, station_id: str) -> bool:
        data = await self._data("GET", WRITE_PATH + "/christmas-mode-enabled",
                                params={"stationId": station_id})
        return data is True or data == 1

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
        self._christmas_enabled = False

    def _check_rate_limit(self) -> None:
        if monotonic() < self._retry_after:
            raise SigenergyCloudRateLimitError("Lighting cloud rate-limit cooldown")

    async def _read(self, zone: int) -> LightingState:
        self._check_rate_limit()
        try:
            state = await self.client.read_zone(self.station_id, zone)
            return replace(state, christmas_enabled=self._christmas_enabled)
        except SigenergyCloudRateLimitError:
            self._retry_after = monotonic() + 900
            raise

    async def _read_christmas(self) -> None:
        self._check_rate_limit()
        try:
            self._christmas_enabled = await self.client.christmas_enabled(self.station_id)
        except SigenergyCloudRateLimitError:
            self._retry_after = monotonic() + 900
            raise
        except SigenergyCloudAPIError:
            # Older installations may not implement the optional endpoint.
            self._christmas_enabled = False

    async def read_all(self) -> dict[int, LightingState]:
        async with self._lock:
            states = {zone: await self._read(zone) for zone in ZONES}
            if any(any(m.id == CHRISTMAS[z] for m in state.modes) for z, state in states.items()):
                await self._read_christmas()
            else:
                self._christmas_enabled = False
            return {z: replace(s, christmas_enabled=self._christmas_enabled) for z, s in states.items()}

    async def set_light(self, zone: int, on: bool, brightness: int | None = None,
                        effect: str | None = None,
                        rgb: tuple[int, int, int] | None = None) -> LightingState:
        if zone not in ZONES:
            raise ValueError("Unsupported lighting zone")
        async with self._lock:
            state = await self._read(zone)
            if effect is not None and any(m.name == effect and m.id == CHRISTMAS[zone]
                                          for m in state.modes):
                await self._read_christmas()
                state = replace(state, christmas_enabled=self._christmas_enabled)
            payload = state.payload(self.station_id, on, brightness, effect, rgb)
            if (state.on == on and state.mode == payload["showMode"] and
                state.brightness == payload["brightness"] and
                (rgb is None or decode_rgb(state.rgb) == rgb)):
                return state
            try:
                await self.client.write_zone(payload)
            except SigenergyCloudRateLimitError:
                self._retry_after = monotonic() + 900
                raise
            # Check the same setting we requested, not a stale UI label.
            confirmed = await self._read(zone)
            if (confirmed.on != on or confirmed.mode != payload["showMode"] or
                confirmed.brightness != payload["brightness"] or
                (rgb is not None and decode_rgb(confirmed.rgb) != rgb)):
                raise ValueError("Cloud has not confirmed the requested lighting state")
            return confirmed
