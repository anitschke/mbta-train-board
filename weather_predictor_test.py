import json
import logging
import unittest
import urllib.request

from weather_predictor import (
    WeatherCondition,
    WeatherData,
    WeatherPredictor,
    WeatherPredictorDependencies,
)

mock_logger = logging.getLogger("mock")


class MockResponse:
    def __init__(self, status_code, json_response, text_response=""):
        self.status_code = status_code
        self._json_response = json_response
        self.text = text_response

    def json(self):
        return self._json_response


class MockLiveNetwork:
    def add_json_content_type(self, content_type):
        return

    def fetch(self, url, headers={}, timeout=30):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                text = response.read().decode("utf-8")
                return MockResponse(response.status, json.loads(text), text)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8")
            try:
                json_data = json.loads(text)
            except Exception:
                json_data = {}
            return MockResponse(e.code, json_data, text)


class MockStubNetwork:
    def __init__(self, responses):
        self._responses = responses
        self.added_content_types = []

    def add_json_content_type(self, content_type):
        self.added_content_types.append(content_type)

    def fetch(self, url, headers={}, timeout=30):
        return self._responses[url]


class Test_fetch_weather(unittest.TestCase):
    def test_live_nws_fetch(self):
        # System-level test that hits the real NWS API for Boston (KBOS / BOX/71,90)
        # and verifies we receive structured weather data back.
        deps = WeatherPredictorDependencies(
            MockLiveNetwork(),
            logger=mock_logger,
            station_id="KBOS",
            gridpoint="BOX/71,90",
        )
        predictor = WeatherPredictor(deps)
        weather = predictor.get_weather()

        self.assertIsInstance(weather, WeatherData)
        self.assertIsNotNone(weather.current_temp_f)
        self.assertIsNotNone(weather.high_temp_f)
        self.assertIsNotNone(weather.low_temp_f)
        self.assertIsNotNone(weather.precip_probability)
        self.assertGreaterEqual(weather.precip_probability, 0)
        self.assertLessEqual(weather.precip_probability, 100)
        self.assertTrue(len(weather.short_forecast) > 0)
        self.assertIn(
            weather.condition,
            [
                WeatherCondition.SUNNY,
                WeatherCondition.PARTLY_CLOUDY,
                WeatherCondition.CLOUDY,
                WeatherCondition.HEAVY_CLOUDS,
                WeatherCondition.RAIN,
                WeatherCondition.HEAVY_RAIN,
                WeatherCondition.THUNDERSTORM,
                WeatherCondition.SNOW,
                WeatherCondition.WINDY,
            ],
        )


