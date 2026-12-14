import time
import gc
from train_predictor import Direction
from weather_predictor import WeatherCondition

ARRIVAL_TIMES_FONT='fonts/6x10.bdf'
ERROR_FONT='fonts/4x6.bdf'

WEATHER_LOW_COLOR = 0x3399FF
WEATHER_HIGH_COLOR = 0xFF3030
ALERT_STATUS_COLOR = 0xFF3030

ALERT_STATUS_TEXT = {
    "SUSPENSION": "No Service",
    "NO_SERVICE": "No Service",
    "SHUTTLE": "Shuttle Bus",
    "STATION_CLOSURE": "Stn Closed",
}

# Maps WeatherCondition -> (start_tile_index, frame_count, scroll_ticks_per_frame) in weather.bmp (16x944)
WEATHER_ANIMATION_FRAMES = {
    WeatherCondition.SUNNY: (0, 6, 4),
    WeatherCondition.PARTLY_CLOUDY: (6, 6, 4),
    WeatherCondition.CLOUDY: (12, 7, 5),
    WeatherCondition.HEAVY_CLOUDS: (19, 8, 4),
    WeatherCondition.RAIN: (27, 6, 2),
    WeatherCondition.HEAVY_RAIN: (33, 6, 2),
    WeatherCondition.THUNDERSTORM: (39, 6, 2),
    WeatherCondition.SNOW: (45, 7, 2),
    WeatherCondition.WINDY: (52, 7, 2),
}

# Official MBTA Brand Guidelines hex colors
MBTA_LINE_COLORS = {
    "green": 0x00843D,
    "red": 0xDA291C,
    "orange": 0xED8B00,
    "blue": 0x003DA5,
    "purple": 0x80276C,
    "silver": 0x7C878E,
}
DEFAULT_LINE_COLOR = MBTA_LINE_COLORS["purple"]

def get_line_color(color_name, logger=None):
    if not color_name:
        return DEFAULT_LINE_COLOR
    normalized = color_name.strip().lower()
    if normalized not in MBTA_LINE_COLORS:
        if logger is not None:
            logger.warning(f"Unknown MBTA_LINE_COLOR '{color_name}', falling back to purple")
        return DEFAULT_LINE_COLOR
    return MBTA_LINE_COLORS[normalized]

class DisplayMode:
    ARRIVAL_TIMES = 1
    TRAIN = 2
    ERROR = 3
    WEATHER = 4
    SLEEP = 5
    ALERT = 6

class DisplayDependencies:
    def __init__(self, matrix_portal, time_conversion, logger, displayio):
        self.matrix_portal = matrix_portal
        self.time_conversion = time_conversion
        self.logger = logger
        self.displayio = displayio

