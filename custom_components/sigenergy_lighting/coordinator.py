"""Low-frequency state synchronization and serialized commands."""
from datetime import timedelta
import logging

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from sigenergy_cloud.errors import SigenergyCloudAuthError

_LOGGER = logging.getLogger(__name__)


class LightingCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, controller):
        super().__init__(hass, _LOGGER, name="Sigenergy Lighting",
                         config_entry=entry, update_interval=timedelta(minutes=5))
        self.controller = controller

    async def _async_update_data(self):
        try:
            return await self.controller.read_all()
        except SigenergyCloudAuthError:
            raise ConfigEntryAuthFailed("Sigenergy Lighting login rejected") from None
        except Exception as exc:
            raise UpdateFailed(f"Lighting read failed ({type(exc).__name__})") from None

    async def async_set_light(self, zone, on, brightness=None):
        try:
            state = await self.controller.set_light(zone, on, brightness)
        except SigenergyCloudAuthError:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError("Sigenergy Lighting needs reauthentication") from None
        except Exception as exc:
            raise HomeAssistantError(f"Lighting command failed ({type(exc).__name__})") from None
        self.async_set_updated_data({**self.data, zone: state})
        if state.on != on or (brightness is not None and state.brightness != brightness):
            raise HomeAssistantError("Cloud has not confirmed the requested lighting state")
