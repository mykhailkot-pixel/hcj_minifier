from itertools import count, product
import re
import string

from .css_lexer import CssLexer, CssTokenType
from .js_lexer import JsLexer, JsTokenType


_ALPHABET = string.ascii_lowercase + string.ascii_uppercase
_DOM_NAME = re.compile(r"[-_a-zA-Z0-9]+\Z")
_SELECTOR_RE = re.compile(
    r"#([-_a-zA-Z][-_a-zA-Z0-9]*)|\.([-_a-zA-Z][-_a-zA-Z0-9]*)"
)
_GROUPING_AT_RULES = {
    "@container",
    "@document",
    "@layer",
    "@media",
    "@scope",
    "@supports",
}


def _significant(tokens):
    return [
        token for token in tokens
        if token.type not in (JsTokenType.COMMENT, JsTokenType.WHITESPACE)
    ]


def _template_expressions(value):
    expressions = []
    index = 1
    while index < len(value) - 1:
        if value[index] == "\\":
            index += 2
            continue
        if not value.startswith("${", index):
            index += 1
            continue

        start = index + 2
        cursor = start
        depth = 0
        while cursor < len(value) - 1:
            char = value[cursor]
            if char in ("'", '"', "`") or value.startswith(("//", "/*"), cursor):
                return None
            if char == "\\":
                cursor += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                if depth == 0:
                    expressions.append(value[start:cursor])
                    index = cursor + 1
                    break
                depth -= 1
            cursor += 1
        else:
            return None
    return expressions


def _template_reference_text(value):
    expressions = _template_expressions(value)
    return [value] if expressions is None else expressions


def _matching_close(tokens, start):
    pairs = {"(": ")", "[": "]", "{": "}"}
    opening = tokens[start].value
    closing = pairs.get(opening)
    if closing is None:
        return None

    depth = 1
    for index in range(start + 1, len(tokens)):
        if tokens[index].value == opening:
            depth += 1
        elif tokens[index].value == closing:
            depth -= 1
            if depth == 0:
                return index
    return None


def _parameter_binding_indices(tokens, start, end, blocked):
    segment_start = start
    depth = 0
    segments = []
    for index in range(start, end):
        value = tokens[index].value
        if value in ("(", "[", "{"):
            depth += 1
        elif value in (")", "]", "}"):
            depth -= 1
        elif value == "," and depth == 0:
            segments.append((segment_start, index))
            segment_start = index + 1
    segments.append((segment_start, end))

    indices = []
    for segment_start, segment_end in segments:
        if segment_start == segment_end:
            continue
        first = segment_start + (1 if tokens[segment_start].value == "..." else 0)
        if first < segment_end and tokens[first].type == JsTokenType.IDENTIFIER:
            indices.append(first)
        else:
            blocked.update(
                token.value for token in tokens[segment_start:segment_end]
                if token.type == JsTokenType.IDENTIFIER
            )
    return indices


def _variable_binding_indices(tokens, start, blocked):
    indices = []
    index = start + 1
    while index < len(tokens):
        if tokens[index].type == JsTokenType.IDENTIFIER:
            indices.append(index)
            index += 1
        elif tokens[index].value in ("{", "["):
            closing = _matching_close(tokens, index)
            if closing is None:
                return indices
            blocked.update(
                token.value for token in tokens[index + 1:closing]
                if token.type == JsTokenType.IDENTIFIER
            )
            index = closing + 1
        else:
            return indices

        depth = 0
        while index < len(tokens):
            value = tokens[index].value
            if value in ("(", "[", "{"):
                depth += 1
            elif value in (")", "]", "}"):
                if depth == 0:
                    return indices
                depth -= 1
            elif depth == 0 and value in (";", "in", "of"):
                return indices
            elif depth == 0 and value == ",":
                index += 1
                break
            elif (
                depth == 0
                and value in ("class", "const", "function", "let", "return", "var")
                and (index == 0 or tokens[index - 1].value not in (".", "?."))
            ):
                return indices
            index += 1
        else:
            return indices


