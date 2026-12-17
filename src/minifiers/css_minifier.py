import colorsys
from decimal import Decimal
from fractions import Fraction
import re

from ..lexers.css_lexer import CssLexer, CssToken, CssTokenType


_GROUP_AT_RULES = {
    "@container",
    "@document",
    "@keyframes",
    "@media",
    "@scope",
    "@starting-style",
    "@supports",
    "@-moz-document",
    "@-webkit-keyframes",
}
_EMPTY_AT_RULES = {"@container", "@media", "@supports"}
_MATH_FUNCTIONS = {"attr", "calc", "clamp", "env", "max", "min", "var"}
_LENGTH_UNITS = {
    "cap", "ch", "cm", "em", "ex", "ic", "in", "lh", "lvh", "lvw", "lvmin",
    "lvmax", "mm", "pc", "pt", "px", "q", "rem", "rlh", "svh", "svw", "svmin",
    "svmax", "vh", "vi", "vb", "vmax", "vmin", "vw", "dvh", "dvw", "dvi",
    "dvb", "dvmin", "dvmax",
}
_QUAD_PROPERTIES = {
    "border-color", "border-style", "border-width", "gap", "inset", "margin",
    "padding",
}
_COLOR_PROPERTIES = {
    "accent-color", "background", "background-color", "border", "border-color",
    "border-bottom", "border-bottom-color", "border-left", "border-left-color",
    "border-right", "border-right-color", "border-top", "border-top-color",
    "caret-color", "color", "column-rule", "column-rule-color", "fill",
    "flood-color", "outline", "outline-color", "stop-color", "stroke",
    "text-decoration-color",
}
_COLOR_NAMES = {
    "black": (0, 0, 0),
    "silver": (192, 192, 192),
    "gray": (128, 128, 128),
    "white": (255, 255, 255),
    "maroon": (128, 0, 0),
    "red": (255, 0, 0),
    "purple": (128, 0, 128),
    "fuchsia": (255, 0, 255),
    "green": (0, 128, 0),
    "lime": (0, 255, 0),
    "olive": (128, 128, 0),
    "yellow": (255, 255, 0),
    "navy": (0, 0, 128),
    "blue": (0, 0, 255),
    "teal": (0, 128, 128),
    "aqua": (0, 255, 255),
    "orange": (255, 165, 0),
    "rebeccapurple": (102, 51, 153),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "grey": (128, 128, 128),
}
_NUMBER_PATTERN = re.compile(
    r"(?P<number>[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"(?P<unit>[a-zA-Z]+|%)?\Z"
)


def _significant_indices(tokens, start, end):
    return [
        index for index in range(start, end)
        if tokens[index].type != CssTokenType.COMMENT
    ]


def _is_custom_property_prelude(tokens, start, end):
    indices = _significant_indices(tokens, start, end)
    return (
        len(indices) >= 2
        and tokens[indices[0]].type == CssTokenType.IDENT
        and tokens[indices[0]].value.startswith("--")
        and tokens[indices[1]].type == CssTokenType.COLON
    )


def _matching_brace(tokens, opening, end):
    depth = 1
    parentheses = 0
    brackets = 0
    for index in range(opening + 1, end):
        token_type = tokens[index].type
        if token_type == CssTokenType.FUNCTION or token_type == CssTokenType.OPEN_PAREN:
            parentheses += 1
        elif token_type == CssTokenType.CLOSE_PAREN:
            parentheses = max(0, parentheses - 1)
        elif token_type == CssTokenType.OPEN_SQUARE:
            brackets += 1
        elif token_type == CssTokenType.CLOSE_SQUARE:
            brackets = max(0, brackets - 1)
        elif parentheses == 0 and brackets == 0:
            if token_type == CssTokenType.OPEN_CURLY:
                depth += 1
            elif token_type == CssTokenType.CLOSE_CURLY:
                depth -= 1
                if depth == 0:
                    return index
    return None


