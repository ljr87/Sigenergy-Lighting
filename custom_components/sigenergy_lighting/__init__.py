"""Standalone Sigenergy Lighting integration."""
from homeassistant.const import CONF_USERNAME, CONF_PASSWORD, Platform
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from sigenergy_cloud.errors import SigenergyCloudAuthError

from .api import LightingClient, LightingController
from .const import CONF_REGION, CONF_STATION_ID
from .coordinator import LightingCoordinator

PLATFORMS = [Platform.LIGHT]


async def async_setup_entry(hass, entry):
    client = LightingClient(entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD],
                            region=entry.data[CONF_REGION],
                            session=async_get_clientsession(hass))
    try:
        await client.connect()
        if str(client.station_id) != entry.data[CONF_STATION_ID]:
            raise ConfigEntryAuthFailed("The account now points to a different station")
        controller = LightingController(client, str(client.station_id))
        coordinator = LightingCoordinator(hass, entry, controller)
        await coordinator.async_config_entry_first_refresh()
    except SigenergyCloudAuthError:
        await client.close()
        raise ConfigEntryAuthFailed("Sigenergy login rejected") from None
    except (ConfigEntryAuthFailed, ConfigEntryNotReady):
        await client.close()
        raise
    except Exception as exc:
        await client.close()
        raise ConfigEntryNotReady(f"Lighting setup failed ({type(exc).__name__})") from None
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.controller.client.close()
        return True
    return False
