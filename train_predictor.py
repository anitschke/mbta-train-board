import gc
import time
from collections_extra import LimitedSizeOrderedSet

# The MBTA V3 API documentation can be found at:
# https://www.mbta.com/developers/v3-api
#
# We query the /predictions endpoint directly for real-time upcoming train
# departures/arrivals at the configured MBTA stop ID (e.g. "place-hsmnl" or
# "place-FB-0275"), matching the live predictions shown in the MBTA Go app.
#
# The "fields" query parameter uses sparse fieldsets to only request the data
# we need. See https://www.mbta.com/developers/v3-api/best-practices#sparse-fieldsets
DEFAULT_STOP_ID = "place-FB-0275"

# Direction Enum
#
# In the MBTA V3 API:
#   direction_id: integer direction in which trip is traveling: 0 or 1.
#   Typically 0 = Outbound, 1 = Inbound.
class Direction:
    OUT_BOUND = 0
    IN_BOUND = 1

def direction_str(direction):
    if direction == Direction.OUT_BOUND:
        return "OUT"
    if direction == Direction.IN_BOUND:
        return "IN"
    return "UNKNOWN"

# MBTA V3 alert effects that indicate rail service is not running at the stop.
SERVICE_ALERT_EFFECTS = ("SUSPENSION", "NO_SERVICE", "SHUTTLE", "STATION_CLOSURE")

class ServiceAlert:
    def __init__(self, effect, short_header, end_time=None, timeframe=""):
        self.effect = effect
        self.short_header = short_header
        self.end_time = end_time
        self.timeframe = timeframe

    def __str__(self):
        return self.__repr__()

    def __repr__(self):
        return f"ServiceAlert(effect={self.effect}, short_header='{self.short_header}', end_time={self.end_time}, timeframe='{self.timeframe}')"

# TrainArrival represents a predicted train arrival/departure at a station.
class TrainArrival:
    def __init__(self, schedule_id, time, direction):
        self.schedule_id = schedule_id
        self.time = time
        self.direction = direction

    def __str__(self):
        return self.__repr__()

    def __repr__(self):
        return f"TrainArrival(schedule_id={self.schedule_id}, time={self.time}, direction={direction_str(self.direction)})"

    @staticmethod
    def sort_by_time(train):
        return train.time

# TrainWarning is a warning for an arriving/departing train.
#
# should_stop() can be called to determine if the warning can stop being
# displayed to the user.
class TrainWarning:
    def __init__(self, end_monotonic, direction):
        self._end_monotonic = end_monotonic
        self.direction = direction

    def should_stop(self) -> bool:
        return time.monotonic() > self._end_monotonic

class TrainPredictorDependencies:
    def __init__(self, network, datetime, timedelta, nowFcn, mbta_api_key, logger, stop_id=DEFAULT_STOP_ID, route_id=None, direction_id=None):
        self.network = network
        self.datetime = datetime
        self.timedelta = timedelta
        self.nowFcn = nowFcn
        self.mbta_api_key = mbta_api_key
        self.logger = logger
        self.stop_id = stop_id
        self.route_id = route_id
        self.direction_id = direction_id

