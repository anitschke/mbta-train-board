from datetime import datetime
import logging
import unittest
from display import Display, DisplayDependencies, MBTA_LINE_COLORS, DEFAULT_LINE_COLOR, get_line_color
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
        self.height = 256 if "weather" in path else 32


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
        )
        now = datetime(2026, 12, 11, 13, 5)
        display.render_weather(weather, now)

        lines = [mock_portal.set_text_calls[idx] for idx in display._weather_text_indices]
        self.assertEqual(lines, ["1:05PM", "42\u00b0F", "H48 L31", "Rain 40%"])
        self.assertTrue(all(len(line) <= 8 for line in lines))
        self.assertEqual(display._weather_sprite[0], WeatherCondition.RAIN)
        self.assertFalse(display._weather_sprite_group.hidden)
        self.assertTrue(display._tLogo.hidden)

    def test_render_weather_snow_100_percent_fits_8_chars(self):
        self.assertEqual(Display._format_precip(100, WeatherCondition.SNOW), "Snow100%")
        self.assertEqual(Display._format_current_time(datetime(2026, 12, 11, 0, 9)), "12:09AM")
        self.assertEqual(Display._format_current_time(datetime(2026, 12, 11, 12, 0)), "12:00PM")


if __name__ == '__main__':
    unittest.main()
