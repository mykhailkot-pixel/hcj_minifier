from enum import Enum
import re
import json
from pathlib import Path

class JsTokenType(Enum):
    KEYWORD = 1
    IDENTIFIER = 2
    NUMBER = 3
    STRING = 4
    TEMPLATE = 5
    OPERATOR = 6
    PUNCTUATOR = 7
    COMMENT = 8
    WHITESPACE = 9
    DELIM = 10

class JsToken:
    def __init__(self, tokenType: JsTokenType, val: str, start: int = -1, end: int = -1):
        self.type: JsTokenType = tokenType
        self.value: str = val
        self.start = start
        self.end = end

    def __str__(self):
        return f"{self.type.name}: \t{self.value}"

class JsLexer:
    def __init__(self):
        assets_path = Path(__file__).resolve().parents[2] / "assets" / "js_lexer.json"

        with open(assets_path, encoding="utf-8") as file:
            jsonAssets = json.load(file)

            self.keywords = set(jsonAssets["keywords"])

            self.patterns = [
                (JsTokenType[item["type"]], re.compile(item["regex"]))
                    for item in jsonAssets["patterns"]
                ]

    def tokenize(self, text: str) -> list[JsToken]:
        tokens = []
        position = 0

        while position < len(text):
            for tokenType, pattern in self.patterns:
                match = pattern.match(text, position)

                if not match:
                    continue

                value = match.group()
                if tokenType == JsTokenType.IDENTIFIER:
                    if value in self.keywords:
                        tokenType = JsTokenType.KEYWORD

                if tokenType != JsTokenType.WHITESPACE:
                    tokens.append(JsToken(tokenType, value, position, match.end()))
                position = match.end()
                break
            else:
                tokens.append(JsToken(JsTokenType.DELIM, text[position], position, position + 1))
                position += 1

        return tokens