class Test_parse_weather(unittest.TestCase):
    def _create_predictor(self, network=None):
        deps = WeatherPredictorDependencies(
            network=network,
            logger=mock_logger,
            station_id="KBOS",
            gridpoint="BOX/71,90",
        )
        return WeatherPredictor(deps)

    def test_urls_and_content_type(self):
        stub = MockStubNetwork({})
        predictor = self._create_predictor(network=stub)
        self.assertIn("application/geo+json", stub.added_content_types)
        self.assertEqual(
            predictor._get_observation_url(),
            "https://api.weather.gov/stations/KBOS/observations/latest",
        )
        self.assertEqual(
            predictor._get_forecast_url(),
            "https://api.weather.gov/gridpoints/BOX/71,90/forecast",
        )

    def test_daytime_observation_and_forecast(self):
        predictor = self._create_predictor()
        obs_json = {
            "properties": {
                "temperature": {"unitCode": "wmoUnit:degC", "value": 10.0},
                "textDescription": "Light Rain",
            }
        }
        forecast_json = {
            "properties": {
                "periods": [
                    {
                        "isDaytime": True,
                        "temperature": 55,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": 70},
                        "shortForecast": "Rain Likely",
                    },
                    {
                        "isDaytime": False,
                        "temperature": 38,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": 20},
                        "shortForecast": "Mostly Cloudy",
                    },
                ]
            }
        }

        weather = predictor._parse_weather(obs_json, forecast_json)
        self.assertEqual(weather.current_temp_f, 50)
        self.assertEqual(weather.high_temp_f, 55)
        self.assertEqual(weather.low_temp_f, 38)
        self.assertEqual(weather.precip_probability, 70)
        self.assertEqual(weather.condition, WeatherCondition.RAIN)
        self.assertEqual(weather.short_forecast, "Rain Likely")

    def test_icon_matches_short_forecast_over_observation(self):
        predictor = self._create_predictor()
        obs_json = {
            "properties": {
                "temperature": {"unitCode": "wmoUnit:degC", "value": 15.0},
                "textDescription": "Mostly Cloudy",
            }
        }
        forecast_json = {
            "properties": {
                "periods": [
                    {
                        "isDaytime": True,
                        "temperature": 62,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": 0},
                        "shortForecast": "Sunny",
                    }
                ]
            }
        }

        weather = predictor._parse_weather(obs_json, forecast_json)
        self.assertEqual(weather.short_forecast, "Sunny")
        self.assertEqual(weather.condition, WeatherCondition.SUNNY)

    def test_nighttime_period_order_and_null_precip(self):
        predictor = self._create_predictor()
        obs_json = {
            "properties": {
                "temperature": {"unitCode": "wmoUnit:degC", "value": 0.0},
                "textDescription": "Clear",
            }
        }
        forecast_json = {
            "properties": {
                "periods": [
                    {
                        "isDaytime": False,
                        "temperature": 28,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": None},
                        "shortForecast": "Clear",
                    },
                    {
                        "isDaytime": True,
                        "temperature": 44,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": 10},
                        "shortForecast": "Sunny",
                    },
                ]
            }
        }

        weather = predictor._parse_weather(obs_json, forecast_json)
        self.assertEqual(weather.current_temp_f, 32)
        self.assertEqual(weather.high_temp_f, 44)
        self.assertEqual(weather.low_temp_f, 28)
        self.assertEqual(weather.precip_probability, 0)
        self.assertEqual(weather.condition, WeatherCondition.SUNNY)
        self.assertFalse(weather.is_daytime)

    def test_null_observation_temp_falls_back_to_forecast(self):
        predictor = self._create_predictor()
        obs_json = {
            "properties": {
                "temperature": {"unitCode": "wmoUnit:degC", "value": None},
                "textDescription": "",
            }
        }
        forecast_json = {
            "properties": {
                "periods": [
                    {
                        "isDaytime": True,
                        "temperature": 30,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": 80},
                        "shortForecast": "Heavy Snow",
                    },
                    {
                        "isDaytime": False,
                        "temperature": 19,
                        "temperatureUnit": "F",
                        "probabilityOfPrecipitation": {"value": 40},
                        "shortForecast": "Cloudy",
                    },
                ]
            }
        }

        weather = predictor._parse_weather(obs_json, forecast_json)
        self.assertEqual(weather.current_temp_f, 30)
        self.assertEqual(weather.high_temp_f, 30)
        self.assertEqual(weather.low_temp_f, 19)
        self.assertEqual(weather.precip_probability, 80)
        self.assertEqual(weather.condition, WeatherCondition.SNOW)

    def test_classify_conditions(self):
        classify = WeatherPredictor._classify_condition
        self.assertEqual(classify("Thunderstorm"), WeatherCondition.THUNDERSTORM)
        self.assertEqual(classify("Snow Showers"), WeatherCondition.SNOW)
        self.assertEqual(classify("Heavy Rain"), WeatherCondition.HEAVY_RAIN)
        self.assertEqual(classify("Light Drizzle"), WeatherCondition.RAIN)
        self.assertEqual(classify("Breezy"), WeatherCondition.WINDY)
        self.assertEqual(classify("Patchy Fog"), WeatherCondition.HEAVY_CLOUDS)
        self.assertEqual(classify("Overcast"), WeatherCondition.HEAVY_CLOUDS)
        self.assertEqual(classify("Partly Cloudy"), WeatherCondition.PARTLY_CLOUDY)
        self.assertEqual(classify("Mostly Cloudy"), WeatherCondition.CLOUDY)
        self.assertEqual(classify("Sunny"), WeatherCondition.SUNNY)

    def test_http_error_raises_runtime_error(self):
        stub = MockStubNetwork(
            {
                "https://api.weather.gov/stations/KBOS/observations/latest": MockResponse(
                    503, {}, "Service Unavailable"
                )
            }
        )
        predictor = self._create_predictor(network=stub)
        with self.assertRaisesRegex(RuntimeError, "Failed to fetch data from NWS API. status_code: 503"):
            predictor.get_weather()


if __name__ == "__main__":
    unittest.main()
