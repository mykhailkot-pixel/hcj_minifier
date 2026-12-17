from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.core.bundler import build_bundle
from src.io.console_out import main


class DependencyDiscoveryTests(unittest.TestCase):
    def test_missing_html_assets_are_kept_and_recorded(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                '<link rel="stylesheet" href="missing.css">'
                '<script src="missing.js"></script><p>Content</p>',
                encoding="utf-8",
            )

            bundled, graph = build_bundle(source, root / "out.html")

        self.assertIn("href=missing.css", bundled)
        self.assertIn("src=missing.js", bundled)
        self.assertEqual(graph.edges, [])
        self.assertEqual(
            {(dependency.kind, dependency.reference)
             for dependency in graph.missing_dependencies},
            {("css", "missing.css"), ("js", "missing.js")},
        )

    def test_missing_css_import_is_left_in_the_stylesheet(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text(
                '<style>@import "missing.css";body{color:red}</style>',
                encoding="utf-8",
            )
            bundled, graph = build_bundle(source, root / "out.html")

        self.assertIn('@import "missing.css"', bundled)
        self.assertEqual(len(graph.missing_dependencies), 1)
        self.assertEqual(graph.missing_dependencies[0].kind, "css")

    def test_cli_warns_about_missing_assets_without_aborting(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "index.html"
            source.write_text('<script src="missing.js"></script>', encoding="utf-8")
            output = root / "out.html"
            warnings = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(warnings):
                result = main([str(source), str(output)])

            self.assertEqual(result, 0)
            self.assertTrue(output.exists())
            self.assertIn("missing.js", warnings.getvalue())
            self.assertIn("original reference kept", warnings.getvalue())


if __name__ == "__main__":
    unittest.main()
