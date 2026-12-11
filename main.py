import os
import board
import displayio

from adafruit_matrixportal.matrixportal import MatrixPortal
from adafruit_datetime import datetime,timedelta

import logging_extra
from train_predictor import TrainPredictor, TrainPredictorDependencies
from weather_predictor import WeatherPredictor, WeatherPredictorDependencies
from time_conversion import TimeConversion, TimeConversionDependencies, parse_time_of_day
from display import Display, DisplayDependencies, get_line_color
from application import Application, ApplicationDependencies

matrix_portal = MatrixPortal(status_neopixel=board.NEOPIXEL)

aio_feed_name = os.getenv("ADAFRUIT_AIO_FEED_NAME")

log_levels = logging_extra.LogLevels(aio_handler=logging_extra.INFO, print_handler=logging_extra.DEBUG)
logger = logging_extra.newLogger(logging_extra.LoggerDependencies(matrix_portal, aio_feed_name=aio_feed_name), log_levels)

mbta_api_key = os.getenv("MBTA_API_KEY")
if mbta_api_key is None:
    logger.error("missing MBTA API key")
    raise KeyError("missing MBTA API key")

mbta_stop_id = os.getenv("MBTA_STOP_ID")
if mbta_stop_id is None:
    logger.error("missing MBTA stop ID")
    raise KeyError("missing MBTA stop ID")

mbta_route_id = os.getenv("MBTA_ROUTE_ID")

mbta_direction_id = os.getenv("MBTA_DIRECTION_ID")
if mbta_direction_id is not None and str(mbta_direction_id) != "":
    mbta_direction_id = int(mbta_direction_id)
else:
    mbta_direction_id = None

train_warning_seconds = os.getenv("TRAIN_WARNING_SECONDS")
if train_warning_seconds is not None and str(train_warning_seconds) != "":
    train_warning_seconds = int(train_warning_seconds)
else:
    train_warning_seconds = 0

display_title = os.getenv("DISPLAY_TITLE") or "MBTA"
display_imminent_text = os.getenv("DISPLAY_IMMINENT_TEXT") or "Boarding"
line_color = get_line_color(os.getenv("MBTA_LINE_COLOR"), logger=logger)

poll_interval_seconds = os.getenv("MBTA_POLL_INTERVAL_SECONDS")
if poll_interval_seconds is not None and str(poll_interval_seconds) != "":
    poll_interval_seconds = int(poll_interval_seconds)
else:
    poll_interval_seconds = 30

nws_station_id = os.getenv("NWS_STATION_ID")
nws_gridpoint = os.getenv("NWS_GRIDPOINT")

weather_poll_interval_seconds = os.getenv("WEATHER_POLL_INTERVAL_SECONDS")
if weather_poll_interval_seconds is not None and str(weather_poll_interval_seconds) != "":
    weather_poll_interval_seconds = int(weather_poll_interval_seconds)
else:
    weather_poll_interval_seconds = 600

train_display_seconds = os.getenv("TRAIN_DISPLAY_SECONDS")
if train_display_seconds is not None and str(train_display_seconds) != "":
    train_display_seconds = int(train_display_seconds)
else:
    train_display_seconds = 20

weather_display_seconds = os.getenv("WEATHER_DISPLAY_SECONDS")
if weather_display_seconds is not None and str(weather_display_seconds) != "":
    weather_display_seconds = int(weather_display_seconds)
else:
    weather_display_seconds = 5

sleep_start = parse_time_of_day(os.getenv("SLEEP_START_TIME"))
sleep_end = parse_time_of_day(os.getenv("SLEEP_END_TIME"))

train_predictor = TrainPredictor(
    TrainPredictorDependencies(
        matrix_portal.network,
        datetime,
        timedelta,
        datetime.now,
        mbta_api_key,
        logger,
        stop_id=mbta_stop_id,
        route_id=mbta_route_id,
        direction_id=mbta_direction_id,
    ),
    trainWarningSeconds=train_warning_seconds,
)

weather_predictor = None
if nws_station_id and nws_gridpoint:
    weather_predictor = WeatherPredictor(
        WeatherPredictorDependencies(
            matrix_portal.network,
            logger,
            station_id=nws_station_id,
            gridpoint=nws_gridpoint,
        )
    )

time_conversion = TimeConversion(TimeConversionDependencies(datetime.now), imminent_text=display_imminent_text)
display = Display(
    DisplayDependencies(matrix_portal, time_conversion, logger, displayio),
    text_scroll_delay=0.1,
    train_frame_duration=0.08,
    title=display_title,
    line_color=line_color,
)

app = Application(
    ApplicationDependencies(
        matrix_portal,
        train_predictor,
        time_conversion,
        display,
        datetime.now,
        logger,
        weather_predictor=weather_predictor,
    ),
    poll_interval_seconds=poll_interval_seconds,
    weather_poll_interval_seconds=weather_poll_interval_seconds,
    train_display_seconds=train_display_seconds,
    weather_display_seconds=weather_display_seconds,
    sleep_start=sleep_start,
    sleep_end=sleep_end,
)

app.run()