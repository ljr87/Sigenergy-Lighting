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