# TrainPredictor fetches real-time upcoming train predictions for an MBTA stop
# from the MBTA V3 /predictions API.
class TrainPredictor:
    def __init__(self, dependencies: TrainPredictorDependencies, filterResultsAfterSeconds=30, trainWarningSeconds=0):
        self._network = dependencies.network
        self._datetime = dependencies.datetime
        self._timedelta = dependencies.timedelta
        self._nowFcn = dependencies.nowFcn
        self._logger = dependencies.logger
        self._stop_id = dependencies.stop_id
        self._route_id = dependencies.route_id
        self._direction_id = dependencies.direction_id

        self._filterResultsAfterSeconds = filterResultsAfterSeconds
        self._trainWarningOffset = self._timedelta(seconds=trainWarningSeconds)

        self._arrived_trains = LimitedSizeOrderedSet(100)

        self._mbta_api_headers = {
            "accept": "application/vnd.api+json"
        }
        if dependencies.mbta_api_key is not None:
            self._mbta_api_headers["x-api-key"] = dependencies.mbta_api_key

        # The MBTA API responds with a content type header of
        # "application/vnd.api+json". When the matrix portal looks at the
        # response from this API it looks at the content type header to decide
        # if it can parse the response into JSON. But the matrix portal doesn't
        # have "application/vnd.api+json" in its list of default JSON content
        # types so we need to add that in order for it to correctly recognize
        # the response as JSON.
        if self._network is not None:
            self._network.add_json_content_type("application/vnd.api+json")

    def _get_data_source_url(self):
        url = (
            "https://api-v3.mbta.com/predictions?"
            f"filter[stop]={self._stop_id}&"
            "sort=departure_time&"
            "fields[prediction]=arrival_time,departure_time,direction_id,schedule_relationship"
        )
        if self._route_id:
            url += f"&filter[route]={self._route_id}"
        if self._direction_id is not None:
            url += f"&filter[direction_id]={self._direction_id}"
        return url

    def _get_alerts_url(self):
        url = (
            "https://api-v3.mbta.com/alerts?"
            f"filter[stop]={self._stop_id}&"
            "filter[activity]=BOARD&"
            "filter[datetime]=NOW&"
            "fields[alert]=effect,short_header,header,active_period,timeframe"
        )
        if self._route_id:
            url += f"&filter[route]={self._route_id}"
        return url

    # next_trains gets the next count trains sorted by expected time.
    # Returns a list of length count (padded with None if not enough trains).
    def next_trains(self, count):
        predictions_json = self._fetch_predictions()
        results = self._analyze_data(count, predictions_json)
        gc.collect()
        return results

    # active_service_alert queries the MBTA /alerts endpoint for active
    # service-stopping alerts (suspension, shuttle, closure) at this stop.
    # Intended to be called only when next_trains returns no upcoming trains.
    def active_service_alert(self):
        alerts_json = self._fetch_alerts()
        alert = self._analyze_alerts(alerts_json)
        gc.collect()
        return alert

    def train_passing_warning(self, train: TrainArrival):
        if train is None:
            return None

        now = self._nowFcn()
        warning_start_time = train.time - self._trainWarningOffset
        if warning_start_time > now:
            return None
        warning_stop_time = train.time
        remaining_seconds = (warning_stop_time - now).total_seconds()
        if remaining_seconds <= 0:
            return None
        now_monotonic = time.monotonic()
        end_monotonic = now_monotonic + remaining_seconds

        return TrainWarning(end_monotonic, train.direction)

    # mark_train_arrived marks the train as arrived to ensure that it is
    # filtered out from future next_trains calls.
    def mark_train_arrived(self, train):
        self._logger.debug(f"marking '{train.schedule_id}' as arrived")
        self._arrived_trains.add(train.schedule_id)

    # Clear cached arrived train IDs nightly.
    def clear_cache(self):
        self._arrived_trains.clear()

    def _fetch_predictions(self):
        timeout = 10
        response = self._network.fetch(self._get_data_source_url(), headers=self._mbta_api_headers, timeout=timeout)
        if response.status_code != 200:
            raise RuntimeError(f"Failed to fetch data from MBTA API. status_code: {response.status_code} response: {response.text}")
        return response.json()

    def _fetch_alerts(self):
        timeout = 10
        response = self._network.fetch(self._get_alerts_url(), headers=self._mbta_api_headers, timeout=timeout)
        if response.status_code != 200:
            raise RuntimeError(f"Failed to fetch alerts from MBTA API. status_code: {response.status_code} response: {response.text}")
        return response.json()

    def _analyze_alerts(self, alerts_json):
        for item in alerts_json.get("data", []):
            attrs = item.get("attributes", {})
            effect = attrs.get("effect")
            if effect in SERVICE_ALERT_EFFECTS:
                short_header = (attrs.get("short_header") or attrs.get("header") or "").strip()
                timeframe = (attrs.get("timeframe") or "").strip()
                end_time = None
                for period in attrs.get("active_period") or []:
                    end_str = period.get("end")
                    if end_str:
                        end_time = self._parse_time(end_str)
                        if end_time is not None:
                            break
                return ServiceAlert(effect, short_header, end_time=end_time, timeframe=timeframe)
        return None

    def _compute_train(self, prediction_id, prediction):
        self._logger.debug(f"Computing '{prediction_id}'")

        # If we know the train has already arrived then ignore it
        if prediction_id in self._arrived_trains:
            self._logger.debug(f"Filtering '{prediction_id}'. marked as arrived")
            return None

        # Ignore skipped or cancelled trips
        relationship = prediction.get("schedule_relationship")
        if relationship in ("SKIPPED", "CANCELLED"):
            self._logger.debug(f"Filtering '{prediction_id}'. schedule_relationship={relationship}")
            return None

        station_time = self._parse_time(prediction.get("departure_time") or prediction.get("arrival_time"))
        if station_time is None:
            self._logger.debug(f"Filtering '{prediction_id}'. station time not available")
            return None

        direction = prediction.get("direction_id")
        train = TrainArrival(prediction_id, station_time, direction)

        # Remove any times more than self._filterResultsAfterSeconds in the past
        now = self._nowFcn()
        if (train.time - now).total_seconds() < (-1 * self._filterResultsAfterSeconds):
            self._logger.debug(f"Filtering '{prediction_id}'. time ({train.time}) is in the past")
            return None

        return train

    def _parse_time(self, time_str):
        if not time_str:
            return None
        return self._datetime.fromisoformat(time_str).replace(tzinfo=None)

    def _analyze_data(self, count, predictions_json):
        trains = []

        for item in predictions_json.get("data", []):
            prediction_attrs = item.get("attributes", {})
            train = self._compute_train(item.get("id"), prediction_attrs)
            if train is not None:
                trains.append(train)

        trains.sort(key=TrainArrival.sort_by_time)

        # We only need "count" times as we only display that many on the board. So we
        # will trim or pad the array so we always have "count" values:
        while len(trains) < count:
            trains.append(None)
        trains = trains[:count]

        return trains
