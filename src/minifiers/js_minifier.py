import re

from ..lexers.js_lexer import JsLexer, JsToken, JsTokenType


def _tokens_match(left, right):
    if len(left) != 2 or len(right) != 2:
        return False
    return all(
        actual.type == expected.type and actual.value == expected.value
        for actual, expected in zip(left, right)
    )


def _needs_separator(lexer: JsLexer, previous: JsToken, current: JsToken):
    return not _tokens_match(
        lexer.tokenize(previous.value + current.value),
        [previous, current],
    )


def minify_js(source: str, lexer: JsLexer):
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
            elif _needs_separator(lexer, previous, token):
                output.append(" ")
        output.append(token.value)
        previous = token
        keep_line_break = False

    return "".join(output)