# Display is the class for interacting with the LED board do so things like
# display the arrival times and the train animation when the train gets close
# by.
class Display:
    def __init__(self, dependencies : DisplayDependencies, text_scroll_delay, train_frame_duration, title="MBTA", line_color=DEFAULT_LINE_COLOR):
        self._matrix_portal = dependencies.matrix_portal
        self._time_conversion = dependencies.time_conversion
        self._logger = dependencies.logger
        self._displayio = dependencies.displayio

        self._mode = None
        self._text_scroll_delay = text_scroll_delay
        self._train_frame_duration = train_frame_duration
        self._title = title
        self._line_color = line_color
        
        self._title_text_index = None
        self._arrival_time_indices = None
        self._alert_status_text_index = None
        self._alert_header_text_index = None
        self._alert_end_text_index = None

        self._error_text_index = None

        self._weather_text_indices = None
        self._weather_sprite = None
        self._weather_sprite_group = None
        self._weather_tile_count = 0
        self._weather_anim_start = None
        self._weather_anim_frames = 1
        self._weather_anim_ticks_per_frame = 2
        self._weather_anim_step = 0

    def initialize(self):
        self._initialize_arrival_times()
        self._initialize_weather()
        self._initialize_error()
        self._initialize_train()
        gc.collect()

    def _set_mode(self, mode):
        show_arrival = mode == DisplayMode.ARRIVAL_TIMES
        show_alert = mode == DisplayMode.ALERT
        show_train = mode == DisplayMode.TRAIN
        show_error = mode == DisplayMode.ERROR
        show_weather = mode == DisplayMode.WEATHER

        self._tLogo.hidden = not (show_arrival or show_alert)
        self._set_text_hidden(self._title_text_index, not (show_arrival or show_alert))
        self._set_text_hidden(self._arrival_time_indices[0], not show_arrival)
        self._set_text_hidden(self._arrival_time_indices[1], not show_arrival)
        self._set_text_hidden(self._arrival_time_indices[2], not show_arrival)

        if self._alert_status_text_index is not None:
            self._set_text_hidden(self._alert_status_text_index, not show_alert)
        if self._alert_header_text_index is not None:
            self._set_text_hidden(self._alert_header_text_index, not show_alert)
        if self._alert_end_text_index is not None:
            self._set_text_hidden(self._alert_end_text_index, not show_alert)

        if self._weather_text_indices is not None:
            for idx in self._weather_text_indices:
                self._set_text_hidden(idx, not show_weather)
        if self._weather_sprite_group is not None:
            self._weather_sprite_group.hidden = not show_weather

        if self._error_text_index is not None:
            self._set_text_hidden(self._error_text_index, not show_error)

        if self._train_sprite_group is not None:
            self._train_sprite_group.hidden = not show_train

        self._mode = mode

    def _set_text_hidden(self, text_index:int, hidden:bool):
        self._matrix_portal.text_fields[text_index].get("label").hidden = hidden

    def render_arrival_times(self, trains):
        self._logger.debug("rendering arrival times")
        self._set_mode(DisplayMode.ARRIVAL_TIMES)

        assert(len(trains)== 3, "expecting three train objects to be provided to render_arrival_times")

        times = [self._format_train_time(t) for t in trains]

        self._matrix_portal.set_text(times[0], self._arrival_time_indices[0])
        self._matrix_portal.set_text(times[1], self._arrival_time_indices[1])
        self._matrix_portal.set_text(times[2], self._arrival_time_indices[2])

    def _format_train_time(self, train):
        if train is None:
            # When we have no train we need to return a space character and NOT
            # an empty string. This is to "trick" matrix_portal.set_text into
            # keeping the text label around. Without this trick set_text will
            # remove the label and add it back next time we render which can
            # result in the label showing up incorrectly on top of other
            # elements. See
            # https://github.com/adafruit/Adafruit_CircuitPython_PortalBase/issues/117
            return " "
        return self._time_conversion.relative_time_from_now(train.time)

    def _initialize_arrival_times(self):
        self._logger.debug("initializing arrival times")
        self._title_text_index = self._matrix_portal.add_text( text_font=ARRIVAL_TIMES_FONT, text_position=(15, 3), text=self._title, is_data=False, scrolling=True)
        
        self._arrival_time_indices = [
            self._matrix_portal.add_text( text_font=ARRIVAL_TIMES_FONT, text_position=(16, 11), text="?min", is_data=False),
            self._matrix_portal.add_text( text_font=ARRIVAL_TIMES_FONT, text_position=(16, 19), text="?min", is_data=False),
            self._matrix_portal.add_text( text_font=ARRIVAL_TIMES_FONT, text_position=(16, 27), text="?min", is_data=False),
        ]

        # Alert labels are added before tLogo so scrolling alert text passes
        # underneath the T logo on the left just like the scrolling title.
        self._alert_status_text_index = self._matrix_portal.add_text(
            text_font=ERROR_FONT, text_position=(16, 11), text=" ", text_color=ALERT_STATUS_COLOR, is_data=False
        )
        self._alert_header_text_index = self._matrix_portal.add_text(
            text_font=ARRIVAL_TIMES_FONT, text_position=(16, 19), text=" ", is_data=False
        )
        self._alert_end_text_index = self._matrix_portal.add_text(
            text_font=ARRIVAL_TIMES_FONT, text_position=(16, 27), text=" ", is_data=False
        )
        self._set_text_hidden(self._alert_status_text_index, True)
        self._set_text_hidden(self._alert_header_text_index, True)
        self._set_text_hidden(self._alert_end_text_index, True)

        # When we add the tLogo on the left side of the screen we want the
        # scrolling "Children's Museum of Franklin" to scroll UNDER the T
        # instead of on top of it. With displayio items added to a group last
        # stack on TOP of other layers. So we need to add the tLogo AFTER the
        # text so it stacks on top of the text. We also set the third color
        # palette color as transparent so the text can scroll partly on top of
        # the logo.
        tLogo = self._displayio.OnDiskBitmap('/background.bmp')
        palette = tLogo.pixel_shader
        palette.make_transparent(3)
        palette[1] = self._line_color
        self._tLogo = self._displayio.TileGrid(
                tLogo,
                pixel_shader=palette,
            )
        self._matrix_portal.display.root_group.append(self._tLogo)

        self._mode = DisplayMode.ARRIVAL_TIMES

    def render_alert(self, alert):
        self._logger.debug("rendering service alert")
        self._set_mode(DisplayMode.ALERT)

        status_text = ALERT_STATUS_TEXT.get(alert.effect, "No Service")
        self._matrix_portal.set_text(status_text, self._alert_status_text_index)
        status_label = self._matrix_portal.text_fields[self._alert_status_text_index].get("label")
        status_width = len(status_text) * 4
        status_label.x = 16 + max(0, (48 - status_width) // 2)

        header_text = (alert.short_header or "").strip() or " "
        self._matrix_portal.set_text(header_text, self._alert_header_text_index)
        header_label = self._matrix_portal.text_fields[self._alert_header_text_index].get("label")
        header_label.x = 64

        end_text = self._format_alert_end_time(alert)
        self._matrix_portal.set_text(end_text, self._alert_end_text_index)
        end_label = self._matrix_portal.text_fields[self._alert_end_text_index].get("label")
        end_label.x = 64

    @staticmethod
    def _format_alert_end_time(alert):
        if alert.end_time is not None:
            dt = alert.end_time
            time_str = Display._format_current_time(dt)
            return f"Service Resumes: {dt.month}/{dt.day} {time_str}"
        if alert.timeframe:
            return f"Service Resumes: {alert.timeframe}"
        return " "

    def scroll_alert_text(self):
        header_label = self._matrix_portal.text_fields[self._alert_header_text_index].get("label")
        end_label = self._matrix_portal.text_fields[self._alert_end_text_index].get("label")
        title_label = self._matrix_portal.text_fields[self._title_text_index].get("label")

        def _label_width(label, fallback=""):
            if hasattr(label, "bounding_box") and label.bounding_box is not None:
                return label.bounding_box[2]
            return len(getattr(label, "text", fallback)) * 6

        header_width = _label_width(header_label)
        end_width = _label_width(end_label)
        title_width = _label_width(title_label, self._title)

        start_x = 64
        header_end_x = 16 - header_width
        end_end_x = 16 - end_width
        title_end_x = 16 - title_width

        # Scroll until the longer of short_header and end_time finishes a full pass
        total_steps = max(start_x - header_end_x, start_x - end_end_x)
        header_label.x = start_x
        end_label.x = start_x
        title_label.x = start_x

        for _ in range(total_steps):
            time.sleep(self._text_scroll_delay)
            header_label.x -= 1
            if header_label.x <= header_end_x:
                header_label.x = start_x
            end_label.x -= 1
            if end_label.x <= end_end_x:
                end_label.x = start_x
            title_label.x -= 1
            if title_label.x <= title_end_x:
                title_label.x = start_x

        header_label.x = start_x
        end_label.x = start_x

    def _initialize_weather(self):
        self._logger.debug("initializing weather")
        ICON_WIDTH = 16
        ICON_HEIGHT = 16

        self._weather_text_indices = [
            self._matrix_portal.add_text(text_font=ARRIVAL_TIMES_FONT, text_position=(16, 3), text=" ", is_data=False),
            self._matrix_portal.add_text(text_font=ARRIVAL_TIMES_FONT, text_position=(16, 11), text=" ", is_data=False),
            self._matrix_portal.add_text(text_font=ARRIVAL_TIMES_FONT, text_position=(16, 19), text=" ", text_color=WEATHER_LOW_COLOR, is_data=False),
            self._matrix_portal.add_text(text_font=ARRIVAL_TIMES_FONT, text_position=(40, 19), text=" ", text_color=WEATHER_HIGH_COLOR, is_data=False),
            self._matrix_portal.add_text(text_font=ARRIVAL_TIMES_FONT, text_position=(0, 27), text=" ", is_data=False),
        ]
        for idx in self._weather_text_indices:
            self._set_text_hidden(idx, True)

        bitmap = self._displayio.OnDiskBitmap('/weather.bmp')
        self._weather_sprite = self._displayio.TileGrid(
            bitmap,
            pixel_shader=bitmap.pixel_shader,
            tile_width=ICON_WIDTH,
            tile_height=ICON_HEIGHT,
        )
        cols = int(bitmap.width / ICON_WIDTH)
        rows = int(bitmap.height / ICON_HEIGHT)
        self._weather_tile_count = cols * rows
        self._weather_sprite_group = self._displayio.Group()
        self._weather_sprite_group.y = 3
        self._weather_sprite_group.append(self._weather_sprite)
        self._weather_sprite_group.hidden = True
        self._matrix_portal.display.root_group.append(self._weather_sprite_group)

    def render_weather(self, weather, now):
        self._logger.debug("rendering weather")
        self._set_mode(DisplayMode.WEATHER)

        time_str = self._format_current_time(now)
        temp_str = f"{weather.current_temp_f}\u00b0F" if weather.current_temp_f is not None else "--\u00b0F"
        low_str = f"L{weather.low_temp_f}" if weather.low_temp_f is not None else "L--"
        high_str = f"H{weather.high_temp_f}" if weather.high_temp_f is not None else "H--"
        forecast_str = self._format_forecast_text(weather)

        self._matrix_portal.set_text(time_str, self._weather_text_indices[0])
        self._matrix_portal.set_text(temp_str, self._weather_text_indices[1])
        self._matrix_portal.set_text(low_str, self._weather_text_indices[2])
        self._matrix_portal.set_text(high_str, self._weather_text_indices[3])
        self._matrix_portal.set_text(forecast_str, self._weather_text_indices[4])

        forecast_label = self._matrix_portal.text_fields[self._weather_text_indices[4]].get("label")
        forecast_label.x = 64

        start_tile, frame_count, ticks_per_frame = WEATHER_ANIMATION_FRAMES.get(weather.condition, (0, 6, 2))
        if start_tile != self._weather_anim_start:
            self._weather_anim_start = start_tile
            self._weather_anim_frames = frame_count
            self._weather_anim_ticks_per_frame = ticks_per_frame
            self._weather_anim_step = 0
        tile_index = self._weather_anim_start + (self._weather_anim_step % self._weather_anim_frames)
        if tile_index < 0 or tile_index >= self._weather_tile_count:
            tile_index = 0
        self._weather_sprite[0] = tile_index

    def scroll_weather_text(self):
        label = self._matrix_portal.text_fields[self._weather_text_indices[4]].get("label")
        if hasattr(label, "bounding_box") and label.bounding_box is not None:
            text_width = label.bounding_box[2]
        else:
            text_width = len(getattr(label, "text", "")) * 6

        start_x = 64
        end_x = -text_width
        label.x = start_x
        scroll_tick = 0
        while label.x > end_x:
            time.sleep(self._text_scroll_delay)
            label.x -= 1
            scroll_tick += 1
            if scroll_tick % self._weather_anim_ticks_per_frame == 0 and self._weather_anim_frames > 1:
                self._weather_anim_step = (self._weather_anim_step + 1) % self._weather_anim_frames
                self._weather_sprite[0] = self._weather_anim_start + self._weather_anim_step
        label.x = start_x

    @staticmethod
    def _format_current_time(now):
        hour = now.hour % 12
        if hour == 0:
            hour = 12
        ampm = "AM" if now.hour < 12 else "PM"
        return f"{hour}:{now.minute:02d}{ampm}"

    @staticmethod
    def _format_forecast_text(weather):
        forecast = (weather.short_forecast or weather.description or "").strip()
        return forecast if forecast else " "

    def _initialize_error(self):
        self._error_text_index  = self._matrix_portal.add_text(text_font=ERROR_FONT, text_position=(1, 15), text_wrap=17, text="ERROR Restarting in 1min. Contact Andrew.B.Nitschke@gmail.com")

    def scroll_text(self):
        self._matrix_portal.scroll_text(self._text_scroll_delay)
    
    def _initialize_train(self):
        self._logger.debug("initializing train")
        WIDTH=64
        HEIGHT=32

        bitmap = self._displayio.OnDiskBitmap('/train.bmp')
        self._train_sprite = self._displayio.TileGrid(
            bitmap,
            pixel_shader=bitmap.pixel_shader,
            tile_width=WIDTH,
            tile_height=HEIGHT,
        )

        self._train_sprite_group = self._displayio.Group()
        self._train_sprite_group.append(self._train_sprite)
        self._matrix_portal.display.root_group.append(self._train_sprite_group)

        self._train_frame_count = int(bitmap.height / HEIGHT)

    def render_train(self, direction):
        self._logger.debug("rendering train")
        self._set_mode(DisplayMode.TRAIN)

        # The train animation is setup for an outbound train by default. So if
        # we want to render an inbound train we need to flip the sprite.
        # Otherwise we need to make sure we DON'T flip the sprit (it might have
        # been set to flip_x from last time we rendered a train).
        self._train_sprite.flip_x = direction == Direction.IN_BOUND

        current_frame = 0
        while True:
            time.sleep(self._train_frame_duration)
            current_frame = current_frame + 1
            if current_frame >= self._train_frame_count:
                return

            # Advance to the next frame by using __setitem__ on the
            # sprite_group.
            self._train_sprite_group[0][0] = current_frame

    def render_error(self):
        self._set_mode(DisplayMode.ERROR)

    def render_sleep(self):
        if self._mode != DisplayMode.SLEEP:
            self._logger.debug("entering sleep display mode")
            self._set_mode(DisplayMode.SLEEP)
