def parse_time_of_day(time_str):
    if not time_str:
        return None
    parts = str(time_str).strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format '{time_str}', expected HH:MM")
    hour = int(parts[0])
    minute = int(parts[1])
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        raise ValueError(f"Time out of range '{time_str}', expected 00:00 to 23:59")
    return (hour, minute)


def is_in_sleep_window(now, sleep_start, sleep_end):
    if sleep_start is None or sleep_end is None:
        return False
    start_minutes = sleep_start[0] * 60 + sleep_start[1]
    end_minutes = sleep_end[0] * 60 + sleep_end[1]
    if start_minutes == end_minutes:
        return False
    now_minutes = now.hour * 60 + now.minute
    if start_minutes < end_minutes:
        return start_minutes <= now_minutes < end_minutes
    # Overnight window (e.g. 23:00 -> 06:30)
    return now_minutes >= start_minutes or now_minutes < end_minutes


class TimeConversionDependencies:
    def __init__(self, nowFcn):
        self.nowFcn = nowFcn


class TimeConversion:
    def __init__(self, dependencies: TimeConversionDependencies, imminent_text="Boarding"):
        self._nowFcn = dependencies.nowFcn
        self._imminent_text = imminent_text

    # relative_time_from_now converts a datetime into a human readable time
    # relative to the current time. For example "1h 25min".
    def relative_time_from_now(self, train_time):

        # When we look at times we need to make sure we remove any time zone
        # information or else we get "CircuitPython does not currently implement
        # time.gmtime" errors.
        now = self._nowFcn()
        time_in_seconds = (train_time-now).total_seconds()

        if time_in_seconds <= 60:
            return self._imminent_text

        # I debated if I should use round, floor or ceil here. The MBTA best
        # practices page https://www.mbta.com/developers/v3-api/best-practices
        # says that for countdown display guide lines:
        #
        #    Round the seconds value to the nearest whole number of minutes,
        #    rounding up if exactly in-between; call this value "minutes."
        #
        # So we will use round here.
        time_in_minutes = round(time_in_seconds/60)
        if time_in_minutes < 60:
            return  f"{time_in_minutes}min"

        time_in_hours, extra_minutes = divmod(time_in_minutes, 60.0)
        if extra_minutes == 0:
            return f"{int(time_in_hours)}h"
        else:
            return f"{int(time_in_hours)}h {int(extra_minutes)}min"