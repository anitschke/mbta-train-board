from time_conversion import TimeConversion, TimeConversionDependencies, parse_time_of_day, is_in_sleep_window
from datetime import datetime
import unittest


def mock_now_func(timeOfNow):
    return lambda : datetime.fromisoformat(timeOfNow).replace(tzinfo=None)
    
class Test_relative_time_from_now(unittest.TestCase):
    def run_test(self, now, time_str, exp_result, imminent_text="Boarding"):
        now_func = mock_now_func(now)
        deps = TimeConversionDependencies(nowFcn=now_func)
        time_conv = TimeConversion(deps, imminent_text=imminent_text)
        train_time = datetime.fromisoformat(time_str).replace(tzinfo=None)
        act_result = time_conv.relative_time_from_now(train_time)
        self.assertEqual(act_result, exp_result)

    def test_custom_imminent_text(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T05:06:30", exp_result="Departing", imminent_text="Departing")

    def test_time_already_gone_past(self):
        self.run_test(now="2025-10-22T05:07:00", time_str="2025-10-22T05:06:00", exp_result="Boarding")

    def test_less_than_1min(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T05:06:30", exp_result="Boarding")

    def test_1min_0s(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T05:07:00", exp_result="Boarding")

    def test_1min_10s(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T05:07:10", exp_result="1min")

    def test_1min_50s(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T05:07:50", exp_result="2min")

    def test_2min_10s(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T05:08:10", exp_result="2min")

    def test_1h_0min_10s(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T06:06:10", exp_result="1h")

    def test_1h_1min_10s(self):
        self.run_test(now="2025-10-22T05:06:00", time_str="2025-10-22T06:07:10", exp_result="1h 1min")


class Test_sleep_window(unittest.TestCase):
    def test_parse_time_of_day(self):
        self.assertEqual(parse_time_of_day("23:00"), (23, 0))
        self.assertEqual(parse_time_of_day("06:30"), (6, 30))
        self.assertEqual(parse_time_of_day(" 7:05 "), (7, 5))
        self.assertIsNone(parse_time_of_day(None))
        self.assertIsNone(parse_time_of_day(""))
        with self.assertRaises(ValueError):
            parse_time_of_day("25:00")
        with self.assertRaises(ValueError):
            parse_time_of_day("12:60")
        with self.assertRaises(ValueError):
            parse_time_of_day("invalid")

    def test_disabled_when_unset_or_equal(self):
        now = datetime(2026, 12, 11, 23, 30)
        self.assertFalse(is_in_sleep_window(now, None, (6, 30)))
        self.assertFalse(is_in_sleep_window(now, (23, 0), None))
        self.assertFalse(is_in_sleep_window(now, None, None))
        self.assertFalse(is_in_sleep_window(now, (23, 0), (23, 0)))

    def test_overnight_window(self):
        start = (23, 0)
        end = (6, 30)
        self.assertFalse(is_in_sleep_window(datetime(2026, 12, 11, 22, 59), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 11, 23, 0), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 11, 23, 45), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 12, 0, 0), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 12, 3, 0), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 12, 6, 29), start, end))
        self.assertFalse(is_in_sleep_window(datetime(2026, 12, 12, 6, 30), start, end))
        self.assertFalse(is_in_sleep_window(datetime(2026, 12, 12, 12, 0), start, end))

    def test_same_day_window(self):
        start = (1, 0)
        end = (6, 0)
        self.assertFalse(is_in_sleep_window(datetime(2026, 12, 12, 0, 59), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 12, 1, 0), start, end))
        self.assertTrue(is_in_sleep_window(datetime(2026, 12, 12, 5, 59), start, end))
        self.assertFalse(is_in_sleep_window(datetime(2026, 12, 12, 6, 0), start, end))


if __name__ == '__main__':
    unittest.main()