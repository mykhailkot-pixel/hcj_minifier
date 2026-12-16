import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from hcjm import HTMLTag, _format_percent, build_bundle, main
from src.html_minifier import (
    decode_attribute_value,
    minify_doctype,
    render_tag,
    remove_space_before_doctype,
    should_preserve_comment,
)


class HtmlMinificationTests(unittest.TestCase):
    def test_cli_reports_source_sizes_and_bundle_shares(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            stylesheet = root / "style.css"
            script = root / "main.js"
            output_path = root / "out.html"
            source.write_text(
                '<link rel="stylesheet" href="style.css">'
                '<script src="main.js"></script>',
                encoding="utf-8",
            )
            stylesheet.write_text("a { color: red; }", encoding="utf-8")
            script.write_text("console.log(1);", encoding="utf-8")

            report = StringIO()
            with redirect_stdout(report):
                result = main([str(source), str(output_path)])

            source_total = sum(
                path.stat().st_size for path in (source, stylesheet, script)
            )
            bundle_size = output_path.stat().st_size
            stylesheet_output_size = len("a{color:red}".encode("utf-8"))
            script_output_size = len("console.log(1);".encode("utf-8"))
            html_output_size = (
                bundle_size - stylesheet_output_size - script_output_size
            )
            output = report.getvalue()

            self.assertEqual(result, 0)
            self.assertIn(
                f"style.css | {stylesheet.stat().st_size} B - "
                f"{stylesheet_output_size} B | 100% - "
                f"{_format_percent(stylesheet_output_size / stylesheet.stat().st_size * 100)}%",
                output,
            )
            self.assertIn(
                f"main.js | {script.stat().st_size} B - "
                f"{script_output_size} B | 100% - "
                f"{_format_percent(script_output_size / script.stat().st_size * 100)}%",
                output,
            )
            self.assertIn(
                f"index.html | {source.stat().st_size} B - "
                f"{html_output_size} B | 100% - "
                f"{_format_percent(html_output_size / source.stat().st_size * 100)}%",
                output,
            )
            self.assertIn(f"full size | {source_total} B - {bundle_size} B", output)
            self.assertIn("SUMMARY:\n", output)
            self.assertIn(
                f"style.css | {_format_percent(stylesheet.stat().st_size / source_total * 100)}% - "
                f"{_format_percent(stylesheet_output_size / bundle_size * 100)}%",
                output,
            )
            self.assertIn(
                f"main.js | {_format_percent(script.stat().st_size / source_total * 100)}% - "
                f"{_format_percent(script_output_size / bundle_size * 100)}%",
                output,
            )
            self.assertIn(
                f"index.html | {_format_percent(source.stat().st_size / source_total * 100)}% - "
                f"{_format_percent(html_output_size / bundle_size * 100)}%",
                output,
            )

    def test_removes_quotes_only_when_unquoted_values_are_valid(self):
        tag = HTMLTag(
            "div",
            "<",
            ">",
            False,
            False,
            [
                ("id", True, '"app"'),
                ("title", True, '"two words"'),
                ("data-code", True, '"a=b"'),
            ],
            0,
        )

        self.assertEqual(
            render_tag(tag),
            '<div id=app title="two words" data-code="a=b">',
        )

    def test_minifies_boolean_and_default_attributes(self):
        cases = (
            ("input", [("type", True, '"text"'), ("disabled", True, '"disabled"')], "<input disabled>"),
            ("script", [("type", True, '"text/javascript"')], "<script>"),
            ("style", [("type", True, '"text/css"')], "<style>"),
            ("button", [("type", True, '"submit"')], "<button>"),
        )
        for name, attributes, expected in cases:
            with self.subTest(name=name):
                tag = HTMLTag(name, "<", ">", False, False, attributes, 0)
                self.assertEqual(render_tag(tag), expected)

    def test_keeps_first_duplicate_attribute(self):
        tag = HTMLTag(
            "div",
            "<",
            ">",
            False,
            False,
            [("id", True, '"first"'), ("ID", True, '"second"')],
            0,
        )

        self.assertEqual(render_tag(tag), "<div id=first>")

    def test_preserves_self_closing_attribute_values_and_special_comments(self):
        tag = HTMLTag(
            "svg",
            "<",
            "/>",
            False,
            True,
            [("viewBox", True, '"0 0 10 10"')],
            0,
        )
        self.assertEqual(render_tag(tag), '<svg viewBox="0 0 10 10"/>')
        self.assertTrue(should_preserve_comment("<!--[if IE]>x<![endif]-->"))
        self.assertTrue(should_preserve_comment("<!--! license -->"))
        self.assertFalse(should_preserve_comment("<!-- remove me -->"))

    def test_minifies_only_plain_html5_doctype(self):
        self.assertEqual(minify_doctype("<!DOCTYPE HTML>"), "<!doctype html>")
        legacy = '<!DOCTYPE html PUBLIC "legacy">'
        self.assertEqual(minify_doctype(legacy), legacy)
        self.assertEqual(decode_attribute_value('"a&amp;b"'), "a&b")
        self.assertEqual(
            remove_space_before_doctype(" \n<!doctype html><p>x</p>"),
            "<!doctype html><p>x</p>",
        )

    def test_applies_minification_to_bundled_html(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                '<!DOCTYPE HTML><div id="app" disabled="disabled">'
                "<!-- remove me --></div>",
                encoding="utf-8",
            )
            result, _ = build_bundle(source, root / "out.html")

        self.assertIn("<!doctype html>", result)
        self.assertIn("disabled", result)
        self.assertNotIn('disabled="disabled"', result)
        self.assertNotIn("remove me", result)

    def test_omits_optional_document_end_tags(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            fragment = root / "fragment.html"
            source.write_text(
                "<!doctype html><html><head><title>App</title></head>"
                "<body><main>Content</main></body></html>",
                encoding="utf-8",
            )
            fragment.write_text(
                "<body><main>Fragment</main></body>",
                encoding="utf-8",
            )
            result, _ = build_bundle(source, root / "out.html")
            fragment_result, _ = build_bundle(fragment, root / "fragment-out.html")

        self.assertNotIn("</body>", result)
        self.assertNotIn("</html>", result)
        self.assertIn("<title>App</title>", result)
        self.assertIn("</body>", fragment_result)

    def test_collapses_normal_text_but_preserves_preformatted_text(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                "<p>one   two\n three</p><pre>one   two\n three</pre>",
                encoding="utf-8",
            )
            result, _ = build_bundle(source, root / "out.html")

        self.assertIn("<p>one two three</p>", result)
        self.assertIn("<pre>one   two\n three</pre>", result)

    def test_preserves_text_whitespace_when_css_may_make_it_significant(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                "<style>p{white-space:pre}</style><p>one   two\n three</p>",
                encoding="utf-8",
            )
            result, _ = build_bundle(source, root / "out.html")

        self.assertIn("one   two\n three", result)


if __name__ == "__main__":
    unittest.main()
