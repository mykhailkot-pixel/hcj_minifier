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


def _can_end_expression(token):
    return (
        token.type in {
            JsTokenType.IDENTIFIER,
            JsTokenType.NUMBER,
            JsTokenType.STRING,
            JsTokenType.TEMPLATE,
        }
        or token.value in {
            ")", "]", "}", "++", "--", "this", "super", "true", "false", "null",
        }
    )


def _is_control_condition_close(tokens, index):
    depth = 0
    for opening in range(index, -1, -1):
        if tokens[opening].value == ")":
            depth += 1
        elif tokens[opening].value == "(":
            depth -= 1
            if depth == 0:
                return opening > 0 and tokens[opening - 1].value in {
                    "catch", "for", "if", "switch", "while", "with",
                }
    return False


def _needs_line_break_semicolon(tokens, previous_index, current_index):
    previous = tokens[previous_index]
    current = tokens[current_index]

    if current.value == ";":
        return False
    if previous.value in {"async", "break", "continue", "return", "throw", "yield"}:
        return True
    if current.value in {"++", "--"} and _can_end_expression(previous):
        return True
    if (
        previous.value == ")"
        and _is_control_condition_close(tokens, previous_index)
    ):
        return False

    starts_statement = current.type in {
        JsTokenType.IDENTIFIER,
        JsTokenType.NUMBER,
        JsTokenType.STRING,
        JsTokenType.TEMPLATE,
    } or current.value in {
        "!", "~", "async", "await", "class", "const", "debugger", "delete", "do",
        "for", "function", "if", "let", "new", "return", "switch", "throw", "try",
        "typeof", "var", "void", "while", "yield", "{",
    }
    return _can_end_expression(previous) and starts_statement


def minify_js(source: str, lexer: JsLexer):
    tokens = lexer.tokenize(source)
    output = []
    previous = None
    previous_index = None
    cursor = 0
    keep_line_break = False
    line_break = re.compile(r"[\r\n\u2028\u2029]")

    for index, token in enumerate(tokens):
        gap = source[cursor:token.start]
        keep_line_break = keep_line_break or bool(line_break.search(gap))
        cursor = token.end

        if token.type == JsTokenType.COMMENT:
            keep_line_break = keep_line_break or bool(line_break.search(token.value))
            if token.value.startswith("/*!"):
                output.append(line_break.sub(" ", token.value))
            continue

        if previous is not None:
            if keep_line_break and _needs_line_break_semicolon(
                tokens, previous_index, index
            ):
                output.append(";")
            elif _needs_separator(lexer, previous, token):
                output.append(" ")
        output.append(token.value)
        previous = token
        previous_index = index
        keep_line_break = False

    return "".join(output)
