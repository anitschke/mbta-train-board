import logging
import unittest
from display import Display, DisplayDependencies, MBTA_LINE_COLORS, DEFAULT_LINE_COLOR, get_line_color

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
        self.height = 32


class MockTileGrid:
    def __init__(self, bitmap, pixel_shader, tile_width=None, tile_height=None):
        self.bitmap = bitmap
        self.pixel_shader = pixel_shader


class MockGroup(list):
    pass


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


class MockMatrixPortal:
    def __init__(self):
        self.text_calls = []
        self.display = type("MockDisplay", (), {"root_group": []})()

    def add_text(self, **kwargs):
        self.text_calls.append(kwargs)
        return len(self.text_calls) - 1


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


if __name__ == '__main__':
    unittest.main()