def _javascript_binding_info(tokens, global_names=(), global_blocked=()):
    parents = {0: None}
    scope_at = [0] * len(tokens)
    scope_for_open = {}
    stack = [0]
    next_scope = 1
    for index, token in enumerate(tokens):
        if token.value == "{":
            scope_at[index] = stack[-1]
            parents[next_scope] = stack[-1]
            scope_for_open[index] = next_scope
            stack.append(next_scope)
            next_scope += 1
        elif token.value == "}":
            scope_at[index] = stack[-1]
            if len(stack) > 1:
                stack.pop()
        else:
            scope_at[index] = stack[-1]

    bindings = {}
    binding_indices = {}
    blocked = set()
    function_scopes = set()
    global_object_names = set()
    unbound_names = set()

    controls = {"catch", "for", "if", "switch", "while", "with"}
    for index, token in enumerate(tokens):
        if token.type == JsTokenType.KEYWORD and token.value == "function":
            cursor = index + 1
            if cursor < len(tokens) and tokens[cursor].value == "*":
                cursor += 1
            if cursor < len(tokens) and tokens[cursor].type == JsTokenType.IDENTIFIER:
                cursor += 1
            while cursor < len(tokens) and tokens[cursor].value not in ("(", "{", ";"):
                cursor += 1
            if cursor < len(tokens) and tokens[cursor].value == "(":
                closing = _matching_close(tokens, cursor)
                if closing is not None and closing + 1 in scope_for_open:
                    function_scopes.add(scope_for_open[closing + 1])
        elif token.value == "=>":
            body_open = index + 1
            if body_open in scope_for_open:
                function_scopes.add(scope_for_open[body_open])
        elif token.value == "(":
            closing = _matching_close(tokens, index)
            if closing is None or closing + 1 not in scope_for_open or index == 0:
                continue
            previous = tokens[index - 1]
            if (
                previous.type == JsTokenType.IDENTIFIER
                and previous.value not in controls
                and (index < 2 or tokens[index - 2].value != "function")
            ):
                function_scopes.add(scope_for_open[closing + 1])

    def add_binding(token_index, scope):
        name = tokens[token_index].value
        bindings.setdefault(scope, set()).add(name)
        binding_indices[token_index] = name

    for index, token in enumerate(tokens):
        if (
            token.type == JsTokenType.KEYWORD
            and token.value in ("const", "let", "var")
            and (index == 0 or tokens[index - 1].value not in (".", "?."))
        ):
            for binding_index in _variable_binding_indices(tokens, index, blocked):
                scope = scope_at[binding_index]
                if token.value == "var":
                    while scope not in function_scopes and parents[scope] is not None:
                        scope = parents[scope]
                    if scope == 0:
                        global_object_names.add(tokens[binding_index].value)
                add_binding(binding_index, scope)
        elif (
            token.type == JsTokenType.KEYWORD
            and token.value == "function"
            and (index == 0 or tokens[index - 1].value not in (".", "?."))
        ):
            cursor = index + 1
            if cursor < len(tokens) and tokens[cursor].value == "*":
                cursor += 1
            name_index = None
            if cursor < len(tokens) and tokens[cursor].type == JsTokenType.IDENTIFIER:
                name_index = cursor
                cursor += 1
            while cursor < len(tokens) and tokens[cursor].value not in ("(", "{", ";"):
                cursor += 1
            if cursor < len(tokens) and tokens[cursor].value == "(":
                closing = _matching_close(tokens, cursor)
                if closing is not None:
                    body_open = closing + 1 if closing + 1 < len(tokens) and tokens[closing + 1].value == "{" else None
                    body_scope = scope_for_open.get(body_open, scope_at[index])
                    if body_open is not None:
                        function_scopes.add(body_scope)
                        for parameter_index in range(cursor + 1, closing):
                            scope_at[parameter_index] = body_scope
                    if name_index is not None:
                        is_expression = index > 0 and tokens[index - 1].value in (
                            "=", "(", "[", ":", ",", "return",
                        )
                        if not is_expression and scope_at[index] == 0:
                            global_object_names.add(tokens[name_index].value)
                        add_binding(
                            name_index,
                            body_scope if is_expression else scope_at[index],
                        )
                    for binding in _parameter_binding_indices(
                        tokens, cursor + 1, closing, blocked
                    ):
                        add_binding(binding, body_scope)
        elif (
            token.type == JsTokenType.KEYWORD
            and token.value == "class"
            and (index == 0 or tokens[index - 1].value not in (".", "?."))
        ):
            if index + 1 < len(tokens) and tokens[index + 1].type == JsTokenType.IDENTIFIER:
                opening = next(
                    (
                        cursor for cursor in range(index + 1, len(tokens))
                        if tokens[cursor].value == "{"
                    ),
                    None,
                )
                scope = scope_for_open.get(opening, scope_at[index])
                is_expression = index > 0 and tokens[index - 1].value in ("=", "(", ",", "return")
                add_binding(index + 1, scope if is_expression else scope_at[index])

    for opening, token in enumerate(tokens):
        if token.value != "(":
            continue
        closing = _matching_close(tokens, opening)
        if closing is None:
            continue
        body_open = closing + 1
        if body_open >= len(tokens) or tokens[body_open].value != "{":
            continue
        body_scope = scope_for_open[body_open]

        if opening and tokens[opening - 1].value == "catch":
            for binding in _parameter_binding_indices(tokens, opening + 1, closing, blocked):
                add_binding(binding, body_scope)
        elif (
            opening
            and tokens[opening - 1].type == JsTokenType.IDENTIFIER
            and tokens[opening - 1].value not in controls
            and (opening < 2 or tokens[opening - 2].value != "function")
        ):
            function_scopes.add(body_scope)
            for parameter_index in range(opening + 1, closing):
                scope_at[parameter_index] = body_scope
            for binding in _parameter_binding_indices(tokens, opening + 1, closing, blocked):
                add_binding(binding, body_scope)

    for index, token in enumerate(tokens):
        if token.value == "=>":
            params = []
            if index and tokens[index - 1].value == ")":
                opening = None
                depth = 0
                for cursor in range(index - 1, -1, -1):
                    if tokens[cursor].value == ")":
                        depth += 1
                    elif tokens[cursor].value == "(":
                        depth -= 1
                        if depth == 0:
                            opening = cursor
                            break
                if opening is not None:
                    params = _parameter_binding_indices(
                        tokens, opening + 1, index - 1, blocked
                    )
            elif index and tokens[index - 1].type == JsTokenType.IDENTIFIER:
                params = [index - 1]

            body_open = index + 1 if index + 1 < len(tokens) and tokens[index + 1].value == "{" else None
            if body_open is None:
                blocked.update(tokens[parameter].value for parameter in params)
            else:
                body_scope = scope_for_open[body_open]
                function_scopes.add(body_scope)
                if index and tokens[index - 1].value == ")" and opening is not None:
                    for parameter_index in range(opening + 1, index - 1):
                        scope_at[parameter_index] = body_scope
                elif index and tokens[index - 1].type == JsTokenType.IDENTIFIER:
                    scope_at[index - 1] = body_scope
                for parameter in params:
                    add_binding(parameter, body_scope)

    for index, token in enumerate(tokens):
        if token.type != JsTokenType.IDENTIFIER or index == 0 or index + 1 >= len(tokens):
            continue
        if (
            tokens[index - 1].value in ("{", ",")
            and tokens[index + 1].value in ("}", ",")
        ):
            blocked.add(token.value)
        if (
            index >= 2
            and tokens[index - 1].value == "."
            and tokens[index - 2].value in ("this", "window", "globalThis")
        ):
            blocked.add(token.value)
    for index, token in enumerate(tokens):
        if token.type != JsTokenType.KEYWORD or token.value != "class":
            continue
        opening = next(
            (cursor for cursor in range(index + 1, len(tokens)) if tokens[cursor].value == "{"),
            None,
        )
        if opening is None:
            continue
        closing = _matching_close(tokens, opening)
        if closing is None:
            continue
        depth = 0
        for cursor in range(opening + 1, closing):
            if (
                depth == 0
                and tokens[cursor].type == JsTokenType.IDENTIFIER
                and cursor + 1 < closing
                and tokens[cursor + 1].value == "="
                and tokens[cursor - 1].value in ("{", ";", "static")
            ):
                blocked.add(tokens[cursor].value)
            if tokens[cursor].value == "{":
                depth += 1
            elif tokens[cursor].value == "}":
                depth -= 1

    all_names = {
        name for scope_bindings in bindings.values()
        for name in scope_bindings
    }
    for token in tokens:
        if token.type != JsTokenType.TEMPLATE:
            continue
        for expression in _template_reference_text(token.value):
            for name in all_names | set(global_names):
                if re.search(
                    r"(?<![A-Za-z0-9_$])"
                    + re.escape(name)
                    + r"(?![A-Za-z0-9_$])",
                    expression,
                ):
                    blocked.add(name)
    blocked.update(global_blocked)
    rename_indices = set()
    for index, token in enumerate(tokens):
        if token.type != JsTokenType.IDENTIFIER:
            continue

        if (
            index >= 2
            and tokens[index - 1].value == "."
            and tokens[index - 2].value in {
                "window", "self", "globalThis", "frames", "top", "parent", "opener",
            }
        ):
            unbound_names.add(token.value)
        if (
            token.value in {
                "window", "self", "globalThis", "frames", "top", "parent", "opener",
            }
            and index + 3 < len(tokens)
            and tokens[index + 1].value == "["
            and tokens[index + 3].value == "]"
        ):
            property_name = _string_value([tokens[index + 2]])
            if property_name is not None:
                unbound_names.add(property_name)

        is_property_or_key = _is_js_property_or_key(tokens, index)
        if is_property_or_key and not _is_js_shorthand(tokens, index):
            continue

        bound = index in binding_indices
        if not bound:
            scope = scope_at[index]
            while scope is not None:
                if token.value in bindings.get(scope, ()):
                    bound = True
                    break
                scope = parents[scope]
        if not bound and token.value in global_names and token.value not in blocked:
            bound = True
        if not bound:
            unbound_names.add(token.value)
        if (
            bound
            and not is_property_or_key
            and token.value not in blocked
            and (token.value in all_names or token.value in global_names)
        ):
            rename_indices.add(index)

    return (
        bindings,
        rename_indices,
        blocked,
        global_object_names,
        binding_indices,
        unbound_names,
    )


