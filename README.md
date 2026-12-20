# Sigenergy Lighting

Standalone experimental Home Assistant custom integration for SigenStor decorative lighting. No SolarRelay, MQTT or local Modbus required.

## Installation

Copy the entire `custom_components/sigenergy_lighting` folder to Home Assistant's `/config/custom_components/`, restart Home Assistant, then add **Sigenergy Lighting** in Settings → Devices & services → Add integration. Once hosted on GitHub, add the repository as a HACS custom repository (Integration) instead.

Use a new mySigen account shared via System Settings → System Share with View and Edit access. Do not use the same account in another client. Enter the email, password and region in Home Assistant. The account's default station is detected automatically.

## Entities

- SigenStor Front Ring
- SigenStor LED Strips

Supports on/off and brightness (brightness writes need live validation). The integration reads the selected effect and colour before writing, preserves them, and checks cloud readback. State is polled every five minutes; rate limiting pauses cloud calls for 15 minutes. Expired tokens are refreshed by the pinned client; rejected credentials trigger reauthentication.

This is an unofficial cloud integration using the `sigenergy-cloud` MIT-licensed package for login, token refresh and requests. Only decorative lighting is controlled. No battery, inverter, operating mode or grid settings are written. Service availability and permissions are subject to Sigenergy. The selected lighting effect's identifiers are not yet exposed for changing; colour and effect selection are deferred.

## Status

Initial experimental build. The endpoint and on/off payloads were captured from the web interface, but the integration has not been tested against real equipment or a running Home Assistant instance. Cloud confirmation is not proof that the device has physically changed. Test both zones manually before creating motion automations. If a mode has unexpected settings or no uniquely selected effect, writes are refused rather than replacing configuration.

## Tests

Install `sigenergy-cloud==0.1.9` and run `python -m unittest discover -s tests`.
