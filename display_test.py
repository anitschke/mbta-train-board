from datetime import datetime
import logging
import unittest
from display import (
    Display,
    DisplayDependencies,
    MBTA_LINE_COLORS,
    DEFAULT_LINE_COLOR,
    WEATHER_HIGH_COLOR,
    WEATHER_LOW_COLOR,
    get_line_color,
)
from train_predictor import ServiceAlert
from weather_predictor import WeatherCondition, WeatherData

mock_logger = logging.getLogger("mock")


class MockPalette(list):
    def __init__(self):
        super().__init__([0x000000, 0x7B388C, 0xFFFFFF, 0xFF0000])
        self.transparent_indices = []

    def make_transparent(self, index):
        self.transparent_indices.append(index)


class MockBitmap:
    def __init__(self, path):
        self.path = path
        self.pixel_shader = MockPalette()
        self.width = 16 if "weather" in path else 64
        self.height = 944 if "weather" in path else 32


class MockTileGrid:
    def __init__(self, bitmap, pixel_shader, tile_width=None, tile_height=None):
        self.bitmap = bitmap
        self.pixel_shader = pixel_shader
        self.hidden = False
        self.tiles = {0: 0}

    def __setitem__(self, index, value):
        self.tiles[index] = value

    def __getitem__(self, index):
        return self.tiles[index]


class MockGroup(list):
    def __init__(self):
        super().__init__()
        self.hidden = False


class MockDisplayIO:
    def __init__(self):
        self.last_bitmap = None

    def OnDiskBitmap(self, path):
        self.last_bitmap = MockBitmap(path)
        return self.last_bitmap

    def TileGrid(self, bitmap, pixel_shader, tile_width=None, tile_height=None):
        return MockTileGrid(bitmap, pixel_shader, tile_width, tile_height)

    def Group(self):
        return MockGroup()


class MockLabel:
    def __init__(self):
        self.hidden = False
        self.x = 0
        self.text = ""


class MockMatrixPortal:
    def __init__(self):
        self.text_calls = []
        self.text_fields = []
        self.set_text_calls = {}
        self.display = type("MockDisplay", (), {"root_group": []})()

    def add_text(self, **kwargs):
        self.text_calls.append(kwargs)
        self.text_fields.append({"label": MockLabel()})
        return len(self.text_calls) - 1

    def set_text(self, val, index):
        self.set_text_calls[index] = val
        self.text_fields[index]["label"].text = val


class Test_get_line_color(unittest.TestCase):
    def test_official_mbta_colors(self):
        self.assertEqual(get_line_color("green"), 0x00843D)
        self.assertEqual(get_line_color("red"), 0xDA291C)
        self.assertEqual(get_line_color("orange"), 0xED8B00)
        self.assertEqual(get_line_color("blue"), 0x003DA5)
        self.assertEqual(get_line_color("purple"), 0x80276C)
        self.assertEqual(get_line_color("silver"), 0x7C878E)

    def test_case_insensitive_and_whitespace(self):
        self.assertEqual(get_line_color("Green"), MBTA_LINE_COLORS["green"])
        self.assertEqual(get_line_color("  GREEN  "), MBTA_LINE_COLORS["green"])
        self.assertEqual(get_line_color("Orange"), MBTA_LINE_COLORS["orange"])

    def test_default_fallback_to_purple(self):
        self.assertEqual(get_line_color(None), DEFAULT_LINE_COLOR)
        self.assertEqual(get_line_color(""), DEFAULT_LINE_COLOR)
        self.assertEqual(get_line_color("unknown", logger=mock_logger), DEFAULT_LINE_COLOR)