def _selector_tokens(tokens):
    modes = ["rules"]
    segment_start = 0
    selectors = set()

    for index, token in enumerate(tokens):
        if token.type == CssTokenType.OPEN_CURLY:
            prelude = tokens[segment_start:index]
            first = next((item for item in prelude if item.type != CssTokenType.COMMENT), None)
            at_rule = first.value.lower() if first and first.type == CssTokenType.AT_KEYWORD else None
            mode = modes[-1]
            is_selector = not at_rule and mode == "rules"
            if not at_rule and mode == "declarations":
                is_selector = any(
                    item.type == CssTokenType.HASH
                    or (
                        item.type == CssTokenType.DELIM
                        and item.value == "."
                        and offset + 1 < len(prelude)
                        and prelude[offset + 1].type == CssTokenType.IDENT
                    )
                    for offset, item in enumerate(prelude)
                )
            if is_selector:
                selectors.update(range(segment_start, index))

            if at_rule in _GROUPING_AT_RULES:
                modes.append("rules")
            elif at_rule and "keyframes" in at_rule:
                modes.append("keyframes")
            elif at_rule:
                modes.append("declarations")
            else:
                modes.append("declarations")
            segment_start = index + 1
        elif token.type == CssTokenType.CLOSE_CURLY:
            if len(modes) > 1:
                modes.pop()
            segment_start = index + 1
        elif token.type == CssTokenType.SEMICOLON:
            segment_start = index + 1

    return selectors