def _parse_declaration(tokens, start, end, semicolon, block_id):
    indices = _significant_indices(tokens, start, end)
    if (
        len(indices) < 2
        or tokens[indices[0]].type != CssTokenType.IDENT
        or tokens[indices[1]].type != CssTokenType.COLON
    ):
        return None

    value_indices = indices[2:]
    important = (
        len(value_indices) >= 2
        and tokens[value_indices[-2]].type == CssTokenType.DELIM
        and tokens[value_indices[-2]].value == "!"
        and tokens[value_indices[-1]].type == CssTokenType.IDENT
        and tokens[value_indices[-1]].value.lower() == "important"
    )
    if important:
        value_indices = value_indices[:-2]

    last_index = semicolon if semicolon is not None else (
        indices[-1] if indices else start
    )
    return {
        "block": block_id,
        "property": tokens[indices[0]].value.lower(),
        "property_index": indices[0],
        "colon_index": indices[1],
        "value_indices": value_indices,
        "value_tokens": [tokens[index] for index in value_indices],
        "important": important,
        "semicolon": semicolon,
        "last_index": last_index,
        "start": start,
        "end": end,
    }


def _parse_stylesheet(tokens):
    declarations = []
    blocks = []
    block_declarations = {}
    next_block_id = 0

    def walk(start, end, kind, block_id=None):
        nonlocal next_block_id
        segment_start = start
        index = start
        parentheses = 0
        brackets = 0

        while index < end:
            token_type = tokens[index].type
            if token_type == CssTokenType.FUNCTION or token_type == CssTokenType.OPEN_PAREN:
                parentheses += 1
            elif token_type == CssTokenType.CLOSE_PAREN:
                parentheses = max(0, parentheses - 1)
            elif token_type == CssTokenType.OPEN_SQUARE:
                brackets += 1
            elif token_type == CssTokenType.CLOSE_SQUARE:
                brackets = max(0, brackets - 1)

            if parentheses == 0 and brackets == 0:
                if token_type == CssTokenType.SEMICOLON:
                    if kind == "declarations":
                        declaration = _parse_declaration(
                            tokens, segment_start, index, index, block_id
                        )
                        if declaration:
                            declarations.append(declaration)
                            block_declarations[block_id].append(declaration)
                    segment_start = index + 1
                elif token_type == CssTokenType.OPEN_CURLY:
                    if kind == "declarations" and _is_custom_property_prelude(
                        tokens, segment_start, index
                    ):
                        close = _matching_brace(tokens, index, end)
                        if close is None:
                            return
                        index = close + 1
                        continue

                    if kind == "declarations":
                        declaration = _parse_declaration(
                            tokens, segment_start, index, None, block_id
                        )
                        if declaration:
                            declarations.append(declaration)
                            block_declarations[block_id].append(declaration)

                    close = _matching_brace(tokens, index, end)
                    if close is None:
                        return
                    prelude_indices = _significant_indices(tokens, segment_start, index)
                    first = tokens[prelude_indices[0]] if prelude_indices else None
                    at_rule = (
                        first.value.lower()
                        if first and first.type == CssTokenType.AT_KEYWORD
                        else None
                    )
                    child_kind = (
                        "rules" if at_rule in _GROUP_AT_RULES else "declarations"
                    )
                    child_id = next_block_id
                    next_block_id += 1
                    block_declarations[child_id] = []
                    blocks.append({
                        "id": child_id,
                        "open": index,
                        "close": close,
                        "prelude_start": segment_start,
                        "prelude_end": index,
                        "at_rule": at_rule,
                    })
                    walk(index + 1, close, child_kind, child_id)
                    segment_start = close + 1
                    index = close + 1
                    parentheses = 0
                    brackets = 0
                    continue
                elif token_type == CssTokenType.CLOSE_CURLY:
                    break

            index += 1

        if kind == "declarations":
            declaration = _parse_declaration(
                tokens, segment_start, end, None, block_id
            )
            if declaration:
                declarations.append(declaration)
                block_declarations[block_id].append(declaration)

    walk(0, len(tokens), "rules")
    return declarations, blocks, block_declarations


def _can_remove_earlier(earlier, later):
    if earlier["important"] and not later["important"]:
        return False
    return not any(
        token.value.lower().startswith(("-webkit-", "-moz-", "-ms-", "-o-"))
        for token in earlier["value_tokens"] + later["value_tokens"]
    )


