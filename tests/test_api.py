import importlib.util
import pathlib
import sys
import unittest
from unittest.mock import AsyncMock

path = pathlib.Path(__file__).parents[1] / "custom_components/sigenergy_lighting/api.py"
spec = importlib.util.spec_from_file_location("lighting_api", path)
api = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = api
spec.loader.exec_module(api)


def response(zone=2, on=0):
    return {"stationId": 123, "type": zone, "onSwitch": on,
            "lightModeVOList": [
                {"showMode": 5 if zone == 1 else 2, "status": 1,
                 "brightness": 50, "rgb": "#FF00FFFF", "speed": 30},
                {"showMode": 2, "status": 0, "brightness": 60, "rgb": "#FF45FF84"},
            ]}


class PayloadTests(unittest.TestCase):
    def test_side_switch_preserves_effect(self):
        state = api.LightingState.parse(response(), "123", 2)
        self.assertEqual(state.payload("123", True), {
            "stationId": 123, "type": 2, "onSwitch": 1,
            "showMode": 2, "brightness": 50, "rgb": "#FF00FFFF"})

    def test_front_switch_omits_rgb_for_confirmed_mode(self):
        state = api.LightingState.parse(response(zone=1), "123", 1)
        self.assertEqual(state.payload("123", False), {
            "stationId": 123, "type": 1, "onSwitch": 0,
            "showMode": 5, "brightness": 50})

    def test_brightness_only_changes_brightness(self):
        state = api.LightingState.parse(response(), "123", 2)
        self.assertEqual(state.payload("123", True, 75)["brightness"], 75)
        self.assertEqual(state.payload("123", True, 75)["showMode"], 2)

    def test_wrong_station_and_zone(self):
        for station, zone in (("456", 2), ("123", 1)):
            with self.assertRaises(ValueError):
                api.LightingState.parse(response(), station, zone)

    def test_ambiguous_effect_rejected(self):
        data = response()
        data["lightModeVOList"][1]["status"] = 1
        with self.assertRaises(ValueError):
            api.LightingState.parse(data, "123", 2)


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AsyncMock()
        self.controller = api.LightingController(self.client, "123")

    async def test_fresh_read_and_confirmed_write(self):
        self.client.read_zone.side_effect = [
            api.LightingState.parse(response(), "123", 2),
            api.LightingState.parse(response(on=1), "123", 2),
        ]
        state = await self.controller.set_light(2, True)
        self.assertTrue(state.on)
        self.assertEqual(self.client.read_zone.await_count, 2)
        self.client.write_zone.assert_awaited_once_with({
            "stationId": 123, "type": 2, "onSwitch": 1,
            "showMode": 2, "brightness": 50, "rgb": "#FF00FFFF"})

    async def test_no_redundant_write(self):
        self.client.read_zone.return_value = api.LightingState.parse(response(on=1), "123", 2)
        await self.controller.set_light(2, True)
        self.client.write_zone.assert_not_awaited()

    async def test_rate_limit_cooldown(self):
        self.client.read_zone.side_effect = api.SigenergyCloudRateLimitError("limited")
        for _ in range(2):
            with self.assertRaises(api.SigenergyCloudRateLimitError):
                await self.controller.set_light(2, True)
        self.client.read_zone.assert_awaited_once()
        self.client.write_zone.assert_not_awaited()

    async def test_adapter_uses_only_lighting_endpoints(self):
        client = api.LightingClient("example@example.com", "not-a-password", region="aus")
        client._data = AsyncMock(return_value=response())
        client._envelope = AsyncMock(return_value={"code": 0, "data": True})
        state = await client.read_zone("123", 2)
        await client.write_zone(state.payload("123", True))
        client._data.assert_awaited_once_with("GET", api.READ_PATH,
                                              params={"stationId": "123", "type": 2})
        client._envelope.assert_awaited_once_with("POST", api.WRITE_PATH,
                                                  json=state.payload("123", True))
        await client.close()


def discovered_response(zone=2, on=0, selected=2):
    rows = [
        {"showMode": selected, "status": 1, "brightness": 50, "rgb": "#FF00FFFF"},
        {"showMode": selected, "status": 0, "brightness": 25, "rgb": "#FF000000"},
        {"showMode": 5, "status": 0, "brightness": 80, "rgb": "#FFFF0000"},
        {"showMode": 12, "status": 0, "brightness": 55, "rgb": "#FF45FF84"},
        {"showMode": 13, "status": 0, "brightness": 60, "rgb": "#FF45FF84",
         "countryName": "Australia", "speed": 70},
        {"showMode": 14, "status": 0, "brightness": 37, "rgb": "#FF123456",
         "speed": 45, "displayName": "New Animation"},
    ]
    return {"stationId": 123, "type": zone, "onSwitch": on, "lightModeVOList": rows}


