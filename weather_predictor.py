import gc


# WeatherCondition maps NWS weather descriptions to animated weather icons
# in weather.bmp (16x1008 vertical sprite strip, 2JU's Pixel Art Icon Pack).
class WeatherCondition:
    SUNNY = 0
    PARTLY_CLOUDY = 1
    CLOUDY = 2
    HEAVY_CLOUDS = 3
    RAIN = 4
    HEAVY_RAIN = 5
    THUNDERSTORM = 6
    SNOW = 7
    WINDY = 8
    COLD = 9


class WeatherData:
    def __init__(
        self,
        current_temp_f,
        high_temp_f,
        low_temp_f,
        precip_probability,
        condition,
        description="",
        short_forecast="",
        is_daytime=True,
    ):
        self.current_temp_f = current_temp_f
        self.high_temp_f = high_temp_f
        self.low_temp_f = low_temp_f
        self.precip_probability = precip_probability
        self.condition = condition
        self.description = description
        self.short_forecast = short_forecast
        self.is_daytime = is_daytime

    def __str__(self):
        return self.__repr__()

    def __repr__(self):
        return (
            f"WeatherData(current={self.current_temp_f}F, high={self.high_temp_f}F, "
            f"low={self.low_temp_f}F, precip={self.precip_probability}%, "
            f"condition={self.condition}, short_forecast='{self.short_forecast}')"
        )


class WeatherPredictorDependencies:
    def __init__(
        self,
        network,
        logger,
        station_id,
        gridpoint,
        user_agent="mbta-train-board (github.com/anitschke/mbta-train-board)",
    ):
        self.network = network
        self.logger = logger
        self.station_id = station_id
        self.gridpoint = gridpoint
        self.user_agent = user_agent


# WeatherPredictor fetches current conditions and daily forecast data from the
# National Weather Service (NWS) API (https://www.weather.gov/documentation/services-web-api).
class WeatherPredictor:
    def __init__(self, dependencies: WeatherPredictorDependencies):
        self._network = dependencies.network
        self._logger = dependencies.logger
        self._station_id = dependencies.station_id
        self._gridpoint = dependencies.gridpoint

        self._headers = {
            "User-Agent": dependencies.user_agent,
            "Accept": "application/geo+json",
        }

        if self._network is not None:
            self._network.add_json_content_type("application/geo+json")

    def _get_observation_url(self):
        return f"https://api.weather.gov/stations/{self._station_id}/observations/latest"

    def _get_forecast_url(self):
        return f"https://api.weather.gov/gridpoints/{self._gridpoint}/forecast"

    def _fetch_json(self, url):
        timeout = 10
        response = self._network.fetch(url, headers=self._headers, timeout=timeout)
        if response.status_code != 200:
            raise RuntimeError(
                f"Failed to fetch data from NWS API. status_code: {response.status_code} response: {response.text}"
            )
        return response.json()

    def get_weather(self):
        observation_json = self._fetch_json(self._get_observation_url())
        forecast_json = self._fetch_json(self._get_forecast_url())
        weather = self._parse_weather(observation_json, forecast_json)
        gc.collect()
        return weather

    def _parse_weather(self, observation_json, forecast_json):
        obs_props = observation_json.get("properties", {}) if observation_json else {}
        forecast_props = forecast_json.get("properties", {}) if forecast_json else {}
        periods = forecast_props.get("periods", [])

        current_temp_f = None
        temp_obj = obs_props.get("temperature") or {}
        temp_c = temp_obj.get("value")
        if temp_c is not None:
            current_temp_f = int(round(temp_c * 9.0 / 5.0 + 32.0))

        high_temp_f = None
        low_temp_f = None
        for period in periods:
            temp = period.get("temperature")
            if temp is None:
                continue
            if period.get("temperatureUnit") == "C":
                temp = int(round(temp * 9.0 / 5.0 + 32.0))
            else:
                temp = int(round(temp))

            if period.get("isDaytime") and high_temp_f is None:
                high_temp_f = temp
            elif not period.get("isDaytime") and low_temp_f is None:
                low_temp_f = temp

            if high_temp_f is not None and low_temp_f is not None:
                break

        precip_probability = 0
        forecast_desc = ""
        is_daytime = True
        if periods:
            first_period = periods[0]
            if first_period.get("isDaytime") is not None:
                is_daytime = bool(first_period.get("isDaytime"))
            if current_temp_f is None and first_period.get("temperature") is not None:
                temp = first_period.get("temperature")
                if first_period.get("temperatureUnit") == "C":
                    current_temp_f = int(round(temp * 9.0 / 5.0 + 32.0))
                else:
                    current_temp_f = int(round(temp))

            precip_obj = first_period.get("probabilityOfPrecipitation") or {}
            precip_val = precip_obj.get("value")
            if precip_val is not None:
                precip_probability = int(round(precip_val))
            forecast_desc = first_period.get("shortForecast") or ""

        obs_desc = obs_props.get("textDescription") or ""
        description = obs_desc or forecast_desc
        condition = self._classify_condition(description)

        return WeatherData(
            current_temp_f=current_temp_f,
            high_temp_f=high_temp_f,
            low_temp_f=low_temp_f,
            precip_probability=precip_probability,
            condition=condition,
            description=description,
            short_forecast=forecast_desc or obs_desc,
            is_daytime=is_daytime,
        )

    @staticmethod
    def _classify_condition(description):
        text = (description or "").lower()
        if "thunder" in text or "t-storm" in text or "lightning" in text:
            return WeatherCondition.THUNDERSTORM
        if (
            "snow" in text
            or "blizzard" in text
            or "flurr" in text
            or "sleet" in text
            or "ice" in text
            or "freezing" in text
        ):
            return WeatherCondition.SNOW
        if "heavy rain" in text or "downpour" in text:
            return WeatherCondition.HEAVY_RAIN
        if "rain" in text or "shower" in text or "drizzle" in text:
            return WeatherCondition.RAIN
        if "wind" in text or "breezy" in text or "gust" in text:
            return WeatherCondition.WINDY
        if "cold" in text or "frigid" in text or "frost" in text:
            return WeatherCondition.COLD
        if "overcast" in text or "fog" in text or "mist" in text or "haze" in text or "smoke" in text:
            return WeatherCondition.HEAVY_CLOUDS
        if (
            "partly" in text
            or "mostly sunny" in text
            or "mostly clear" in text
            or "few clouds" in text
            or "scattered" in text
        ):
            return WeatherCondition.PARTLY_CLOUDY
        if "cloud" in text:
            return WeatherCondition.CLOUDY
        return WeatherCondition.SUNNY
