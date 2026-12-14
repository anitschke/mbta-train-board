from train_predictor import TrainPredictor, TrainPredictorDependencies, Direction, TrainWarning, TrainArrival, ServiceAlert
from datetime import datetime, timedelta
import time
import json
import unittest
import urllib.request
import logging

mock_logger = logging.getLogger("mock")

def datetime_from_iso_format(iso):
    return datetime.fromisoformat(iso).replace(tzinfo=None)

def mock_now_func(timeOfNow):
    return lambda : datetime_from_iso_format(timeOfNow)

def make_prediction(pred_id, departure_time=None, arrival_time=None, direction_id=Direction.IN_BOUND, schedule_relationship=None):
    return {
        "id": pred_id,
        "type": "prediction",
        "attributes": {
            "arrival_time": arrival_time,
            "departure_time": departure_time,
            "direction_id": direction_id,
            "schedule_relationship": schedule_relationship,
        },
    }

class MockResponse:
    def __init__(self, status_code, jsonResponse, textResponse):
        self.status_code = status_code
        self._jsonResponse = jsonResponse
        self.text = textResponse

    def json(self):
        return self._jsonResponse

class MockNetwork:
    def add_json_content_type(self, type):
        return

    # This fetch method is a test double that attempts to replicate the behavior
    # of the circuit python portal base fetch method so we can test out our
    # code in CPython.
    def fetch(self, url, headers = {}, timeout=30):
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req) as response:
                data = response.read()
                text = data.decode('utf-8')
                jsonData = json.loads(text)
                return MockResponse(response.status, jsonData, text)
        except urllib.error.HTTPError as e:
            data = e.read()
            text = data.decode('utf-8')
            jsonData = json.loads(text)
            return MockResponse(e.code, jsonData, text)

class Test_fetch_predictions(unittest.TestCase):
    def test_fetch(self):
        deps = TrainPredictorDependencies(MockNetwork(), datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)
        response = train_predictor._fetch_predictions()
        self.assertIn("data", response)

    def test_bad_api_key(self):
        deps = TrainPredictorDependencies(MockNetwork(), datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key="this_is_a_bad_API_key", logger=mock_logger)
        train_predictor = TrainPredictor(deps)
        with self.assertRaisesRegex(RuntimeError, "Failed to fetch data from MBTA API. status_code: 403 response:"):
            train_predictor._fetch_predictions()

class Test_data_source_url(unittest.TestCase):
    def test_default_stop_url(self):
        deps = TrainPredictorDependencies(network=None, datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)
        url = train_predictor._get_data_source_url()
        self.assertTrue(url.startswith("https://api-v3.mbta.com/predictions?"))
        self.assertIn("filter[stop]=place-FB-0275", url)
        self.assertIn("sort=departure_time", url)
        self.assertNotIn("filter[route]", url)
        self.assertNotIn("filter[direction_id]", url)

    def test_custom_stop_and_route_url(self):
        deps = TrainPredictorDependencies(network=None, datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger, stop_id="place-davis", route_id="Red")
        train_predictor = TrainPredictor(deps)
        url = train_predictor._get_data_source_url()
        self.assertIn("filter[stop]=place-davis", url)
        self.assertIn("filter[route]=Red", url)
        self.assertNotIn("filter[direction_id]", url)

    def test_direction_id_zero_url(self):
        deps = TrainPredictorDependencies(network=None, datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger, stop_id="place-alfcl", direction_id=0)
        train_predictor = TrainPredictor(deps)
        url = train_predictor._get_data_source_url()
        self.assertIn("filter[stop]=place-alfcl", url)
        self.assertIn("filter[direction_id]=0", url)

    def test_direction_id_one_url(self):
        deps = TrainPredictorDependencies(network=None, datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger, stop_id="place-alfcl", direction_id=1)
        train_predictor = TrainPredictor(deps)
        url = train_predictor._get_data_source_url()
        self.assertIn("filter[stop]=place-alfcl", url)
        self.assertIn("filter[direction_id]=1", url)

    def test_alerts_url(self):
        deps = TrainPredictorDependencies(network=None, datetime=None, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger, stop_id="place-hsmnl", route_id="Green-E")
        train_predictor = TrainPredictor(deps)
        url = train_predictor._get_alerts_url()
        self.assertTrue(url.startswith("https://api-v3.mbta.com/alerts?"))
        self.assertIn("filter[stop]=place-hsmnl", url)
        self.assertIn("filter[route]=Green-E", url)
        self.assertIn("filter[activity]=BOARD", url)
        self.assertIn("filter[datetime]=NOW", url)