def _declaration_removal_edit(tokens, declaration):
    first = tokens[declaration["property_index"]]
    last = tokens[declaration["last_index"]]
    if any(
        token.type == CssTokenType.COMMENT
        for token in tokens[declaration["start"]:declaration["last_index"] + 1]
    ):
        return None
    return first.start, last.end, ""


def _shorten_hex(value):
    if not value.startswith("#"):
        return value
    digits = value[1:]
    if len(digits) not in (6, 8) or not re.fullmatch(r"[0-9a-fA-F]+", digits):
        return value
    pairs = [digits[index:index + 2] for index in range(0, len(digits), 2)]
    if all(pair[0].lower() == pair[1].lower() for pair in pairs):
        return "#" + "".join(pair[0] for pair in pairs)
    return value


def _minify_numeric(value, remove_zero_unit=True):
    match = _NUMBER_PATTERN.fullmatch(value)
    if not match:
        return value
    number = match.group("number")
    unit = match.group("unit") or ""
    exponent_position = max(number.find("e"), number.find("E"))
    if exponent_position >= 0:
        mantissa = number[:exponent_position]
        exponent = number[exponent_position:]
    else:
        mantissa = number
        exponent = ""

    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    if mantissa in ("", "+", "-"):
        mantissa += "0"
    if mantissa.startswith("0."):
        mantissa = mantissa[1:]
    elif mantissa.startswith("-0."):
        mantissa = "-." + mantissa[3:]
    elif mantissa.startswith("+0."):
        mantissa = "+." + mantissa[3:]

    normalized = mantissa + exponent
    if (
        remove_zero_unit
        and unit.lower() in _LENGTH_UNITS
        and Decimal(number) == 0
    ):
        return "0"
    return normalized + unit


def _shortest_rgb_color(red, green, blue):
    candidates = [
        name for name, channels in _COLOR_NAMES.items()
        if channels == (red, green, blue)
    ]
    digits = f"{red:02x}{green:02x}{blue:02x}"
    full_hex = "#" + digits
    candidates.append(full_hex)
    if all(digits[index] == digits[index + 1] for index in (0, 2, 4)):
        candidates.append("#" + digits[0] + digits[2] + digits[4])
    return min(candidates, key=len)


