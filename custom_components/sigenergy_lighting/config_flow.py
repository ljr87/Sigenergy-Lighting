"""GUI configuration with delegated mySigen credentials."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_USERNAME, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import selector
from sigenergy_cloud.errors import SigenergyCloudAuthError

from .api import LightingClient, LightingController
from .const import DOMAIN, CONF_REGION, CONF_STATION_ID, REGIONS


class LightingConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return await self._credentials(user_input)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._credentials(user_input, reauth=True)

    async def _credentials(self, user_input, reauth=False):
        errors = {}
        existing = self._get_reauth_entry() if reauth else None
        if user_input is not None:
            client = LightingClient(user_input[CONF_USERNAME], user_input[CONF_PASSWORD],
                                    region=user_input[CONF_REGION],
                                    session=async_get_clientsession(self.hass))
            try:
                await client.connect()
                station_id = str(int(client.station_id))
                await LightingController(client, station_id).read_all()
            except SigenergyCloudAuthError:
                errors["base"] = "invalid_auth"
            except Exception:
                errors["base"] = "cannot_connect"
            finally:
                await client.close()
            if not errors:
                unique_id = f"{user_input[CONF_REGION]}-{station_id}"
                if existing and existing.unique_id != unique_id:
                    return self.async_abort(reason="wrong_station")
                await self.async_set_unique_id(unique_id)
                data = {**user_input, CONF_STATION_ID: station_id}
                if existing:
                    return self.async_update_reload_and_abort(existing, data_updates=data)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="SigenStor Lighting", data=data)
        defaults = user_input or (existing.data if existing else {})
        return self.async_show_form(
            step_id="reauth_confirm" if reauth else "user",
            data_schema=vol.Schema({
                vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
                vol.Required(CONF_REGION, default=defaults.get(CONF_REGION, "aus")): vol.In(REGIONS),
            }), errors=errors)