class Test_analyze_alerts(unittest.TestCase):
    def _create_predictor(self):
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=None, mbta_api_key=None, logger=mock_logger)
        return TrainPredictor(deps)

    def test_returns_suspension_alert(self):
        predictor = self._create_predictor()
        alerts_json = {
            "data": [
                {"id": "a1", "attributes": {"effect": "DELAY", "short_header": "Minor delays"}},
                {
                    "id": "a2",
                    "attributes": {
                        "effect": "SUSPENSION",
                        "short_header": "Green Line E suspended between Copley and Heath St",
                        "timeframe": "later today",
                        "active_period": [{"start": "2026-12-14T05:00:00-05:00", "end": "2026-12-14T15:00:00-05:00"}],
                    },
                },
            ]
        }
        alert = predictor._analyze_alerts(alerts_json)
        self.assertIsInstance(alert, ServiceAlert)
        self.assertEqual(alert.effect, "SUSPENSION")
        self.assertEqual(alert.short_header, "Green Line E suspended between Copley and Heath St")
        self.assertEqual(alert.end_time.isoformat(), "2026-12-14T15:00:00")
        self.assertEqual(alert.timeframe, "later today")

    def test_falls_back_to_header_when_short_header_missing(self):
        predictor = self._create_predictor()
        alerts_json = {
            "data": [
                {"id": "a1", "attributes": {"effect": "SHUTTLE", "short_header": None, "header": "Shuttle buses replacing service"}},
            ]
        }
        alert = predictor._analyze_alerts(alerts_json)
        self.assertIsNotNone(alert)
        self.assertEqual(alert.effect, "SHUTTLE")
        self.assertEqual(alert.short_header, "Shuttle buses replacing service")

    def test_returns_none_for_non_stopping_alerts_or_empty(self):
        predictor = self._create_predictor()
        alerts_json = {
            "data": [
                {"id": "a1", "attributes": {"effect": "ELEVATOR_CLOSURE", "short_header": "Elevator out"}},
                {"id": "a2", "attributes": {"effect": "DELAY", "short_header": "10 min delays"}},
            ]
        }
        self.assertIsNone(predictor._analyze_alerts(alerts_json))
        self.assertIsNone(predictor._analyze_alerts({"data": []}))