def _shortest_rgba_color(red, green, blue, alpha):
    alpha_8 = alpha * 255
    alpha_4 = alpha * 15
    if alpha_4.denominator == 1 and all(
        channel % 17 == 0 for channel in (red, green, blue)
    ):
        return "#" + "".join(
            format(channel // 17, "x") for channel in (red, green, blue)
        ) + format(int(alpha_4), "x")
    if alpha_8.denominator != 1:
        return None

    digits = f"{red:02x}{green:02x}{blue:02x}{int(alpha_8):02x}"
    if all(digits[index] == digits[index + 1] for index in (0, 2, 4, 6)):
        return "#" + "".join(digits[index] for index in (0, 2, 4, 6))
    return "#" + digits


def _fraction_from_token(token):
    value = token.value
    if token.type == CssTokenType.PERCENTAGE:
        return Fraction(Decimal(value[:-1])) / 100
    if token.type == CssTokenType.NUMBER:
        return Fraction(Decimal(value))
    return None


def _rgb_channel(token):
    if token.type == CssTokenType.NUMBER:
        value = Fraction(Decimal(token.value))
    elif token.type == CssTokenType.PERCENTAGE:
        value = Fraction(Decimal(token.value[:-1])) * 255 / 100
    else:
        return None
    if value.denominator != 1 or not 0 <= value <= 255:
        return None
    return int(value)


def _split_function_arguments(tokens, start, close):
    arguments = []
    argument_start = start
    depth = 0
    for index in range(start, close):
        token_type = tokens[index].type
        if token_type == CssTokenType.FUNCTION or token_type == CssTokenType.OPEN_PAREN:
            depth += 1
        elif token_type == CssTokenType.CLOSE_PAREN:
            depth -= 1
        elif token_type == CssTokenType.COMMA and depth == 0:
            arguments.append(tokens[argument_start:index])
            argument_start = index + 1
    arguments.append(tokens[argument_start:close])
    return arguments


def _color_function_value(tokens, index, end):
    token = tokens[index]
    name = token.value[:-1].lower()
    if name not in {"rgb", "rgba", "hsl", "hsla"}:
        return None, index

    depth = 1
    close = None
    for candidate in range(index + 1, end):
        token_type = tokens[candidate].type
        if token_type == CssTokenType.FUNCTION or token_type == CssTokenType.OPEN_PAREN:
            depth += 1
        elif token_type == CssTokenType.CLOSE_PAREN:
            depth -= 1
            if depth == 0:
                close = candidate
                break
    if close is None:
        return None, index

    arguments = _split_function_arguments(tokens, index + 1, close)
    if any(
        len(argument) != 1 or argument[0].type == CssTokenType.COMMENT
        for argument in arguments
    ):
        return None, close
    values = [argument[0] for argument in arguments]

    alpha = None
    is_alpha = name in {"rgba", "hsla"}
    expected = 4 if is_alpha else 3
    if len(values) != expected:
        return None, close
    if is_alpha:
        alpha = _fraction_from_token(values[-1])
        if alpha is None or not 0 <= alpha <= 1:
            return None, close
        values = values[:-1]

    if name.startswith("rgb"):
        channels = [_rgb_channel(value) for value in values]
        if any(channel is None for channel in channels):
            return None, close
        red, green, blue = channels
    else:
        hue_token, saturation_token, lightness_token = values
        if hue_token.type == CssTokenType.NUMBER:
            hue = float(Decimal(hue_token.value)) % 360
        elif hue_token.type == CssTokenType.DIMENSION and hue_token.value.lower().endswith("deg"):
            hue = float(Decimal(hue_token.value[:-3])) % 360
        else:
            return None, close
        if (
            saturation_token.type != CssTokenType.PERCENTAGE
            or lightness_token.type != CssTokenType.PERCENTAGE
        ):
            return None, close
        saturation = float(Decimal(saturation_token.value[:-1])) / 100
        lightness = float(Decimal(lightness_token.value[:-1])) / 100
        if not 0 <= saturation <= 1 or not 0 <= lightness <= 1:
            return None, close
        rgb = colorsys.hls_to_rgb(hue / 360, lightness, saturation)
        rounded = [round(channel * 255) for channel in rgb]
        if any(abs(channel * 255 - value) > 1e-8 for channel, value in zip(rgb, rounded)):
            return None, close
        red, green, blue = rounded

    if alpha is None or alpha == 1:
        replacement = _shortest_rgb_color(red, green, blue)
    else:
        replacement = _shortest_rgba_color(red, green, blue, alpha)
        if replacement is None:
            return None, close
    original = "".join(item.value for item in tokens[index:close + 1])
    if len(replacement) >= len(original):
        return None, close
    return replacement, close


def _shorten_declaration_value(source, tokens, declaration):
    property_name = declaration["property"]
    if property_name.startswith("--") or not declaration["value_indices"]:
        return []

    first_index = declaration["value_indices"][0]
    last_index = declaration["value_indices"][-1]
    if any(
        tokens[index].type == CssTokenType.COMMENT
        for index in range(first_index, last_index + 1)
    ):
        return []

    value_indices = declaration["value_indices"]
    core_indices = value_indices

    if property_name in _QUAD_PROPERTIES:
        words = []
        current = []
        for index in core_indices:
            if current and source[tokens[current[-1]].end:tokens[index].start].isspace():
                words.append(current)
                current = []
            current.append(index)
        if current:
            words.append(current)
        max_words = 2 if property_name == "gap" else 4
        if 2 <= len(words) <= max_words and all(len(word) == 1 for word in words):
            normalized = [
                _minify_single_token(tokens[word[0]], property_name)
                for word in words
            ]
            shortened = normalized
            if len(normalized) == 4:
                if len(set(normalized)) == 1:
                    shortened = normalized[:1]
                elif normalized[0] == normalized[2] and normalized[1] == normalized[3]:
                    shortened = normalized[:2]
                elif normalized[1] == normalized[3]:
                    shortened = normalized[:3]
            elif len(normalized) == 3 and normalized[0] == normalized[2]:
                shortened = normalized[:1] if normalized[0] == normalized[1] else normalized[:2]
            elif len(normalized) == 2 and normalized[0] == normalized[1]:
                shortened = normalized[:1]
            if len(shortened) < len(normalized):
                first = tokens[first_index].start
                last = tokens[last_index].end
                return [(first, last, " ".join(shortened))]

    edits = []
    index = first_index
    end = last_index + 1
    function_stack = []
    while index < end:
        token = tokens[index]
        token_type = token.type
        if token_type == CssTokenType.FUNCTION:
            replacement, close = _color_function_value(tokens, index, end)
            if (
                replacement is not None
                and not function_stack
                and property_name in _COLOR_PROPERTIES
            ):
                edits.append((token.start, tokens[close].end, replacement))
                index = close + 1
                continue
            function_stack.append(token.value[:-1].lower())
        elif token_type == CssTokenType.OPEN_PAREN:
            function_stack.append("")
        elif token_type == CssTokenType.CLOSE_PAREN:
            if function_stack:
                function_stack.pop()
        elif token_type in (
            CssTokenType.NUMBER,
            CssTokenType.PERCENTAGE,
            CssTokenType.DIMENSION,
        ):
            remove_zero_unit = not any(name in _MATH_FUNCTIONS for name in function_stack)
            replacement = _minify_numeric(token.value, remove_zero_unit)
            if replacement != token.value:
                edits.append((token.start, token.end, replacement))
        elif token_type == CssTokenType.HASH and not any(
            name == "url" for name in function_stack
        ):
            replacement = _shorten_hex(token.value)
            if replacement != token.value:
                edits.append((token.start, token.end, replacement))
        elif (
            token_type == CssTokenType.IDENT
            and property_name in _COLOR_PROPERTIES
            and not function_stack
        ):
            channels = _COLOR_NAMES.get(token.value.lower())
            if channels:
                replacement = _shortest_rgb_color(*channels)
                if len(replacement) < len(token.value):
                    edits.append((token.start, token.end, replacement))
        index += 1
    return edits


def _minify_single_token(token: CssToken, property_name):
    value = token.value
    if token.type in (
        CssTokenType.NUMBER,
        CssTokenType.PERCENTAGE,
        CssTokenType.DIMENSION,
    ):
        return _minify_numeric(value)
    if token.type == CssTokenType.HASH:
        return _shorten_hex(value)
    if token.type == CssTokenType.IDENT and property_name in _COLOR_PROPERTIES:
        channels = _COLOR_NAMES.get(value.lower())
        if channels:
            return _shortest_rgb_color(*channels)
    return value


def _remove_default_timing_function(source, tokens, declaration):
    if declaration["property"] not in {"animation", "transition"}:
        return []

    indices = declaration["value_indices"]
    segments = []
    start = 0
    depth = 0
    for offset, index in enumerate(indices):
        token_type = tokens[index].type
        if token_type in (CssTokenType.FUNCTION, CssTokenType.OPEN_PAREN):
            depth += 1
        elif token_type == CssTokenType.CLOSE_PAREN:
            depth = max(0, depth - 1)
        elif token_type == CssTokenType.COMMA and depth == 0:
            segments.append(indices[start:offset])
            start = offset + 1
    segments.append(indices[start:])

    edits = []
    for segment in segments:
        ease_indices = [
            offset for offset, index in enumerate(segment)
            if tokens[index].type == CssTokenType.IDENT
            and tokens[index].value.lower() == "ease"
        ]
        if len(ease_indices) != 1 or len(segment) <= 1:
            continue
        offset = ease_indices[0]
        token = tokens[segment[offset]]
        if offset + 1 < len(segment):
            end = tokens[segment[offset + 1]].start
            edits.append((token.start, end, ""))
        elif offset:
            start = tokens[segment[offset - 1]].end
            edits.append((start, token.end, ""))
    return edits


def _optimize_css(source, lexer):
    tokens = lexer.tokenize(source)
    if not tokens:
        return source
    declarations, blocks, block_declarations = _parse_stylesheet(tokens)
    removed = set()
    edits = []

    for declaration in declarations:
        property_token = tokens[declaration["property_index"]]
        colon_token = tokens[declaration["colon_index"]]
        before_colon = source[property_token.end:colon_token.start]
        if before_colon and not before_colon.strip():
            edits.append((property_token.end, colon_token.start, ""))
        if declaration["property"].startswith("--") or not declaration["value_indices"]:
            continue
        first_value = tokens[declaration["value_indices"][0]]
        after_colon = source[colon_token.end:first_value.start]
        if after_colon and not after_colon.strip():
            edits.append((colon_token.end, first_value.start, ""))

    for grouped in block_declarations.values():
        for index, earlier in enumerate(grouped):
            if id(earlier) in removed:
                continue
            for later in grouped[index + 1:]:
                if (
                    earlier["property"] == later["property"]
                    and _can_remove_earlier(earlier, later)
                ):
                    edit = _declaration_removal_edit(tokens, earlier)
                    if edit:
                        edits.append(edit)
                        removed.add(id(earlier))
                    break

    for declaration in declarations:
        if id(declaration) not in removed:
            edits.extend(
                _remove_default_timing_function(source, tokens, declaration)
            )
            edits.extend(_shorten_declaration_value(source, tokens, declaration))

    for block in blocks:
        body = tokens[block["open"] + 1:block["close"]]
        has_license_comment = any(
            token.type == CssTokenType.COMMENT and token.value.startswith("/*!")
            for token in body
        )
        meaningful = [
            token for token in body
            if token.type not in (CssTokenType.COMMENT, CssTokenType.SEMICOLON)
        ]
        removable = (
            not meaningful
            and not has_license_comment
            and (
                block["at_rule"] is None
                or block["at_rule"] in _EMPTY_AT_RULES
            )
        )
        prelude = _significant_indices(
            tokens, block["prelude_start"], block["prelude_end"]
        )
        if removable and prelude:
            edits.append((
                tokens[prelude[0]].start,
                tokens[block["close"]].end,
                "",
            ))

    for start, end, replacement in sorted(edits, key=lambda edit: edit[0], reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def minify_css_values(source, lexer):
    return _optimize_css(source, lexer)


def _tokens_match(left, right):
    return len(left) == len(right) == 2 and all(
        actual.type == expected.type and actual.value == expected.value
        for actual, expected in zip(left, right)
    )


def _needs_separator(lexer: CssLexer, previous: CssToken, current: CssToken):
    return not _tokens_match(
        lexer.tokenize(previous.value + current.value),
        [previous, current],
    )


def _space_is_optional(previous: CssToken, current: CssToken):
    optional_types = {
        CssTokenType.COMMA,
        CssTokenType.SEMICOLON,
        CssTokenType.OPEN_CURLY,
        CssTokenType.CLOSE_CURLY,
    }
    return previous.type in optional_types or current.type in optional_types


def minify_css(source: str, lexer: CssLexer):
    source = minify_css_values(source, lexer)
    tokens = lexer.tokenize(source)
    output = []
    previous = None
    cursor = 0
    pending_space = False

    for index, token in enumerate(tokens):
        gap = source[cursor:token.start]
        pending_space = pending_space or bool(gap)
        cursor = token.end

        if (
            token.type == CssTokenType.SEMICOLON
            and index + 1 < len(tokens)
            and tokens[index + 1].type == CssTokenType.CLOSE_CURLY
        ):
            continue

        if token.type == CssTokenType.COMMENT:
            if token.value.startswith("/*!"):
                output.append(token.value)
                previous = None
            continue

        if previous is not None:
            if _needs_separator(lexer, previous, token):
                output.append(" ")
            elif pending_space and not _space_is_optional(previous, token):
                output.append(" ")
        output.append(token.value)
        previous = token
        pending_space = False

    return "".join(output)