class Test_Display_initialize_arrival_times(unittest.TestCase):
    def test_sets_logo_palette_color_and_title(self):
        mock_portal = MockMatrixPortal()
        mock_displayio = MockDisplayIO()
        deps = DisplayDependencies(mock_portal, time_conversion=None, logger=mock_logger, displayio=mock_displayio)
        display = Display(deps, text_scroll_delay=0.1, train_frame_duration=0.08, title="Green Line", line_color=MBTA_LINE_COLORS["green"])

        display._initialize_arrival_times()

        self.assertEqual(mock_portal.text_calls[0]["text"], "Green Line")
        self.assertEqual(mock_displayio.last_bitmap.pixel_shader[1], 0x00843D)
        self.assertEqual(mock_displayio.last_bitmap.pixel_shader.transparent_indices, [3])


class Test_Display_weather(unittest.TestCase):
    def test_render_weather_lines_and_icon(self):
        mock_portal = MockMatrixPortal()
        mock_displayio = MockDisplayIO()
        deps = DisplayDependencies(mock_portal, time_conversion=None, logger=mock_logger, displayio=mock_displayio)
        display = Display(deps, text_scroll_delay=0.1, train_frame_duration=0.08, title="Green Line")
        display.initialize()

        weather = WeatherData(
            current_temp_f=42,
            high_temp_f=48,
            low_temp_f=31,
            precip_probability=40,
            condition=WeatherCondition.RAIN,
            short_forecast="Chance Rain Showers",
        )
        now = datetime(2026, 12, 11, 13, 5)
        display.render_weather(weather, now)

        lines = [mock_portal.set_text_calls[idx] for idx in display._weather_text_indices]
        self.assertEqual(lines, ["1:05PM", "42\u00b0F", "L31", "H48", "Chance Rain Showers"])
        low_field = mock_portal.text_calls[display._weather_text_indices[2]]
        high_field = mock_portal.text_calls[display._weather_text_indices[3]]
        self.assertEqual(low_field["text_color"], WEATHER_LOW_COLOR)
        self.assertEqual(high_field["text_color"], WEATHER_HIGH_COLOR)
        self.assertLess(low_field["text_position"][0], high_field["text_position"][0])
        # RAIN starts at tile 27 (6 frames: 27..32)
        self.assertEqual(display._weather_sprite[0], 27)
        self.assertFalse(display._weather_sprite_group.hidden)
        self.assertTrue(display._tLogo.hidden)

        # SNOW starts at tile 45 (7 frames: 45..51) at normal speed
        snow = WeatherData(28, 32, 20, 80, WeatherCondition.SNOW, short_forecast="Snow Likely")
        display.render_weather(snow, datetime(2026, 12, 11, 22, 0))
        self.assertEqual(display._weather_sprite[0], 45)
        self.assertEqual(display._weather_anim_ticks_per_frame, 2)

    def test_format_forecast_text_and_time(self):
        sunny = WeatherData(70, 75, 55, 0, WeatherCondition.SUNNY, short_forecast="Mostly Sunny")
        self.assertEqual(Display._format_forecast_text(sunny), "Mostly Sunny")

        snow = WeatherData(30, 32, 20, 80, WeatherCondition.SNOW, short_forecast="Snow Likely")
        self.assertEqual(Display._format_forecast_text(snow), "Snow Likely")

        empty = WeatherData(70, 75, 55, 0, WeatherCondition.SUNNY)
        self.assertEqual(Display._format_forecast_text(empty), " ")

        self.assertEqual(Display._format_current_time(datetime(2026, 12, 11, 0, 9)), "12:09AM")
        self.assertEqual(Display._format_current_time(datetime(2026, 12, 11, 12, 0)), "12:00PM")

    def test_scroll_weather_text(self):
        mock_portal = MockMatrixPortal()
        mock_displayio = MockDisplayIO()
        deps = DisplayDependencies(mock_portal, time_conversion=None, logger=mock_logger, displayio=mock_displayio)
        display = Display(deps, text_scroll_delay=0, train_frame_duration=0.08, title="Green Line")
        display.initialize()

        # Test SUNNY (start_tile == 0) as the very first condition rendered
        sunny = WeatherData(70, 75, 55, 0, WeatherCondition.SUNNY, short_forecast="Sunny")
        display.render_weather(sunny, datetime(2026, 12, 11, 13, 5))
        self.assertEqual(display._weather_anim_frames, 6)
        display.scroll_weather_text()
        self.assertGreater(display._weather_anim_step, 0)

        weather = WeatherData(42, 48, 31, 0, WeatherCondition.RAIN, short_forecast="Rain")
        display.render_weather(weather, datetime(2026, 12, 11, 13, 5))
        display.scroll_weather_text()

        forecast_label = mock_portal.text_fields[display._weather_text_indices[4]]["label"]
        self.assertEqual(forecast_label.x, 64)
        # Verify animation frames stay within RAIN's tile range (27..32)
        self.assertGreaterEqual(display._weather_sprite[0], 27)
        self.assertLess(display._weather_sprite[0], 33)

    def test_render_sleep_hides_all_layers(self):
        mock_portal = MockMatrixPortal()
        mock_displayio = MockDisplayIO()
        deps = DisplayDependencies(mock_portal, time_conversion=None, logger=mock_logger, displayio=mock_displayio)
        display = Display(deps, text_scroll_delay=0, train_frame_duration=0.08, title="Green Line")
        display.initialize()

        display.render_sleep()

        self.assertTrue(display._tLogo.hidden)
        self.assertTrue(display._weather_sprite_group.hidden)
        self.assertTrue(display._train_sprite_group.hidden)
        for field in mock_portal.text_fields:
            self.assertTrue(field["label"].hidden)

    def test_render_alert_and_scroll(self):
        mock_portal = MockMatrixPortal()
        mock_displayio = MockDisplayIO()
        deps = DisplayDependencies(mock_portal, time_conversion=None, logger=mock_logger, displayio=mock_displayio)
        display = Display(deps, text_scroll_delay=0, train_frame_duration=0.08, title="Green Line")
        display.initialize()

        alert = ServiceAlert(
            "SUSPENSION",
            "Service suspended between Copley and Heath St",
            end_time=datetime(2026, 12, 14, 15, 0),
            timeframe="later today",
        )
        display.render_alert(alert)

        self.assertFalse(display._tLogo.hidden)
        self.assertFalse(mock_portal.text_fields[display._title_text_index]["label"].hidden)
        self.assertFalse(mock_portal.text_fields[display._alert_status_text_index]["label"].hidden)
        self.assertFalse(mock_portal.text_fields[display._alert_header_text_index]["label"].hidden)
        self.assertFalse(mock_portal.text_fields[display._alert_end_text_index]["label"].hidden)
        for idx in display._arrival_time_indices:
            self.assertTrue(mock_portal.text_fields[idx]["label"].hidden)

        status_label = mock_portal.text_fields[display._alert_status_text_index]["label"]
        self.assertEqual(mock_portal.set_text_calls[display._alert_status_text_index], "No Service")
        # 10 chars * 4px = 40px centered in 48px (x=16..63) -> x = 20
        self.assertEqual(status_label.x, 20)
        self.assertEqual(
            mock_portal.set_text_calls[display._alert_header_text_index],
            "Service suspended between Copley and Heath St",
        )
        self.assertEqual(
            mock_portal.set_text_calls[display._alert_end_text_index],
            "Service Resumes: 12/14 3:00PM",
        )

        # Fallback to timeframe when end_time is None
        timeframe_only = ServiceAlert("SUSPENSION", "Suspended", end_time=None, timeframe="later today")
        self.assertEqual(Display._format_alert_end_time(timeframe_only), "Service Resumes: later today")
        self.assertEqual(Display._format_alert_end_time(ServiceAlert("SUSPENSION", "Suspended")), " ")

        display.scroll_alert_text()
        header_label = mock_portal.text_fields[display._alert_header_text_index]["label"]
        end_label = mock_portal.text_fields[display._alert_end_text_index]["label"]
        self.assertEqual(header_label.x, 64)
        self.assertEqual(end_label.x, 64)


if __name__ == '__main__':
    unittest.main()
