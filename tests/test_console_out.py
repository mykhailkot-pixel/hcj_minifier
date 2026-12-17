from contextlib import redirect_stdout
from base64 import b64decode
import gzip
from io import StringIO
from pathlib import Path
import re
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest

from src.io.console_out import _progress_bar, main, print_size_report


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

    def test_multiline_flag_formats_html_and_default_stays_minified(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                "<!doctype html>\n<html>\n<body>\n<p>Hello</p>\n"
                "</body>\n</html>",
                encoding="utf-8",
            )
            compact = root / "compact.html"
            formatted = root / "formatted.html"
            with redirect_stdout(StringIO()):
                self.assertEqual(main([str(source), str(compact)]), 0)
                self.assertEqual(
                    main([str(source), str(formatted), "--multiline"]),
                    0,
                )

            self.assertNotIn("\n", compact.read_text(encoding="utf-8"))
            self.assertIn("\n", formatted.read_text(encoding="utf-8"))

    def test_multiline_mode_preserves_preformatted_and_script_text(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                "<!doctype html>\n<html>\n<body>\n"
                "<pre>first\nsecond</pre>\n"
                "<script>document.title=1\n+2;</script>\n"
                "</body>\n</html>",
                encoding="utf-8",
            )
            output = root / "formatted.html"
            with redirect_stdout(StringIO()):
                self.assertEqual(
                    main([str(source), str(output), "--multiline"]),
                    0,
                )
            value = output.read_text(encoding="utf-8")

        self.assertIn("<pre>first\nsecond</pre>", value)
        self.assertIn("<script>document.title=1+2;</script>", value)

    def test_dataurl_flag_writes_encoded_data_url(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text("<!doctype html><p>h\u00e9llo & goodbye</p>", encoding="utf-8")
            output = root / "result.txt"
            report = StringIO()
            with redirect_stdout(report):
                result = main([str(source), str(output), "--dataurl"])

            self.assertEqual(result, 0)
            value = output.read_text(encoding="utf-8")
            self.assertTrue(value.startswith("data:text/html;base64,"))
            loader = b64decode(
                value.removeprefix("data:text/html;base64,")
            ).decode("utf-8")
            self.assertIn("new DecompressionStream('gzip')", loader)
            self.assertIn("document.open()", loader)
            compressed_payload = re.search(
                r"atob\('([A-Za-z0-9+/=]+)'\)", loader
            )
            self.assertIsNotNone(compressed_payload)
            bundled_html = gzip.decompress(
                b64decode(compressed_payload.group(1))
            ).decode("utf-8")
            self.assertEqual(
                bundled_html,
                "<!doctype html><p>h\u00e9llo & goodbye</p>",
            )
            html_details = report.getvalue().split("HTML        index.html\n", 1)[1]
            html_size_line = html_details.splitlines()[0]
            overall_size_line = report.getvalue().split("  OVERALL\n", 1)[1].splitlines()[0]
            self.assertIn("saved", html_size_line)
            self.assertIn(
                f"{source.stat().st_size:,} B \u2192 "
                f"{len(bundled_html.encode('utf-8')):,} B",
                overall_size_line,
            )
            self.assertIn("DATA URL ENCODING", report.getvalue())
            self.assertIn("gzip \u2192", report.getvalue())
            self.assertIn(
                "minified HTML \u2192 gzip loader + Base64 URL",
                report.getvalue(),
            )

    def test_dataurl_overhead_is_only_counted_in_overall_report(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            html = root / "index.html"
            css = root / "style.css"
            output = root / "result.txt"
            html.write_bytes(b"h" * 10)
            css.write_bytes(b"c" * 5)
            output.write_bytes(b"d" * 40)
            graph = SimpleNamespace(
                edges=[SimpleNamespace(source=html, target=css)],
                nodes={css: SimpleNamespace(kind="css")},
                bundled_sizes={css: 4},
            )
            report = StringIO()
            with redirect_stdout(report):
                print_size_report(
                    html,
                    output,
                    graph,
                    1,
                    html_bundle_size=20,
                    dataurl=True,
                )

        text = report.getvalue()
        self.assertIn("10 B → 16 B", text)
        self.assertIn("5 B → 4 B", text)
        self.assertIn("15 B → 20 B", text)
        self.assertNotIn("15 B → 40 B", text)
        self.assertIn("20 B → 40 B · added 20 B", text)
        self.assertIn("Base64 overhead", text)


if __name__ == "__main__":
    unittest.main()
