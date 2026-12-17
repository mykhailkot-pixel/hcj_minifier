import unittest

from src.lexers.css_lexer import CssLexer
from src.minifiers.css_minifier import minify_css


class CssMinificationTests(unittest.TestCase):
    def minify(self, source):
        return minify_css(source, CssLexer())

    def test_removes_whitespace_and_non_license_comments(self):
        self.assertEqual(
            self.minify("a { color: red; /* note */ margin: 0; }"),
            "a{color:red;margin:0}",
        )
        self.assertEqual(self.minify("/*! license */ a { color: red; }"), "/*! license */a{color:red}")

    def test_minifies_numeric_values_and_hex_colors(self):
        self.assertEqual(
            self.minify("a{width:0px;opacity:0.50;line-height:1.0;color:#ffffff}"),
            "a{width:0;opacity:.5;line-height:1;color:#fff}",
        )

    def test_minifies_exact_rgb_hsl_and_named_colors(self):
        self.assertEqual(
            self.minify(
                "a{color:rgb(255, 0, 0);background-color:hsl(0,100%,50%);"
                "border-color:white}"
            ),
            "a{color:red;background-color:red;border-color:#fff}",
        )

    def test_converts_alpha_color_only_when_exactly_representable(self):
        self.assertEqual(
            self.minify("a{color:rgba(0,0,0,0.4);background:rgba(0,0,0,0.5)}"),
            "a{color:#0006;background:rgba(0,0,0,.5)}",
        )

    def test_removes_default_animation_and_transition_timing_functions(self):
        self.assertEqual(
            self.minify(
                "a{animation:appear .2s ease;transition:opacity .2s ease,"
                "transform .2s ease}"
            ),
            "a{animation:appear .2s;transition:opacity .2s,transform .2s}",
        )

    def test_collapses_safe_quad_shorthands(self):
        self.assertEqual(
            self.minify(
                "a{margin:0 0 0 0;padding:1px 2px 1px 2px;"
                "border-width:1px 2px 3px 2px}"
            ),
            "a{margin:0;padding:1px 2px;border-width:1px 2px 3px}",
        )

    def test_removes_overridden_declarations_without_breaking_important(self):
        self.assertEqual(
            self.minify(
                "a{color:red;color:blue;margin:0!important;margin:1px}"
            ),
            "a{color:blue;margin:0!important;margin:1px}",
        )
        self.assertEqual(
            self.minify("a{color:red;color:blue!important}"),
            "a{color:blue!important}",
        )

    def test_preserves_custom_properties_math_units_and_vendor_fallbacks(self):
        self.assertEqual(
            self.minify(
                "a{--space:0px;width:calc(0px + 1.0px);"
                "display:-webkit-box;display:flex}"
            ),
            "a{--space:0px;width:calc(0px + 1px);"
            "display:-webkit-box;display:flex}",
        )
        self.assertEqual(
            self.minify("a{display:flex;display:-webkit-box}"),
            "a{display:flex;display:-webkit-box}",
        )

    def test_removes_empty_style_rules_and_safe_empty_group_rules(self):
        self.assertEqual(
            self.minify(".empty{}@media screen{}@layer base{}"),
            "@layer base{}",
        )
        self.assertEqual(self.minify(".empty{/*! license */}"), ".empty{/*! license */}")


if __name__ == "__main__":
    unittest.main()
