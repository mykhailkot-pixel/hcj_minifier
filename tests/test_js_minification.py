import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.core.bundler import build_bundle
from src.lexers.js_lexer import JsLexer
from src.minifiers.js_minifier import minify_js


class JavaScriptMinificationTests(unittest.TestCase):
    def minify(self, source):
        return minify_js(source, JsLexer())

    def test_removes_line_breaks_and_separates_asi_statements(self):
        result = self.minify("const first=1\nconst second=2;")

        self.assertEqual(result, "const first=1;const second=2;")
        self.assertNotIn("\n", result)

    def test_preserves_return_line_break_semantics_with_a_semicolon(self):
        self.assertEqual(
            self.minify("function get(){return\nvalue}"),
            "function get(){return;value}",
        )

    def test_does_not_insert_semicolon_before_control_statement_body(self):
        self.assertEqual(
            self.minify("if (ready)\nrun();"),
            "if(ready)run();",
        )

    def test_separates_adjacent_expression_statements(self):
        self.assertEqual(
            self.minify("first()\nsecond()"),
            "first();second()",
        )

    def test_preserves_member_access_across_a_line_break(self):
        self.assertEqual(
            self.minify("object\n.property"),
            "object.property",
        )

    def test_line_break_before_prefix_increment_ends_statement(self):
        self.assertEqual(
            self.minify("count\n++step"),
            "count;++step",
        )

    def test_line_break_before_unary_operator_ends_statement(self):
        self.assertEqual(self.minify("value\n!ready"), "value;!ready")
        self.assertEqual(self.minify("value\ndelete target"), "value;delete target")

    def test_preserves_restricted_keyword_line_breaks(self):
        self.assertEqual(
            self.minify("async\nfunction run(){}"),
            "async;function run(){}",
        )
        self.assertEqual(self.minify("throw\nerror"), "throw;error")

    def test_bundled_document_is_one_line(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                "<!doctype html><html><body><script>"
                "const first=1\nconst second=2;"
                "document.body.dataset.sum=first+second;"
                "</script></body></html>",
                encoding="utf-8",
            )
            result, _ = build_bundle(source, root / "out.html")

        self.assertNotIn("\n", result)
        self.assertNotIn("\r", result)


if __name__ == "__main__":
    unittest.main()
