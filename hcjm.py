import argparse
from dataclasses import dataclass
from html import escape, unescape
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from src.css_lexer import CssLexer, CssToken, CssTokenType
from src.html_lexer import HTMLLexer, HTMLToken, HTMLTokenType
from src.js_lexer import JsLexer, JsToken, JsTokenType


@dataclass
class DependencyNode:
    path: Path
    kind: str
    content: str


@dataclass
class DependencyEdge:
    source: Path
    target: Path
    kind: str


@dataclass
class HTMLTag:
    name: str
    opening: str
    closing: str
    is_end: bool
    is_self_closing: bool
    attributes: list
    end_index: int


class DependencyGraph:
    def __init__(self, html_path: Path, html_lexer: HTMLLexer):
        self.html_path = html_path.resolve()
        self.html_lexer = html_lexer
        self.nodes = {}
        self.edges = []
        self.html_dependencies = {}
        self.root = self._read_node(self.html_path, "html")
        self._discover_html_dependencies()

    def _read_node(self, path: Path, kind: str) -> DependencyNode:
        node = self.nodes.get(path)
        if node:
            if node.kind != kind:
                raise ValueError(f"{path} is referenced as both {node.kind} and {kind}")
            return node

        node = DependencyNode(path, kind, path.read_text(encoding="utf-8-sig"))
        self.nodes[path] = node
        return node

    @staticmethod
    def _local_path(source: Path, reference: str):
        url = urlsplit(reference.strip())
        if url.scheme or url.netloc or not url.path:
            return None

        return (source.parent / unquote(url.path)).resolve()

    def add_dependency(self, source: Path, reference: str, kind: str):
        path = self._local_path(source, reference)
        if path is None:
            return None
        if not path.is_file():
            raise FileNotFoundError(
                f"Local {kind} dependency {reference!r} referenced by {source} was not found"
            )

        node = self._read_node(path, kind)
        edge = DependencyEdge(source, path, kind)
        if edge not in self.edges:
            self.edges.append(edge)
        return node

    def _discover_html_dependencies(self):
        tokens = self.html_lexer.tokenize(self.root.content)
        for tag in _iter_tags(tokens):
            if tag.is_end:
                continue

            if tag.name == "link" and "stylesheet" in _attribute_value(tag, "rel").lower().split():
                reference = _attribute_value(tag, "href")
                kind = "css"
            elif tag.name == "script" and _is_javascript_type(_attribute_value(tag, "type")):
                reference = _attribute_value(tag, "src")
                kind = "js"
            else:
                continue

            if not reference:
                continue

            node = self.add_dependency(self.html_path, reference, kind)
            if node:
                self.html_dependencies[(tag.name, reference)] = node


def _parse_tag_at(tokens: list[HTMLToken], index: int):
    if tokens[index].type not in (HTMLTokenType.TAG_OPEN, HTMLTokenType.END_TAG_OPEN):
        return None

    end_index = index + 1
    while end_index < len(tokens) and tokens[end_index].type not in (
        HTMLTokenType.TAG_END,
        HTMLTokenType.SELF_CLOSING_TAG_END,
    ):
        end_index += 1
    if end_index == len(tokens):
        return None

    tag_name_index = index + 1
    while tag_name_index < end_index and tokens[tag_name_index].type != HTMLTokenType.TAG_NAME:
        tag_name_index += 1
    if tag_name_index == end_index:
        return None

    attributes = []
    attribute_index = tag_name_index + 1
    while attribute_index < end_index:
        token = tokens[attribute_index]
        if token.type != HTMLTokenType.ATTRIBUTE_NAME:
            attribute_index += 1
            continue

        name = token.value
        has_value = False
        raw_value = ""
        if (
            attribute_index + 1 < end_index
            and tokens[attribute_index + 1].type == HTMLTokenType.EQUALS
        ):
            has_value = True
            attribute_index += 2
            if attribute_index < end_index and tokens[attribute_index].type in (
                HTMLTokenType.STRING,
                HTMLTokenType.ATTRIBUTE_VALUE,
            ):
                raw_value = tokens[attribute_index].value
                attribute_index += 1
        attributes.append((name, has_value, raw_value))

    return HTMLTag(
        name=tokens[tag_name_index].value.lower(),
        opening=tokens[index].value,
        closing=tokens[end_index].value,
        is_end=tokens[index].type == HTMLTokenType.END_TAG_OPEN,
        is_self_closing=tokens[end_index].type == HTMLTokenType.SELF_CLOSING_TAG_END,
        attributes=attributes,
        end_index=end_index,
    )