def _css_dom_names(tokens):
    selectors = _selector_tokens(tokens)
    names = []
    for index in sorted(selectors):
        token = tokens[index]
        if token.type == CssTokenType.HASH:
            name = token.value[1:]
            if _DOM_NAME.fullmatch(name):
                names.append(name)
        elif (
            token.type == CssTokenType.DELIM
            and token.value == "."
            and index + 1 in selectors
            and index + 1 < len(tokens)
            and tokens[index + 1].type == CssTokenType.IDENT
            and _DOM_NAME.fullmatch(tokens[index + 1].value)
        ):
            names.append(tokens[index + 1].value)
    return names


def _call_arguments(tokens, opening):
    closing = _matching_close(tokens, opening)
    if closing is None:
        return None

    arguments = []
    start = opening + 1
    depth = 0
    for index in range(start, closing):
        value = tokens[index].value
        if value in ("(", "[", "{"):
            depth += 1
        elif value in (")", "]", "}"):
            depth -= 1
        elif value == "," and depth == 0:
            arguments.append(tokens[start:index])
            start = index + 1
    if start < closing:
        arguments.append(tokens[start:closing])
    return arguments


def _string_value(tokens):
    if len(tokens) != 1 or tokens[0].type != JsTokenType.STRING:
        return None
    value = tokens[0].value
    if len(value) < 2 or value[0] not in ("'", '"') or value[-1] != value[0]:
        return None
    value = value[1:-1]
    return None if "\\" in value else value


def _selector_literal_operations(tokens):
    operations = []
    dynamic_tokens = []

    def mark_dynamic(token):
        if token is not None and token not in dynamic_tokens:
            dynamic_tokens.append(token)

    simple_selectors = {
        "getElementById": "id",
        "getElementsByClassName": "classes",
        "querySelector": "selector",
        "querySelectorAll": "selector",
        "matches": "selector",
        "closest": "selector",
    }

    for index, token in enumerate(tokens):
        if token.type not in (JsTokenType.IDENTIFIER, JsTokenType.KEYWORD):
            continue
        method = token.value
        if index + 1 >= len(tokens) or tokens[index + 1].value != "(":
            continue

        mode = simple_selectors.get(method)
        is_class_list = (
            method in ("add", "remove", "toggle", "contains")
            and index >= 3
            and tokens[index - 1].value == "."
            and tokens[index - 2].value == "classList"
            and tokens[index - 3].value == "."
        )
        if is_class_list:
            mode = "class"
        if mode and index and tokens[index - 1].value == ".":
            arguments = _call_arguments(tokens, index + 1)
            if arguments is None:
                mark_dynamic(token)
                continue
            if not arguments:
                mark_dynamic(token)
                continue
            class_arguments = (
                arguments
                if mode == "class" and method in ("add", "remove")
                else arguments[:1]
            )
            for argument in class_arguments:
                value = _string_value(argument)
                if value is None:
                    mark_dynamic(argument[0] if argument else token)
                elif mode == "class":
                    operations.append((argument[0], mode))
                else:
                    operations.append((argument[0], mode))

        if method == "setAttribute" and index and tokens[index - 1].value == ".":
            arguments = _call_arguments(tokens, index + 1)
            if arguments is None or not arguments:
                mark_dynamic(token)
                continue
            attribute = _string_value(arguments[0])
            if attribute is not None and attribute.lower() in ("id", "class"):
                if len(arguments) < 2 or _string_value(arguments[1]) is None:
                    mark_dynamic(
                        arguments[1][0] if len(arguments) >= 2 and arguments[1]
                        else token
                    )
                else:
                    operations.append(
                        (arguments[1][0], "id" if attribute.lower() == "id" else "classes")
                    )
            elif attribute is None:
                mark_dynamic(arguments[0][0] if arguments[0] else token)

    for index, token in enumerate(tokens):
        if token.value not in ("id", "className") or index < 1 or tokens[index - 1].value != ".":
            continue
        if index + 1 >= len(tokens) or tokens[index + 1].value != "=":
            continue
        if index + 2 >= len(tokens) or tokens[index + 2].type != JsTokenType.STRING:
            mark_dynamic(tokens[index + 2] if index + 2 < len(tokens) else token)
            continue
        operations.append((tokens[index + 2], "id" if token.value == "id" else "classes"))

    comparison_operators = {"==", "===", "!=", "!=="}
    for index, token in enumerate(tokens):
        if token.type != JsTokenType.STRING or index < 3:
            continue
        if (
            tokens[index - 1].value in comparison_operators
            and tokens[index - 2].value in ("id", "className")
            and tokens[index - 3].value == "."
        ):
            operations.append(
                (token, "id" if tokens[index - 2].value == "id" else "classes")
            )

    return operations, dynamic_tokens


def _dom_names_in_value(value, mode):
    if mode == "selector":
        return [
            group for match in _SELECTOR_RE.finditer(value)
            for group in match.groups() if group
        ]
    if mode == "classes":
        return [name for name in value.split() if _DOM_NAME.fullmatch(name)]
    if mode == "class":
        return [value] if _DOM_NAME.fullmatch(value) else []
    return [value] if _DOM_NAME.fullmatch(value) else []


