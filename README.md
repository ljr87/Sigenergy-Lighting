# Sigenergy Lighting

Standalone experimental Home Assistant custom integration for SigenStor decorative lighting. No SolarRelay, MQTT or local Modbus required.

## Installation

Copy the entire `custom_components/sigenergy_lighting` folder to Home Assistant's `/config/custom_components/`, restart Home Assistant, then add **Sigenergy Lighting** in Settings → Devices & services → Add integration. Once hosted on GitHub, add the repository as a HACS custom repository (Integration) instead.

Use a new mySigen account shared via System Settings → System Share with View and Edit access. Do not use the same account in another client. Enter the email, password and region in Home Assistant. The account's default station is detected automatically.

## Entities

- SigenStor Front Ring
- SigenStor LED Strips

Supports on/off, brightness, native effects and RGB colour where supported. Effects are discovered independently for each zone from the cloud response at startup and on every five-minute poll. The mode-name map is only a label fallback; it never creates options not returned by the device. An unknown mode uses the cloud's display name or a numeric fallback. Duplicate mode IDs are deduplicated, preferring the selected row.

Toggling preserves the current mode's settings; selecting an effect uses its own saved brightness and colour unless explicitly overridden. Colour changes use the current compatible single-colour effect, or select Constant (if available) when the current effect cannot accept a single colour. Existing multi-colour palettes are preserved. Christmas is offered when the cloud advertises and enables it; World Cup activation and editing multi-colour palettes are deferred until the country/palette workflow is validated.

Writes are confirmed by fresh cloud readback. Rate limiting pauses cloud calls for 15 minutes. Expired tokens are refreshed by the pinned client; rejected credentials trigger reauthentication.

This is an unofficial cloud integration using the `sigenergy-cloud` MIT-licensed package for login, token refresh and requests. Only decorative lighting is controlled. No battery, inverter, operating mode or grid settings are written. Service availability and permissions are subject to Sigenergy. No separate speed, multi-colour palette or country controls are exposed yet.

## Status

Experimental integration. On/off was verified on a real SigenStor with v0.1.0. The v0.2.0 effect and colour logic is covered by mocked tests; hardware validation of the new features is pending. Cloud confirmation is not proof that the device has physically changed. Test both zones manually before creating motion automations. If a mode has unexpected settings or no uniquely selected effect, writes are refused rather than replacing configuration.

## Tests

Install `sigenergy-cloud==0.1.9` and run `python -m unittest discover -s tests`.