class Test_analyze_data(unittest.TestCase):
    def test_prefers_departure_time_over_arrival_time(self):
        mock_now = mock_now_func('2025-10-22T23:04:00-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)

        data = {
            "data": [
                make_prediction(
                    "pred-1",
                    arrival_time="2025-10-22T23:05:00-04:00",
                    departure_time="2025-10-22T23:05:30-04:00",
                    direction_id=Direction.OUT_BOUND,
                )
            ]
        }

        result = train_predictor._analyze_data(1, data)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].schedule_id, "pred-1")
        self.assertEqual(result[0].direction, Direction.OUT_BOUND)
        self.assertEqual(result[0].time.isoformat(), "2025-10-22T23:05:30")

    def test_falls_back_to_arrival_time_when_no_departure(self):
        mock_now = mock_now_func('2025-10-22T23:04:00-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)

        data = {
            "data": [
                make_prediction(
                    "pred-1",
                    arrival_time="2025-10-22T23:04:53-04:00",
                    departure_time=None,
                    direction_id=Direction.OUT_BOUND,
                )
            ]
        }

        result = train_predictor._analyze_data(1, data)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].direction, Direction.OUT_BOUND)
        self.assertEqual(result[0].time.isoformat(), "2025-10-22T23:04:53")

    def test_filters_cancelled_skipped_and_missing_times(self):
        mock_now = mock_now_func('2025-10-22T23:04:00-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)

        data = {
            "data": [
                make_prediction("pred-cancelled", departure_time="2025-10-22T23:05:00-04:00", schedule_relationship="CANCELLED"),
                make_prediction("pred-skipped", departure_time="2025-10-22T23:06:00-04:00", schedule_relationship="SKIPPED"),
                make_prediction("pred-no-time", departure_time=None, arrival_time=None),
                make_prediction("pred-added", departure_time="2025-10-22T23:08:00-04:00", schedule_relationship="ADDED"),
            ]
        }

        result = train_predictor._analyze_data(3, data)
        self.assertEqual(result[0].schedule_id, "pred-added")
        self.assertIsNone(result[1])
        self.assertIsNone(result[2])

    def test_multiple_results_sorted_and_padded(self):
        mock_now = mock_now_func('2025-10-22T04:06:00-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)

        data = {
            "data": [
                make_prediction("pred-later", departure_time="2025-10-22T06:06:00-04:00", direction_id=Direction.OUT_BOUND),
                make_prediction("pred-sooner", departure_time="2025-10-22T05:06:00-04:00", direction_id=Direction.IN_BOUND),
            ]
        }

        result = train_predictor._analyze_data(3, data)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0].schedule_id, "pred-sooner")
        self.assertEqual(result[0].direction, Direction.IN_BOUND)
        self.assertEqual(result[1].schedule_id, "pred-later")
        self.assertEqual(result[1].direction, Direction.OUT_BOUND)
        self.assertIsNone(result[2])

    def test_old_results_filtered(self):
        mock_now = mock_now_func('2025-10-22T05:06:20-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps, filterResultsAfterSeconds=10)

        data = {
            "data": [
                make_prediction("pred-past", departure_time="2025-10-22T05:06:00-04:00", direction_id=Direction.IN_BOUND),
                make_prediction("pred-future", departure_time="2025-10-22T06:06:00-04:00", direction_id=Direction.OUT_BOUND),
            ]
        }

        result = train_predictor._analyze_data(3, data)
        self.assertEqual(result[0].schedule_id, "pred-future")
        self.assertIsNone(result[1])
        self.assertIsNone(result[2])

    def test_data_array_empty_and_missing(self):
        mock_now = mock_now_func('2025-10-22T23:04:00-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)

        self.assertEqual(train_predictor._analyze_data(1, {"data": []}), [None])
        self.assertEqual(train_predictor._analyze_data(1, {}), [None])

    def test_mark_train_arrived_and_clear_cache(self):
        mock_now = mock_now_func('2025-10-22T04:06:00-04:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps)

        data = {
            "data": [
                make_prediction("pred-1", departure_time="2025-10-22T05:06:00-04:00"),
                make_prediction("pred-2", departure_time="2025-10-22T06:06:00-04:00"),
            ]
        }

        result = train_predictor._analyze_data(1, data)
        self.assertEqual(result[0].schedule_id, "pred-1")

        train_predictor.mark_train_arrived(result[0])
        result = train_predictor._analyze_data(1, data)
        self.assertEqual(result[0].schedule_id, "pred-2")

        train_predictor.clear_cache()
        result = train_predictor._analyze_data(1, data)
        self.assertEqual(result[0].schedule_id, "pred-1")

class Test_train_passing_warning(unittest.TestCase):
    def create_predictor(self):
        mock_now = mock_now_func('2025-10-22T02:00:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        return TrainPredictor(deps, trainWarningSeconds=60)

    def test_train_is_far(self):
        train_predictor = self.create_predictor()
        train = TrainArrival("mockId", datetime_from_iso_format("2025-10-22T03:00:00"), Direction.IN_BOUND)
        self.assertIsNone(train_predictor.train_passing_warning(train))

    def test_train_is_close(self):
        train_predictor = self.create_predictor()
        monotonic_now = time.monotonic()
        train = TrainArrival("mockId", datetime_from_iso_format("2025-10-22T02:00:30"), Direction.IN_BOUND)
        warning = train_predictor.train_passing_warning(train)
        self.assertIsNotNone(warning)
        self.assertEqual(warning.direction, Direction.IN_BOUND)
        self.assertAlmostEqual(monotonic_now + 30, warning._end_monotonic, delta=1)

    def test_warning_cutoff(self):
        train_predictor = self.create_predictor()

        train = TrainArrival("mockId", datetime_from_iso_format("2025-10-22T02:00:59"), Direction.IN_BOUND)
        self.assertIsNotNone(train_predictor.train_passing_warning(train))

        train = TrainArrival("mockId", datetime_from_iso_format("2025-10-22T02:01:01"), Direction.IN_BOUND)
        self.assertIsNone(train_predictor.train_passing_warning(train))

        train = TrainArrival("mockId", datetime_from_iso_format("2025-10-22T01:59:59"), Direction.IN_BOUND)
        self.assertIsNone(train_predictor.train_passing_warning(train))

    def test_warning_disabled_when_zero(self):
        mock_now = mock_now_func('2025-10-22T02:00:00')
        deps = TrainPredictorDependencies(network=None, datetime=datetime, timedelta=timedelta, nowFcn=mock_now, mbta_api_key=None, logger=mock_logger)
        train_predictor = TrainPredictor(deps, trainWarningSeconds=0)
        train = TrainArrival("mockId", datetime_from_iso_format("2025-10-22T02:00:30"), Direction.IN_BOUND)
        self.assertIsNone(train_predictor.train_passing_warning(train))

class Test_TrainArrival(unittest.TestCase):
    def test_create_arrival(self):
        arrival = TrainArrival("1234", "mock_time", Direction.IN_BOUND)
        self.assertEqual(arrival.schedule_id, "1234")
        self.assertEqual(arrival.time, "mock_time")
        self.assertEqual(arrival.direction, Direction.IN_BOUND)

    def test_sort_by_time(self):
        trains = [
            TrainArrival("0", datetime_from_iso_format("2025-10-22T05:00:00"), Direction.IN_BOUND),
            TrainArrival("1", datetime_from_iso_format("2025-10-22T01:00:00"), Direction.IN_BOUND),
            TrainArrival("2", datetime_from_iso_format("2025-10-22T03:00:00"), Direction.IN_BOUND),
            TrainArrival("3", datetime_from_iso_format("2025-10-22T02:00:00"), Direction.IN_BOUND),
            TrainArrival("4", datetime_from_iso_format("2025-10-22T04:00:00"), Direction.IN_BOUND),
        ]

        trains.sort(key=TrainArrival.sort_by_time)

        self.assertEqual(trains[0].schedule_id, "1")
        self.assertEqual(trains[1].schedule_id, "3")
        self.assertEqual(trains[2].schedule_id, "2")
        self.assertEqual(trains[3].schedule_id, "4")
        self.assertEqual(trains[4].schedule_id, "0")

class Test_TrainWarning(unittest.TestCase):
    def test_create_warning(self):
        warning = TrainWarning(0, Direction.IN_BOUND)
        self.assertEqual(warning.direction, Direction.IN_BOUND)

    def test_should_stop(self):
        warning = TrainWarning(time.monotonic() + 1, Direction.IN_BOUND)
        self.assertFalse(warning.should_stop())

        time.sleep(2)

        self.assertTrue(warning.should_stop())

if __name__ == '__main__':
    unittest.main()
