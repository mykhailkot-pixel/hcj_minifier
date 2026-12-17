import unittest

from src.io.console_out import _progress_bar


class ConsoleOutputTests(unittest.TestCase):
    def test_light_segments_represent_saved_space(self):
        self.assertEqual(
            _progress_bar(0.36, color_enabled=False),
            "█" * 13 + "░" * 7,
        )

    def test_growth_does_not_show_saved_space(self):
        self.assertEqual(
            _progress_bar(-0.2, color_enabled=False),
            "█" * 20,
        )

    def test_fully_saved_output_has_no_retained_segments(self):
        self.assertEqual(
            _progress_bar(1, color_enabled=False),
            "░" * 20,
        )


if __name__ == "__main__":
    unittest.main()
