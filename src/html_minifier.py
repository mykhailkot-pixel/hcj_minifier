from html import unescape
import re


_BOOLEAN_ATTRIBUTES = frozenset({
    "allowfullscreen", "async", "autofocus", "autoplay", "checked", "controls",
    "default", "defer", "disabled", "formnovalidate", "hidden", "inert", "ismap",
    "itemscope", "loop", "multiple", "muted", "nomodule", "novalidate", "open",
    "playsinline", "readonly", "required", "reversed", "selected",
})
_DEFAULT_ATTRIBUTES = {
    ("input", "type"): {"text"},
    ("button", "type"): {"submit"},
    ("form", "method"): {"get"},
    ("ol", "type"): {"1"},
    ("script", "type"): {"text/javascript"},
    ("style", "type"): {"text/css"},
    ("textarea", "wrap"): {"soft"},
}
_PRESERVE_TEXT_TAGS = {
    "iframe", "listing", "noembed", "noframes", "plaintext", "pre", "script",
    "style", "svg", "textarea", "xmp",
}
_UNQUOTED_FORBIDDEN = re.compile(r"""[\s"'`=<>]""")
_HTML_WHITESPACE = re.compile(r"[ \t\n\f\r]+")
_WHITESPACE_STYLE = re.compile(r"\b(?:white-space|whiteSpace)\s*:", re.IGNORECASE)
_LEADING_DOCTYPE_SPACE = re.compile(r"^[ \t\n\f\r]+(?=<!doctype\b)", re.IGNORECASE)


def decode_attribute_value(value: str):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return unescape(value)


def _unquote_attribute_value(raw_value: str, self_closing=False):
    if (
        len(raw_value) < 2
        or raw_value[0] not in ("'", '"')
        or raw_value[-1] != raw_value[0]
        or self_closing
    ):
        return raw_value

    value = raw_value[1:-1]
    if not value or _UNQUOTED_FORBIDDEN.search(value):
        return raw_value
    return value


def minify_attributes(tag_name, attributes):
    unique_attributes = []
    seen = set()
    for attribute in attributes:
        name, _, _ = attribute
        lowered_name = name.lower()
        if lowered_name in seen:
            continue
        seen.add(lowered_name)
        unique_attributes.append(attribute)

    defaults = _DEFAULT_ATTRIBUTES
    result = []
    for name, has_value, raw_value in unique_attributes:
        default_values = defaults.get((tag_name.lower(), name.lower()))
        if (
            has_value
            and default_values
            and decode_attribute_value(raw_value).strip().lower() in default_values
        ):
            continue
        result.append((name, has_value, raw_value))
    return result


def render_tag(tag, attributes=None):
    if attributes is None:
        attributes = tag.attributes
    attributes = minify_attributes(tag.name, attributes)

    rendered = tag.opening + tag.name
    if not tag.is_end:
        for name, has_value, raw_value in attributes:
            rendered += " " + name
            if has_value:
                if name.lower() in _BOOLEAN_ATTRIBUTES:
                    continue
                if raw_value:
                    raw_value = _unquote_attribute_value(
                        raw_value,
                        self_closing=tag.is_self_closing,
                    )
                rendered += "=" + (raw_value or '""')
    return rendered + tag.closing


def should_preserve_comment(value: str):
    lowered = value.lower()
    return lowered.startswith("<!--[if") or value.startswith("<!--!")


def minify_doctype(value: str):
    if re.fullmatch(r"<!doctype\s+html\s*>", value, re.IGNORECASE):
        return "<!doctype html>"
    return value


def remove_space_before_doctype(value: str):
    return _LEADING_DOCTYPE_SPACE.sub("", value, count=1)


def minify_text_node(value: str, preserve=False):
    return value if preserve else _HTML_WHITESPACE.sub(" ", value)


def may_preserve_text_whitespace(sources):
    return any(_WHITESPACE_STYLE.search(unescape(source)) for source in sources)


def preserve_text_for_tag(tag):
    return tag.name.lower() in _PRESERVE_TEXT_TAGS or any(
        name.lower() == "contenteditable"
        for name, _, _ in tag.attributes
    )
