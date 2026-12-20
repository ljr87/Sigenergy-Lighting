"""Native Home Assistant lighting entities."""
from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([SigenLight(coordinator, zone) for zone in (1, 2)])


class SigenLight(CoordinatorEntity, LightEntity):
    _attr_has_entity_name = True
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_color_mode = ColorMode.BRIGHTNESS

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
    def is_on(self):
        return self.coordinator.data[self.zone].on

    @property
    def brightness(self):
        return round(self.coordinator.data[self.zone].brightness * 255 / 100)

    async def async_turn_on(self, **kwargs):
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if brightness == 0:
            await self.async_turn_off()
            return
        percent = None if brightness is None else max(1, round(brightness * 100 / 255))
        await self.coordinator.async_set_light(self.zone, True, percent)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set_light(self.zone, False)