def _iter_tags(tokens: list[HTMLToken]):
    index = 0
    while index < len(tokens):
        tag = _parse_tag_at(tokens, index)
        if tag is None:
            index += 1
            continue
        yield tag
        index = tag.end_index + 1


def _attribute_raw(tag: HTMLTag, name: str):
    for attribute_name, has_value, raw_value in tag.attributes:
        if attribute_name.lower() == name.lower():
            return raw_value if has_value else ""
    return ""


def _attribute_value(tag: HTMLTag, name: str):
    return _decode_attribute_value(_attribute_raw(tag, name))


def _decode_attribute_value(value: str):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return unescape(value)


def _is_javascript_type(value: str):
    script_type = value.strip().lower().split(";", 1)[0]
    return not script_type or script_type == "module" or script_type in {
        "application/ecmascript",
        "application/javascript",
        "text/ecmascript",
        "text/javascript",
    }


def _render_tag(tag: HTMLTag, attributes=None):
    if attributes is None:
        attributes = tag.attributes

    rendered = tag.opening + tag.name
    if not tag.is_end:
        for name, has_value, raw_value in attributes:
            rendered += " " + name
            if has_value:
                rendered += "=" + (raw_value or '""')
    return rendered + tag.closing


def _tokens_match(left, right):
    if len(left) != 2 or len(right) != 2:
        return False
    return all(
        actual.type == expected.type and actual.value == expected.value
        for actual, expected in zip(left, right)
    )


def _js_needs_separator(lexer: JsLexer, previous: JsToken, current: JsToken):
    return not _tokens_match(
        lexer.tokenize(previous.value + current.value),
        [previous, current],
    )


def _minify_js(source: str, lexer: JsLexer):
    tokens = lexer.tokenize(source)
    output = []
    previous = None
    cursor = 0
    keep_line_break = False
    line_break = re.compile(r"[\r\n\u2028\u2029]")

    for token in tokens:
        gap = source[cursor:token.start]
        keep_line_break = keep_line_break or bool(line_break.search(gap))
        cursor = token.end

        if token.type == JsTokenType.COMMENT:
            keep_line_break = keep_line_break or bool(line_break.search(token.value))
            if token.value.startswith("/*!"):
                output.append(token.value)
                previous = None
            continue

        if previous is not None:
            if keep_line_break:
                output.append("\n")
            elif _js_needs_separator(lexer, previous, token):
                output.append(" ")
        output.append(token.value)
        previous = token
        keep_line_break = False

    return "".join(output)


def _css_needs_separator(lexer: CssLexer, previous: CssToken, current: CssToken):
    return not _tokens_match(
        lexer.tokenize(previous.value + current.value),
        [previous, current],
    )


def _css_space_is_optional(previous: CssToken, current: CssToken):
    optional_types = {
        CssTokenType.COMMA,
        CssTokenType.SEMICOLON,
        CssTokenType.OPEN_CURLY,
        CssTokenType.CLOSE_CURLY,
    }
    return previous.type in optional_types or current.type in optional_types


def _minify_css(source: str, lexer: CssLexer):
    tokens = lexer.tokenize(source)
    output = []
    previous = None
    cursor = 0
    pending_space = False

    for token in tokens:
        gap = source[cursor:token.start]
        pending_space = pending_space or bool(gap)
        cursor = token.end

        if token.type == CssTokenType.COMMENT:
            if token.value.startswith("/*!"):
                output.append(token.value)
                previous = None
            continue

        if previous is not None:
            if _css_needs_separator(lexer, previous, token):
                output.append(" ")
            elif pending_space and not _css_space_is_optional(previous, token):
                output.append(" ")
        output.append(token.value)
        previous = token
        pending_space = False

    return "".join(output)


_CSS_IMPORT = re.compile(
    r"""@import\s+(?:url\(\s*)?(?:"([^"]+)"|'([^']+)'|([^)'\s;]+))\s*\)?([^;]*);""",
    re.IGNORECASE,
)