class IdentifierShortener:
    def __init__(self, js_lexer: JsLexer, css_lexer: CssLexer):
        self.js_lexer = js_lexer
        self.css_lexer = css_lexer
        self.dom_counts = {}
        self.dom_global_names = set()
        self.js_sources = []
        self.js_global_names = set()
        self.js_global_object_names = set()
        self.js_blocked_names = set()
        self.css_reserved = set()
        self.js_reserved = set()
        self._order = {}
        self.dom_map = {}
        self.js_map = {}

    def _add_dom(self, name):
        if not _DOM_NAME.fullmatch(name):
            return
        self._order.setdefault(name, len(self._order))
        self.dom_counts[name] = self.dom_counts.get(name, 0) + 1

    def add_html_id(self, value):
        self.css_reserved.add(value)
        self._add_dom(value)

    def add_html_classes(self, value):
        names = value.split()
        self.css_reserved.update(names)
        for name in names:
            self._add_dom(name)

    def add_html_id_reference(self, value, attribute):
        attribute = attribute.lower()
        if attribute in ("href", "xlink:href", "usemap"):
            if value.startswith("#"):
                self._add_dom(value[1:])
        elif attribute in ("for", "form", "list"):
            self._add_dom(value)
        elif attribute in {
            "aria-activedescendant", "aria-controls", "aria-describedby",
            "aria-details", "aria-errormessage", "aria-flowto",
            "aria-labelledby", "aria-owns", "headers", "itemref",
        }:
            for name in value.split():
                self._add_dom(name)

    def collect_css(self, source):
        tokens = self.css_lexer.tokenize(source)
        self.css_reserved.update(
            token.value for token in tokens
            if token.type in (CssTokenType.IDENT, CssTokenType.HASH)
        )
        for name in _css_dom_names(tokens):
            self._add_dom(name)
        for index, token in enumerate(tokens):
            if token.type != CssTokenType.FUNCTION or token.value.lower() != "url(":
                continue
            closing = next(
                (
                    candidate
                    for candidate in tokens[index + 1:]
                    if candidate.type == CssTokenType.CLOSE_PAREN
                ),
                None,
            )
            if closing is None:
                continue
            value = source[token.end:closing.start].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if value.startswith("#"):
                self._add_dom(value[1:])

    def collect_js(
        self, source, global_script=True, source_path=None, line_offset=0
    ):
        tokens = _significant(self.js_lexer.tokenize(source))
        self.js_sources.append(
            (tokens, global_script, source, source_path, line_offset)
        )
        self.js_reserved.update(
            token.value for token in tokens
            if token.type in (JsTokenType.IDENTIFIER, JsTokenType.KEYWORD)
        )

    def build(self):
        js_counts = {}
        analyses = []
        unsafe_dynamic = False
        dynamic_locations = []
        for tokens, global_script, source, source_path, line_offset in self.js_sources:
            (
                bindings,
                _,
                blocked,
                global_object_names,
                _,
                unbound_names,
            ) = _javascript_binding_info(tokens)
            self.dom_global_names.update(unbound_names)
            self.js_blocked_names.update(blocked)
            analyses.append((tokens, global_script, bindings))
            if global_script:
                self.js_global_names.update(bindings.get(0, ()))
                self.js_global_object_names.update(global_object_names)
            for index, token in enumerate(tokens):
                if token.type == JsTokenType.KEYWORD and token.value == "with":
                    unsafe_dynamic = True
                if (
                    token.value == "eval"
                    and index + 1 < len(tokens)
                    and tokens[index + 1].value == "("
                    and (index == 0 or tokens[index - 1].value not in (".", "?."))
                ):
                    unsafe_dynamic = True

            operations, dynamic_tokens = _selector_literal_operations(tokens)

            def record_dynamic(token):
                dynamic_locations.append(
                    (
                        str(source_path)
                        if source_path is not None
                        else "<JavaScript source>",
                        line_offset + 1 + source.count("\n", 0, token.start),
                        token.value,
                    )
                )

            for token in dynamic_tokens:
                record_dynamic(token)
            for token, mode in operations:
                value = _string_value([token])
                if value is None or "\\" in value:
                    record_dynamic(token)
                    continue
                for name in _dom_names_in_value(value, mode):
                    self._add_dom(name)

        global_names = self.js_global_names | self.js_global_object_names
        self.dom_global_names.difference_update(global_names)
        for tokens, _, _, _, _ in self.js_sources:
            for token in tokens:
                if token.type != JsTokenType.TEMPLATE:
                    continue
                self.js_blocked_names.update(
                    name for name in global_names
                    if any(
                        re.search(
                            r"(?<![A-Za-z0-9_$])"
                            + re.escape(name)
                            + r"(?![A-Za-z0-9_$])",
                            expression,
                        )
                        for expression in _template_reference_text(token.value)
                    )
                )

        for tokens, global_script, bindings in analyses:
            global_names = (
                self.js_global_names if global_script
                else self.js_global_object_names
            )
            _, rename_indices, _, _, _, _ = _javascript_binding_info(
                tokens,
                global_names=global_names,
                global_blocked=self.js_blocked_names,
            )
            for index in rename_indices:
                name = tokens[index].value
                js_counts[name] = js_counts.get(name, 0) + 1
                self._order.setdefault(name, len(self._order))

        if dynamic_locations and self.dom_counts:
            source_path, line, token = dynamic_locations[0]
            raise ValueError(
                f"Cannot safely shorten DOM identifiers at {source_path}:{line} "
                f"(token {token!r}) because JavaScript computes a "
                "selector or class name dynamically. The tool cannot determine which "
                "HTML/CSS names to update, so shortening them could break DOM lookups "
                "or generated classes.\n"
                'Fix: use literal strings for DOM IDs and classes (for example, '
                'document.getElementById("app") or element.classList.add("active")) '
                "instead of variables or template-generated names."
            )
        if unsafe_dynamic and js_counts:
            raise ValueError("Cannot safely shorten JavaScript bindings used with eval or with")

        counts = dict(self.dom_counts)
        for name, occurrences in js_counts.items():
            counts[name] = counts.get(name, 0) + occurrences
            self._order.setdefault(name, len(self._order))

        reserved = set(self.js_reserved) | set(self.css_reserved) | set(self.dom_counts)
        reserved.update(self.js_lexer.keywords)
        ordered_names = sorted(
            counts,
            key=lambda name: (-counts[name], self._order[name]),
        )
        aliases = {}
        available = self._short_names()
        for name in ordered_names:
            alias = next(available)
            while alias in reserved or alias in aliases.values():
                alias = next(available)
            aliases[name] = alias

        self.dom_map = {
            name: aliases[name]
            for name in self.dom_counts
            if name not in self.dom_global_names
        }
        self.js_map = {
            name: aliases[name] for name in js_counts
            if name in aliases and name not in self.js_blocked_names
        }
        return self.dom_map, self.js_map

    @staticmethod
    def _short_names():
        for length in count(1):
            for symbols in product(_ALPHABET, repeat=length):
                yield "".join(symbols)

    def _object_property_edits(self, tokens):
        if len(self.js_sources) != 1:
            return []

        _, _, _, _, binding_indices, _ = _javascript_binding_info(tokens)
        used_names = set(self.js_reserved) | set(self.js_lexer.keywords)
        available = self._short_names()
        edits = []

        for declaration_index, declaration in enumerate(tokens):
            if (
                declaration.type != JsTokenType.KEYWORD
                or declaration.value not in {"const", "let", "var"}
                or declaration_index + 3 >= len(tokens)
                or tokens[declaration_index + 1].type != JsTokenType.IDENTIFIER
                or tokens[declaration_index + 2].value != "="
                or tokens[declaration_index + 3].value != "{"
                or binding_indices.get(declaration_index + 1)
                != tokens[declaration_index + 1].value
                or (
                    declaration_index
                    and tokens[declaration_index - 1].value == "export"
                )
            ):
                continue

            name = tokens[declaration_index + 1].value
            if sum(bound_name == name for bound_name in binding_indices.values()) != 1:
                continue
            if any(
                token.type == JsTokenType.TEMPLATE
                and re.search(
                    r"(?<![A-Za-z0-9_$])" + re.escape(name) + r"(?![A-Za-z0-9_$])",
                    token.value,
                )
                for token in tokens
            ):
                continue

            opening = declaration_index + 3
            closing = _matching_close(tokens, opening)
            if closing is None:
                continue

            segments = []
            segment_start = opening + 1
            depth = 0
            for index in range(segment_start, closing):
                value = tokens[index].value
                if value in ("(", "[", "{"):
                    depth += 1
                elif value in (")", "]", "}"):
                    depth -= 1
                elif value == "," and depth == 0:
                    segments.append((segment_start, index))
                    segment_start = index + 1
            segments.append((segment_start, closing))

            property_indices = {}
            valid_object = True
            for start, end in segments:
                if start == end:
                    continue
                if (
                    end - start < 3
                    or tokens[start].type != JsTokenType.IDENTIFIER
                    or tokens[start + 1].value != ":"
                    or tokens[start].value == "__proto__"
                ):
                    valid_object = False
                    break
                property_indices.setdefault(tokens[start].value, []).append(start)
            if not valid_object or not property_indices:
                continue

            member_indices = {property_name: [] for property_name in property_indices}
            valid_references = True
            for index, token in enumerate(tokens):
                if (
                    token.type != JsTokenType.IDENTIFIER
                    or token.value != name
                    or index == declaration_index + 1
                ):
                    continue
                if _is_js_shorthand(tokens, index):
                    valid_references = False
                    break
                if _is_js_property_or_key(tokens, index):
                    continue
                if (
                    index + 2 < len(tokens)
                    and tokens[index + 1].value in (".", "?.")
                    and tokens[index + 2].type == JsTokenType.IDENTIFIER
                ):
                    property_name = tokens[index + 2].value
                    if property_name in member_indices:
                        member_indices[property_name].append(index + 2)
                    continue
                valid_references = False
                break
            if not valid_references:
                continue

            property_aliases = {}
            for property_name in property_indices:
                if len(property_name) <= 1:
                    continue
                alias = next(available)
                while alias in used_names:
                    alias = next(available)
                used_names.add(alias)
                property_aliases[property_name] = alias

            for property_name, alias in property_aliases.items():
                for index in property_indices[property_name]:
                    edits.append((
                        tokens[index].start,
                        tokens[index].end,
                        alias,
                    ))
                for index in member_indices[property_name]:
                    edits.append((
                        tokens[index].start,
                        tokens[index].end,
                        alias,
                    ))

        return edits

    def _inline_constants(self, source, source_identity=None):
        if source_identity is None:
            source_identity = source
        tokens = _significant(self.js_lexer.tokenize(source))
        all_tokens = self.js_lexer.tokenize(source)
        if not tokens:
            return source

        _, rename_indices, blocked, _, binding_indices, _ = _javascript_binding_info(tokens)
        replacements = []
        seen_declarations = set()

        for const_index, token in enumerate(tokens):
            if token.type != JsTokenType.KEYWORD or token.value != "const":
                continue
            if (
                const_index >= 2
                and tokens[const_index - 1].value == "("
                and tokens[const_index - 2].value == "for"
            ):
                continue
            if const_index and tokens[const_index - 1].value == "export":
                continue

            declaration_bindings = _variable_binding_indices(
                tokens, const_index, set()
            )
            if len(declaration_bindings) != 1:
                continue
            name_index = declaration_bindings[0]
            name = tokens[name_index].value
            if name in blocked or name in seen_declarations:
                continue
            seen_declarations.add(name)
            if sum(bound_name == name for bound_name in binding_indices.values()) != 1:
                continue
            if name_index + 2 >= len(tokens) or tokens[name_index + 1].value != "=":
                continue

            value_index = name_index + 2
            value_token = tokens[value_index]
            if not (
                value_token.type in (JsTokenType.NUMBER, JsTokenType.STRING)
                or (
                    value_token.type == JsTokenType.KEYWORD
                    and value_token.value in ("false", "null", "true")
                )
            ):
                continue

            next_index = value_index + 1
            has_semicolon = next_index < len(tokens) and tokens[next_index].value == ";"
            if has_semicolon:
                end = tokens[next_index].end
            elif next_index == len(tokens) or tokens[next_index].value == "}":
                end = value_token.end
            else:
                gap = source[value_token.end:tokens[next_index].start]
                if not re.search(r"[\r\n\u2028\u2029]", gap):
                    continue
                if tokens[next_index].value in {
                    "(", "[", ".", "?.", "?", ":", ",", "=", "+=", "-=",
                    "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=",
                    ">>>=", "**=", "&&=", "||=", "??=", "in", "instanceof",
                    "of", "+", "-", "*", "/", "%", "**", "&&", "||", "??",
                    "==", "===", "!=", "!==", "<", ">", "<=", ">=", "&",
                    "|", "^", "<<", ">>", ">>>", "++", "--",
                }:
                    continue
                if tokens[next_index].type == JsTokenType.TEMPLATE:
                    continue
                end = value_token.end

            if any(
                item.type == JsTokenType.COMMENT
                and token.start <= item.start < end
                for item in all_tokens
            ):
                continue

            uses = []
            safe = True
            for index, occurrence in enumerate(tokens):
                if (
                    occurrence.type != JsTokenType.IDENTIFIER
                    or occurrence.value != name
                    or index == name_index
                ):
                    continue
                if occurrence.start < token.start:
                    safe = False
                    break
                if _is_js_shorthand(tokens, index):
                    safe = False
                    break
                if _is_js_property_or_key(tokens, index):
                    continue
                if (
                    index not in rename_indices
                    or _is_js_write_reference(tokens, index)
                    or _is_js_destructuring_assignment(tokens, index)
                    or (
                        index + 1 < len(tokens)
                        and tokens[index + 1].value == "as"
                    )
                ):
                    safe = False
                    break

                replacement = value_token.value
                if (
                    index > 0
                    and tokens[index - 1].value == "new"
                ) or (
                    value_token.type == JsTokenType.NUMBER
                    and index + 1 < len(tokens)
                    and tokens[index + 1].value in (".", "?.")
                ):
                    replacement = "(" + replacement + ")"
                uses.append((occurrence.start, occurrence.end, replacement))

            if not safe:
                continue
            if any(
                other_source != source_identity
                and any(
                    (
                        other.type == JsTokenType.IDENTIFIER
                        and self.js_map.get(other.value, other.value) == name
                    )
                    or (
                        other.type == JsTokenType.TEMPLATE
                        and re.search(
                            r"(?<![A-Za-z0-9_$])"
                            + re.escape(name)
                            + r"(?![A-Za-z0-9_$])",
                            other.value,
                        )
                    )
                    for other in other_tokens
                )
                for other_tokens, _, other_source, _, _ in self.js_sources
            ):
                continue

            declaration_cost = (
                len("const") + 1 + len(name) + 1 + len(value_token.value)
                + (1 if has_semicolon else 0)
            )
            replacement_cost = sum(
                len(replacement) - len(name)
                for _, _, replacement in uses
            )
            if declaration_cost <= replacement_cost:
                continue

            replacements.extend(uses)
            replacements.append((token.start, end, ""))

        for start, end, replacement in sorted(replacements, reverse=True):
            source = source[:start] + replacement + source[end:]
        return source

    def mangle_html_value(self, value, attribute):
        attribute = attribute.lower()
        if attribute == "id":
            return self.dom_map.get(value, value)
        if attribute == "class":
            return " ".join(self.dom_map.get(name, name) for name in value.split())
        if attribute in ("href", "xlink:href", "usemap") and value.startswith("#"):
            return "#" + self.dom_map.get(value[1:], value[1:])
        if attribute in ("for", "form", "list"):
            return self.dom_map.get(value, value)
        if attribute in {
            "aria-activedescendant", "aria-controls", "aria-describedby",
            "aria-details", "aria-errormessage", "aria-flowto",
            "aria-labelledby", "aria-owns", "headers", "itemref",
        }:
            return " ".join(self.dom_map.get(name, name) for name in value.split())
        return value

    def mangle_css(self, source):
        tokens = self.css_lexer.tokenize(source)
        selectors = _selector_tokens(tokens)
        replacements = []
        for index in sorted(selectors):
            token = tokens[index]
            if token.type == CssTokenType.HASH:
                name = token.value[1:]
                if name in self.dom_map:
                    replacements.append((token.start, token.end, "#" + self.dom_map[name]))
            elif (
                token.type == CssTokenType.DELIM
                and token.value == "."
                and index + 1 in selectors
                and index + 1 < len(tokens)
                and tokens[index + 1].type == CssTokenType.IDENT
            ):
                name = tokens[index + 1].value
                if name in self.dom_map:
                    next_token = tokens[index + 1]
                    replacements.append((next_token.start, next_token.end, self.dom_map[name]))
        for index, token in enumerate(tokens):
            if token.type != CssTokenType.FUNCTION or token.value.lower() != "url(":
                continue
            closing = next(
                (
                    candidate
                    for candidate in tokens[index + 1:]
                    if candidate.type == CssTokenType.CLOSE_PAREN
                ),
                None,
            )
            if closing is None:
                continue
            raw_value = source[token.end:closing.start].strip()
            quote_char = raw_value[0] if raw_value[:1] in ("'", '"') else ""
            value = raw_value[1:-1] if quote_char and raw_value.endswith(quote_char) else raw_value
            if value.startswith("#") and value[1:] in self.dom_map:
                replacements.append(
                    (token.start, closing.end, f'url("#{self.dom_map[value[1:]]}")')
                )
        for start, end, replacement in sorted(replacements, reverse=True):
            source = source[:start] + replacement + source[end:]
        return source

    def mangle_js(self, source, global_script=True):
        source_identity = source
        tokens = _significant(self.js_lexer.tokenize(source))
        global_names = (
            self.js_global_names if global_script
            else self.js_global_object_names
        )
        _, rename_indices, _, _, _, _ = _javascript_binding_info(
            tokens,
            global_names=global_names,
            global_blocked=self.js_blocked_names,
        )
        replacements = []
        for index in rename_indices:
            token = tokens[index]
            if token.value in self.js_map:
                replacements.append(
                    (token.start, token.end, self.js_map[token.value])
                )

        operations, _ = _selector_literal_operations(tokens)
        for token, mode in operations:
            value = _string_value([token])
            if value is None:
                continue
            updated = _rename_dom_value(value, mode, self.dom_map)
            if updated != value:
                quote_char = token.value[0]
                replacements.append(
                    (token.start, token.end, quote_char + updated + quote_char)
                )

        replacements.extend(self._object_property_edits(tokens))
        for start, end, replacement in sorted(replacements, reverse=True):
            source = source[:start] + replacement + source[end:]
        return self._inline_constants(source, source_identity=source_identity)


