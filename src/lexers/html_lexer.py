from enum import Enum
import json
import re
from pathlib import Path


class HTMLTokenType(Enum):
    COMMENT = 1
    DOCTYPE = 2
    DECLARATION = 3
    PROCESSING_INSTRUCTION = 4
    TAG_OPEN = 5
    END_TAG_OPEN = 6
    TAG_NAME = 7
    ATTRIBUTE_NAME = 8
    EQUALS = 9
    STRING = 10
    ATTRIBUTE_VALUE = 11
    SELF_CLOSING_TAG_END = 12
    TAG_END = 13
    TEXT = 14
    DELIM = 15


class HTMLToken:
    def __init__(self, tokenType: HTMLTokenType, val: str):
        self.type: HTMLTokenType = tokenType
        self.value: str = val

    def __str__(self):
        return f"{self.type.name}: \t{self.value}"


class HTMLLexer:
    def __init__(self):
        assets_path = Path(__file__).resolve().parents[2] / "assets" / "html_lexer.json"

        with open(assets_path, encoding="utf-8") as file:
            jsonAssets = json.load(file)

        self.data_patterns = [
            (HTMLTokenType[item["type"]], re.compile(item["regex"]))
            for item in jsonAssets["data_patterns"]
        ]
        self.tag_patterns = [
            (item["type"], re.compile(item["regex"]))
            for item in jsonAssets["tag_patterns"]
        ]

    def tokenize(self, text: str) -> list[HTMLToken]:
        tokens = []
        position = 0
        in_tag = False
        expect_tag_name = False
        expect_attribute_value = False
        is_end_tag = False
        tag_name = ""
        raw_text_tag = None

        while position < len(text):
            if raw_text_tag:
                closing_tag = re.compile(
                    rf"</\s*{re.escape(raw_text_tag)}\s*>",
                    re.IGNORECASE,
                )
                match = closing_tag.search(text, position)
                end = match.start() if match else len(text)
                if end > position:
                    tokens.append(HTMLToken(HTMLTokenType.TEXT, text[position:end]))
                    position = end
                    continue
                raw_text_tag = None

            patterns = self.tag_patterns if in_tag else self.data_patterns
            for pattern_type, pattern in patterns:
                match = pattern.match(text, position)
                if not match:
                    continue

                if (
                    in_tag
                    and pattern_type in ("STRING", "ATTRIBUTE_VALUE")
                    and not expect_attribute_value
                ):
                    continue

                value = match.group()
                position = match.end()

                if not in_tag:
                    token_type = pattern_type
                    tokens.append(HTMLToken(token_type, value))
                    if token_type in (HTMLTokenType.TAG_OPEN, HTMLTokenType.END_TAG_OPEN):
                        in_tag = True
                        expect_tag_name = True
                        is_end_tag = token_type == HTMLTokenType.END_TAG_OPEN
                        tag_name = ""
                    break

                if pattern_type == "WHITESPACE":
                    break
                if pattern_type == "SELF_CLOSING_TAG_END":
                    tokens.append(HTMLToken(HTMLTokenType.SELF_CLOSING_TAG_END, value))
                    in_tag = False
                    expect_tag_name = False
                    expect_attribute_value = False
                    is_end_tag = False
                    tag_name = ""
                    break
                if pattern_type == "TAG_END":
                    tokens.append(HTMLToken(HTMLTokenType.TAG_END, value))
                    if not is_end_tag and tag_name.lower() in ("script", "style"):
                        raw_text_tag = tag_name
                    in_tag = False
                    expect_tag_name = False
                    expect_attribute_value = False
                    is_end_tag = False
                    tag_name = ""
                    break
                if pattern_type == "EQUALS":
                    tokens.append(HTMLToken(HTMLTokenType.EQUALS, value))
                    expect_attribute_value = True
                    break
                if pattern_type in ("STRING", "ATTRIBUTE_VALUE") and expect_attribute_value:
                    token_type = HTMLTokenType[pattern_type]
                    tokens.append(HTMLToken(token_type, value))
                    expect_attribute_value = False
                    break
                if pattern_type == "NAME":
                    token_type = (
                        HTMLTokenType.TAG_NAME
                        if expect_tag_name
                        else HTMLTokenType.ATTRIBUTE_NAME
                    )
                    tokens.append(HTMLToken(token_type, value))
                    if expect_tag_name:
                        tag_name = value
                        expect_tag_name = False
                    expect_attribute_value = False
                    break

                tokens.append(HTMLToken(HTMLTokenType.DELIM, value))
                expect_attribute_value = False
                break
            else:
                tokens.append(HTMLToken(HTMLTokenType.DELIM, text[position]))
                position += 1
                expect_attribute_value = False

        return tokens
