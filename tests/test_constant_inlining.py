import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from hcjm import HTMLTag, _render_tag, build_bundle, main
from src.lexers.css_lexer import CssLexer
from src.lexers.identifier_mangler import IdentifierShortener
from src.lexers.js_lexer import JsLexer


class ConstantInliningTests(unittest.TestCase):
    def shorten(self, source, other_sources=()):
        shortener = IdentifierShortener(JsLexer(), CssLexer())
        shortener.collect_js(source)
        for other_source in other_sources:
            shortener.collect_js(other_source)
        shortener.build()
        return shortener.mangle_js(source)

    def test_inlines_when_replacements_save_bytes(self):
        source = "const longName=12345678901234567890;console.log(longName);"
        result = self.shorten(source)
        self.assertNotIn("const ", result)
        self.assertIn("console.log(12345678901234567890)", result)

        repeated = (
            "const longName=12345678901234567890;"
            "console.log(longName,longName,longName);"
        )
        self.assertIn("const ", self.shorten(repeated))

    def test_respects_size_threshold_after_name_shortening(self):
        ten_uses = "const g=20;" + "console.log(g);" * 10
        eleven_uses = "const g=20;" + "console.log(g);" * 11
        self.assertNotIn("const ", self.shorten(ten_uses))
        self.assertIn("const ", self.shorten(eleven_uses))

    def test_inlines_literals_without_duplicating_expressions(self):
        string_result = self.shorten('const text="hello";console.log(text);')
        self.assertNotIn("const ", string_result)
        self.assertIn('console.log("hello")', string_result)

        property_result = self.shorten("const number=20;console.log(number.toString());")
        self.assertIn("(20).toString()", property_result)

        expression = "const value=makeValue();console.log(value);"
        self.assertIn("const ", self.shorten(expression))

    def test_preserves_shadowed_early_and_shorthand_references(self):
        cases = (
            "const g=20;function f(g){return g;}",
            "console.log(g);const g=20;",
            "const g=20;const obj={g};",
            "for(const g=20;g<21;g++){console.log(g);}",
        )
        for source in cases:
            with self.subTest(source=source):
                self.assertIn("const ", self.shorten(source))

    def test_keeps_free_reference_outside_local_binding(self):
        source = "function f(){const g=20;return g;}function h(){return g;}"
        result = self.shorten(source)
        self.assertIn("return 20", result)
        self.assertIn("return g", result)

    def test_keeps_constants_referenced_by_another_script(self):
        result = self.shorten("const shared=20;", ("console.log(shared);",))
        self.assertIn("const ", result)

    def test_preserves_dom_ids_used_as_javascript_named_globals(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            html = root / "index.html"
            html.write_text(
                '<canvas id="c"></canvas><script src="main.js"></script>',
                encoding="utf-8",
            )
            (root / "main.js").write_text(
                "const ctx=c.getContext('2d');",
                encoding="utf-8",
            )

            bundled, _ = build_bundle(html, root / "out.html")

        self.assertIn("<canvas id=c>", bundled)
        self.assertIn("c.getContext(", bundled)

    def test_preserves_ids_referenced_on_global_objects(self):
        for reference in ("window.c", "window['c']", "self.c", "globalThis.c"):
            with self.subTest(reference=reference):
                shortener = IdentifierShortener(JsLexer(), CssLexer())
                shortener.add_html_id("c")
                shortener.collect_js(f"const ctx={reference};")

                dom_map, _ = shortener.build()

                self.assertNotIn("c", dom_map)

    def test_does_not_block_bindings_mentioned_only_in_template_text(self):
        source = "let tasks=[];const size=tasks.length;console.log(`${size} tasks`);"
        shortener = IdentifierShortener(JsLexer(), CssLexer())
        shortener.collect_js(source)
        shortener.build()

        self.assertIn("tasks", shortener.js_map)
        result = shortener.mangle_js(source)
        self.assertNotIn("tasks.length", result)
        self.assertIn(" tasks`", result)

    def test_mangles_properties_of_closed_object_literals(self):
        properties = (
            "input", "priority", "add", "list",
            "count", "progress", "clear", "filters",
        )
        literal = ",".join(f"{name}:1" for name in properties)
        accesses = ",".join(f"elements.{name}" for name in properties)
        source = f"const elements={{{literal}}};console.log({accesses});"
        result = self.shorten(source)

        for name in properties:
            with self.subTest(property=name):
                self.assertNotIn(f"{name}:", result)
                self.assertNotIn(f".{name}", result)

    def test_keeps_object_properties_when_access_is_computed(self):
        source = "const elements={input:1};console.log(elements[key]);"
        result = self.shorten(source)

        self.assertIn("input:", result)
        self.assertIn("[key]", result)

    def test_mangles_identifiers_in_ternary_consequent(self):
        source = "const longName=makeValue();const result=flag?longName:0;"
        result = self.shorten(source)

        self.assertNotIn("longName", result)

    def test_minifies_javascript_url_references_consistently(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            html = root / "index.html"
            html.write_text(
                '<script src="main.js"></script>'
                '<a href="javascript:alert(shared)">run</a>',
                encoding="utf-8",
            )
            (root / "main.js").write_text(
                "const shared=20;console.log(shared);",
                encoding="utf-8",
            )

            bundled, _ = build_bundle(html, root / "out.html")

        self.assertIn("const ", bundled)
        self.assertNotIn("shared", bundled)
        self.assertIn("href=javascript:alert(", bundled)

    def test_dynamic_dom_selectors_report_how_to_fix_them(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            html = root / "index.html"
            html.write_text(
                '<div id="app"></div><script src="main.js"></script>',
                encoding="utf-8",
            )
            (root / "main.js").write_text(
                "const unused=1;\nconst element=document.getElementById(id);",
                encoding="utf-8",
            )

            error_output = StringIO()
            with redirect_stderr(error_output):
                result = main([str(html), str(root / "out.html")])

        self.assertEqual(result, 1)
        self.assertIn("computes a selector or class name dynamically", error_output.getvalue())
        self.assertIn(f"{root / 'main.js'}:2 (token 'id')", error_output.getvalue())
        self.assertIn("Fix: use literal strings for DOM IDs and classes", error_output.getvalue())
        self.assertIn('document.getElementById("app")', error_output.getvalue())

    def test_class_list_toggle_force_is_not_a_dynamic_class(self):
        shortener = IdentifierShortener(JsLexer(), CssLexer())
        shortener.add_html_classes("active")
        shortener.collect_js('button.classList.toggle("active", isActive);')

        shortener.build()

    def test_dynamic_inline_script_reports_html_location(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            html = root / "index.html"
            html.write_text(
                "<html>\n<body>\n<div id=\"app\"></div>\n<script>\n"
                "document.getElementById(id);\n</script>\n</body>\n</html>",
                encoding="utf-8",
            )

            error_output = StringIO()
            with redirect_stderr(error_output):
                result = main([str(html), str(root / "out.html")])

        self.assertEqual(result, 1)
        self.assertIn(f"{html}:5 (token 'id')", error_output.getvalue())


class HtmlMinificationTests(unittest.TestCase):
    def test_unquotes_only_valid_unquoted_attribute_values(self):
        tag = HTMLTag(
            "section",
            "<",
            ">",
            False,
            False,
            [
                ("class", True, '"v"'),
                ("title", True, '"two words"'),
                ("data-code", True, '"a=b"'),
            ],
            0,
        )

        self.assertEqual(
            _render_tag(tag),
            '<section class=v title="two words" data-code="a=b">',
        )

    def test_removes_default_input_type_and_minifies_boolean_attributes(self):
        tag = HTMLTag(
            "input",
            "<",
            ">",
            False,
            False,
            [
                ("id", True, '"w"'),
                ("type", True, '"text"'),
                ("disabled", True, '"disabled"'),
            ],
            0,
        )

        self.assertEqual(_render_tag(tag), "<input id=w disabled>")

    def test_keeps_quoted_values_on_self_closing_tags(self):
        tag = HTMLTag(
            "svg",
            "<",
            "/>",
            False,
            True,
            [("viewBox", True, '"0 0 10 10"')],
            0,
        )

        self.assertEqual(_render_tag(tag), '<svg viewBox="0 0 10 10"/>')


if __name__ == "__main__":
    unittest.main()