def _is_js_property_or_key(tokens, index):
    if index and tokens[index - 1].value in (".", "?."):
        return True
    if (
        index + 1 < len(tokens)
        and tokens[index + 1].value == ":"
        and (index == 0 or tokens[index - 1].value != "?")
    ):
        return True
    if (
        index > 0
        and index + 1 < len(tokens)
        and tokens[index - 1].value in ("{", ",")
        and tokens[index + 1].value in ("}", ",")
    ):
        return True
    if index + 1 < len(tokens) and tokens[index + 1].value == "(":
        closing = _matching_close(tokens, index + 1)
        if (
            closing is not None
            and closing + 1 < len(tokens)
            and tokens[closing + 1].value == "{"
            and index > 0
            and tokens[index - 1].value in ("{", ",", "get", "set", "async")
        ):
            return True
    return False


def _is_js_shorthand(tokens, index):
    return (
        index > 0
        and index + 1 < len(tokens)
        and tokens[index - 1].value in ("{", ",")
        and tokens[index + 1].value in ("}", ",")
    )


def _is_js_write_reference(tokens, index):
    assignment_operators = {
        "=", "+=", "-=", "*=", "/=", "%=", "**=", "<<=", ">>=",
        ">>>=", "&=", "|=", "^=", "&&=", "||=", "??=",
    }
    return (
        index > 0
        and tokens[index - 1].value in ("++", "--", "break", "continue", "delete")
    ) or (
        index + 1 < len(tokens)
        and tokens[index + 1].value in assignment_operators | {"++", "--"}
    )


def _is_js_destructuring_assignment(tokens, index):
    for opening in range(index - 1, -1, -1):
        if tokens[opening].value not in ("[", "{"):
            continue
        closing = _matching_close(tokens, opening)
        if closing is None or closing < index:
            continue
        if closing + 1 < len(tokens) and tokens[closing + 1].value in {
            "=", "+=", "-=", "*=", "/=", "%=", "**=", "<<=", ">>=",
            ">>>=", "&=", "|=", "^=",
        }:
            return True
        if tokens[opening].value == "{":
            break
    return False


def _rename_dom_value(value, mode, mapping):
    if mode == "selector":
        return _SELECTOR_RE.sub(
            lambda match: (
                "#" + mapping.get(match.group(1), match.group(1))
                if match.group(1)
                else "." + mapping.get(match.group(2), match.group(2))
            ),
            value,
        )
    if mode in ("classes", "class"):
        separator = " " if mode == "classes" else ""
        names = value.split() if mode == "classes" else [value]
        return separator.join(mapping.get(name, name) for name in names)
    return mapping.get(value, value)