def _bundle_css(source: str, source_path: Path, graph: DependencyGraph,
                css_lexer: CssLexer, output_path: Path, stack=()):
    if source_path in stack:
        chain = " -> ".join(str(path) for path in (*stack, source_path))
        raise ValueError(f"CSS @import cycle detected: {chain}")

    replacements = []
    for token in css_lexer.tokenize(source):
        if token.type != CssTokenType.AT_KEYWORD or token.value.lower() != "@import":
            continue

        match = _CSS_IMPORT.match(source, token.start)
        if not match:
            raise ValueError(f"Unsupported CSS @import in {source_path}")

        reference = next((value for value in match.groups()[:3] if value is not None), "")
        modifier = match.group(4).strip()
        child = graph.add_dependency(source_path, reference, "css")
        if child is None:
            continue
        if modifier.lower().startswith(("layer", "supports")):
            raise ValueError(f"CSS @import layer/supports conditions are not supported in {source_path}")

        child_css = _bundle_css(
            child.content,
            child.path,
            graph,
            css_lexer,
            output_path,
            (*stack, source_path),
        )
        if modifier:
            child_css = f"@media {modifier}{{{child_css}}}"
        replacements.append((token.start, match.end(), child_css))

    if replacements:
        parts = []
        cursor = 0
        for start, end, replacement in replacements:
            parts.append(
                _rebase_css_urls(source[cursor:start], source_path, output_path, css_lexer)
            )
            parts.append(replacement)
            cursor = end
        parts.append(_rebase_css_urls(source[cursor:], source_path, output_path, css_lexer))
        source = "".join(parts)
    else:
        source = _rebase_css_urls(source, source_path, output_path, css_lexer)

    if re.search(r"</style", source, re.IGNORECASE):
        raise ValueError(f"Cannot safely inline </style in {source_path}")

    return _minify_css(source, css_lexer)


def _rebase_css_urls(source: str, source_path: Path, output_path: Path, lexer: CssLexer):
    tokens = lexer.tokenize(source)
    replacements = []
    for index, token in enumerate(tokens):
        if token.type != CssTokenType.FUNCTION or token.value.lower() != "url(":
            continue

        close = next(
            (
                candidate
                for candidate in tokens[index + 1:]
                if candidate.type == CssTokenType.CLOSE_PAREN
            ),
            None,
        )
        if close is None:
            continue

        raw_value = source[token.end:close.start].strip()
        quote_char = raw_value[0] if raw_value[:1] in ("'", '"') else ""
        reference = raw_value[1:-1] if quote_char and raw_value.endswith(quote_char) else raw_value
        url = urlsplit(reference)
        if url.scheme or url.netloc or not url.path:
            continue

        target = (source_path.parent / unquote(url.path)).resolve()
        if not target.is_file():
            continue

        relative = Path(os.path.relpath(target, output_path.parent)).as_posix()
        rebased = urlunsplit(("", "", quote(relative, safe="/-._~"), url.query, url.fragment))
        replacements.append((token.start, close.end, f'url("{rebased}")'))

    for start, end, replacement in reversed(replacements):
        source = source[:start] + replacement + source[end:]
    return source


def _rebase_html_url(reference: str, source_path: Path, output_path: Path):
    url = urlsplit(reference)
    if url.scheme or url.netloc or not url.path:
        return reference

    target = (source_path.parent / unquote(url.path)).resolve()
    if not target.is_file():
        return reference

    relative = Path(os.path.relpath(target, output_path.parent)).as_posix()
    return urlunsplit(("", "", quote(relative, safe="/-._~"), url.query, url.fragment))


def _minify_external_script(node: DependencyNode, js_lexer: JsLexer):
    tokens = js_lexer.tokenize(node.content)
    for index, token in enumerate(tokens):
        if token.type != JsTokenType.KEYWORD or token.value != "import":
            continue
        previous = tokens[index - 1].value if index else ""
        following = tokens[index + 1].value if index + 1 < len(tokens) else ""
        if previous in (".", "?.") or following == ":":
            continue
        raise ValueError(f"JavaScript module imports cannot be bundled from {node.path}")

    if re.search(r"</script", node.content, re.IGNORECASE):
        raise ValueError(f"Cannot safely inline </script in {node.path}")
    return _minify_js(node.content, js_lexer)