class DiscoveryTests(unittest.TestCase):
    def test_effects_are_discovered_not_invented(self):
        state = api.LightingState.parse(discovered_response(), "123", 2)
        self.assertEqual(state.effect_list, ["Breathing", "Constant", "New Animation"])
        self.assertEqual(state.brightness, 50)
        self.assertEqual(len(state.modes), 5)
        self.assertNotIn("Power Flow", state.effect_list)

    def test_christmas_depends_on_flag(self):
        state = api.LightingState.parse(discovered_response(), "123", 2)
        self.assertNotIn("Christmas", state.effect_list)
        state = api.replace(state, christmas_enabled=True)
        self.assertIn("Christmas", state.effect_list)
        self.assertEqual(state.payload("123", True, effect="Christmas"), {
            "stationId": 123, "type": 2, "onSwitch": 1, "showMode": 12,
            "brightness": 55})

    def test_switch_effect_preserves_target_settings(self):
        state = api.LightingState.parse(discovered_response(), "123", 2)
        self.assertEqual(state.payload("123", True, effect="Constant"), {
            "stationId": 123, "type": 2, "onSwitch": 1, "showMode": 5,
            "brightness": 80, "rgb": "#FFFF0000"})

    def test_unavailable_effect_rejected(self):
        state = api.LightingState.parse(discovered_response(), "123", 2)
        for effect in ("Power Flow", "Christmas", "World Cup"):
            with self.assertRaises(ValueError):
                state.payload("123", True, effect=effect)

    def test_unknown_named_effect_uses_returned_settings(self):
        state = api.LightingState.parse(discovered_response(), "123", 2)
        self.assertEqual(state.payload("123", True, effect="New Animation"), {
            "stationId": 123, "type": 2, "onSwitch": 1, "showMode": 14,
            "brightness": 37, "rgb": "#FF123456", "speed": 45})

    def test_unknown_without_name(self):
        data = discovered_response()
        data["lightModeVOList"][-1]["displayName"] = ""
        state = api.LightingState.parse(data, "123", 2)
        self.assertIn("Unknown effect (14)", state.effect_list)

    def test_rgb_encoding_and_preserved_brightness(self):
        state = api.LightingState.parse(discovered_response(), "123", 2)
        self.assertEqual(api.decode_rgb("#FF0000FF"), (0, 0, 255))
        self.assertEqual(state.payload("123", True, rgb=(255, 0, 0)), {
            "stationId": 123, "type": 2, "onSwitch": 1, "showMode": 2,
            "brightness": 50, "rgb": "#FFFF0000"})

    def test_rgb_switch_from_noncolour_effect(self):
        state = api.LightingState.parse(discovered_response(selected=1), "123", 2)
        payload = state.payload("123", True, rgb=(0, 255, 0))
        self.assertEqual(payload["showMode"], 5)
        self.assertEqual(payload["rgb"], "#FF00FF00")
        self.assertEqual(payload["brightness"], 80)

    def test_palette_preserved_on_toggle(self):
        data = discovered_response(selected=3)
        data["lightModeVOList"][0]["rgb"] = "#FFFF0000,#FF0000FF"
        state = api.LightingState.parse(data, "123", 2)
        self.assertEqual(state.payload("123", False)["rgb"], "#FFFF0000,#FF0000FF")
        self.assertIsNone(api.decode_rgb(state.rgb))
        self.assertEqual(state.payload("123", True, rgb=(0, 255, 0))["showMode"], 5)


class EffectCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_effect_only_is_not_a_noop(self):
        client = AsyncMock()
        controller = api.LightingController(client, "123")
        initial = discovered_response(on=1)
        updated = discovered_response(on=1, selected=5)
        updated["lightModeVOList"][0].update(brightness=80, rgb="#FFFF0000")
        client.read_zone.side_effect = [api.LightingState.parse(initial, "123", 2),
                                        api.LightingState.parse(updated, "123", 2)]
        state = await controller.set_light(2, True, effect="Constant")
        self.assertEqual(state.mode, 5)
        client.write_zone.assert_awaited_once()

    async def test_wrong_readback_rejected(self):
        client = AsyncMock()
        controller = api.LightingController(client, "123")
        client.read_zone.return_value = api.LightingState.parse(discovered_response(), "123", 2)
        with self.assertRaises(ValueError):
            await controller.set_light(2, True, rgb=(255, 0, 0))

    async def test_dynamic_seasonal_flag(self):
        client = AsyncMock()
        controller = api.LightingController(client, "123")
        client.read_zone.side_effect = [
            api.LightingState.parse(response(zone=1), "123", 1),
            api.LightingState.parse(discovered_response(), "123", 2),
        ]
        client.christmas_enabled.return_value = True
        states = await controller.read_all()
        self.assertIn("Christmas", states[2].effect_list)
        client.christmas_enabled.assert_awaited_once_with("123")
