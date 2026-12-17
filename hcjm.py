from src.core.bundler import HTMLTag, build_bundle, _render_tag
from src.io.console_out import main
from src.minifiers.css_minifier import minify_css as _minify_css
from src.minifiers.js_minifier import minify_js as _minify_js


if __name__ == "__main__":
    raise SystemExit(main())