def _render_html(graph: DependencyGraph, output_path: Path,
                 html_lexer: HTMLLexer, css_lexer: CssLexer, js_lexer: JsLexer):
    tokens = html_lexer.tokenize(graph.root.content)
    output = []
    raw_tag = None
    raw_script_type = ""
    skip_external_script = False
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if token.type == HTMLTokenType.COMMENT:
            if token.value.lower().startswith("<!--[if"):
                output.append(token.value)
            index += 1
            continue

        if token.type in (HTMLTokenType.TAG_OPEN, HTMLTokenType.END_TAG_OPEN):
            tag = _parse_tag_at(tokens, index)
            if tag is None:
                if not skip_external_script:
                    output.append(token.value)
                index += 1
                continue
            end_index = tag.end_index

            if skip_external_script:
                if tag.is_end and tag.name == "script":
                    skip_external_script = False
                index = end_index + 1
                continue

            if tag.is_end:
                output.append(_render_tag(tag))
                if tag.name == raw_tag:
                    raw_tag = None
                    raw_script_type = ""
            else:
                reference = _attribute_value(tag, "href") if tag.name == "link" else _attribute_value(tag, "src")
                dependency = graph.html_dependencies.get((tag.name, reference))

                if dependency and tag.name == "link":
                    css = _bundle_css(
                        dependency.content,
                        dependency.path,
                        graph,
                        css_lexer,
                        output_path,
                    )
                    style_attributes = [
                        attribute for attribute in tag.attributes
                        if attribute[0].lower() not in {
                            "href", "rel", "integrity", "crossorigin", "referrerpolicy"
                        }
                    ]
                    style_tag = HTMLTag("style", "<", ">", False, False, style_attributes, 0)
                    output.extend((_render_tag(style_tag), css, "</style>"))
                elif dependency and tag.name == "script":
                    if any(name.lower() in ("async", "defer") for name, _, _ in tag.attributes):
                        raise ValueError(
                            f"Cannot inline async/defer script without changing execution order: {dependency.path}"
                        )
                    script = _minify_external_script(dependency, js_lexer)
                    script_attributes = [
                        attribute for attribute in tag.attributes
                        if attribute[0].lower() not in {
                            "src", "integrity", "crossorigin", "referrerpolicy"
                        }
                    ]
                    script_tag = HTMLTag("script", "<", ">", False, False, script_attributes, 0)
                    output.extend((_render_tag(script_tag), script, "</script>"))
                    skip_external_script = True
                else:
                    attributes = []
                    for name, has_value, raw_value in tag.attributes:
                        if has_value and name.lower() == "style":
                            css_value = _bundle_css(
                                _decode_attribute_value(raw_value),
                                graph.html_path,
                                graph,
                                css_lexer,
                                output_path,
                            )
                            raw_value = '"' + escape(css_value, quote=True) + '"'
                        elif has_value and name.lower().startswith("on"):
                            script_value = _decode_attribute_value(raw_value)
                            inline_script = DependencyNode(graph.html_path, "js", script_value)
                            raw_value = '"' + escape(
                                _minify_external_script(inline_script, js_lexer),
                                quote=True,
                            ) + '"'
                        elif has_value and name.lower() in {
                            "href", "src", "poster", "data", "action", "formaction", "cite", "background"
                        }:
                            value = _decode_attribute_value(raw_value)
                            rebased = _rebase_html_url(value, graph.html_path, output_path)
                            raw_value = f'"{rebased}"'
                        attributes.append((name, has_value, raw_value))
                    output.append(_render_tag(tag, attributes))
                    if not tag.is_self_closing and tag.name in ("script", "style"):
                        raw_tag = tag.name
                        raw_script_type = _attribute_value(tag, "type")

            index = end_index + 1
            continue

        if skip_external_script:
            index += 1
            continue

        if token.type == HTMLTokenType.TEXT and raw_tag == "style":
            if re.search(r"</style", token.value, re.IGNORECASE):
                raise ValueError("Cannot safely inline </style in an HTML style block")
            css = _bundle_css(
                token.value,
                graph.html_path,
                graph,
                css_lexer,
                output_path,
            )
            output.append(css)
        elif token.type == HTMLTokenType.TEXT and raw_tag == "script" and _is_javascript_type(raw_script_type):
            inline_script = DependencyNode(graph.html_path, "js", token.value)
            output.append(_minify_external_script(inline_script, js_lexer))
        else:
            output.append(token.value)
        index += 1

    return "".join(output)


def build_bundle(html_path: Path, output_path: Path):
    html_lexer = HTMLLexer()
    css_lexer = CssLexer()
    js_lexer = JsLexer()
    graph = DependencyGraph(html_path, html_lexer)
    return _render_html(graph, output_path.resolve(), html_lexer, css_lexer, js_lexer), graph


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Inline and minimize local CSS and JavaScript dependencies in an HTML file. "
            "Remote resources are left external."
        )
    )
    parser.add_argument("html_file", type=Path, help="HTML file to bundle")
    parser.add_argument(
        "output_file",
        type=Path,
        nargs="?",
        help="destination HTML file (defaults to <input>.min.html beside the input)",
    )
    args = parser.parse_args(argv)

    html_path = args.html_file.resolve()
    if not html_path.is_file():
        parser.error(f"HTML file not found: {html_path}")
    output_path = args.output_file.resolve() if args.output_file else html_path.with_name(
        f"{html_path.stem}.min{html_path.suffix}"
    )
    if output_path == html_path:
        parser.error("output file must be different from the input HTML file")

    try:
        bundled_html, graph = build_bundle(html_path, output_path)
        output_path.write_text(bundled_html, encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as error:
        print(f"hcjm: error: {error}", file=sys.stderr)
        return 1

    print(f"Saved minimized HTML to {output_path}")
    print(f"Bundled {len(graph.edges)} local dependency edge(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
