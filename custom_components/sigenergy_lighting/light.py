"""Native Home Assistant lighting entities."""
from homeassistant.components.light import (
    ATTR_BRIGHTNESS, ATTR_EFFECT, ATTR_RGB_COLOR, ColorMode, LightEntity,
    LightEntityFeature,
)
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import decode_rgb
from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([SigenLight(coordinator, zone) for zone in (1, 2)])


class SigenLight(CoordinatorEntity, LightEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, zone):
        super().__init__(coordinator)
        self.zone = zone
        station = coordinator.controller.station_id
        region = coordinator.controller.client.region
        self._attr_unique_id = f"{region}-{station}-{zone}"
        self._attr_name = "Front Ring" if zone == 1 else "LED Strips"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{region}-{station}")},
            name="SigenStor", manufacturer="Sigenergy", model="Lighting",
        )

    @property
    def _lighting(self):
        return self.coordinator.data[self.zone]

    @property
    def is_on(self):
        return self._lighting.on

    @property
    def brightness(self):
        return round(self._lighting.brightness * 255 / 100)

    @property
    def supported_color_modes(self):
        return {ColorMode.RGB} if self._lighting.supports_rgb else {ColorMode.BRIGHTNESS}

    @property
    def color_mode(self):
        if self._lighting.selected.supports_rgb(self.zone) and self.rgb_color is not None:
            return ColorMode.RGB
        return ColorMode.BRIGHTNESS

    @property
    def rgb_color(self):
        if self._lighting.selected.supports_rgb(self.zone):
            return decode_rgb(self._lighting.rgb)
        return None

    @property
    def supported_features(self):
        return LightEntityFeature.EFFECT

    @property
    def effect_list(self):
        return self._lighting.effect_list

    @property
    def effect(self):
        return self._lighting.selected.name

    async def async_turn_on(self, **kwargs):
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness == 0:
            await self.async_turn_off()
            return
        percent = None if brightness is None else max(1, round(brightness * 100 / 255))
        rgb = kwargs.get(ATTR_RGB_COLOR)
        await self.coordinator.async_set_light(
            self.zone, True, percent, effect=kwargs.get(ATTR_EFFECT),
            rgb=tuple(rgb) if rgb is not None else None)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set_light(self.zone, False)
