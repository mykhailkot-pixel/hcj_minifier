from enum import Enum
import re
import json
from pathlib import Path


class CssTokenType(Enum):
    IDENT = 1
    AT_KEYWORD = 2
    HASH = 3
    STRING = 4
    NUMBER = 5
    PERCENTAGE = 6
    DIMENSION = 7
    FUNCTION = 8
    COMMENT = 9
    CDO = 10
    CDC = 11
    INCLUDE_MATCH = 12
    DASH_MATCH = 13
    PREFIX_MATCH = 14
    SUFFIX_MATCH = 15
    SUBSTRING_MATCH = 16
    COLUMN = 17
    COLON = 18
    SEMICOLON = 19
    COMMA = 20
    OPEN_CURLY = 21
    CLOSE_CURLY = 22
    OPEN_SQUARE = 23
    CLOSE_SQUARE = 24
    OPEN_PAREN = 25
    CLOSE_PAREN = 26
    DELIM = 27


class CssToken:
    def __init__(self, tokenType: CssTokenType, val: str, start: int = -1, end: int = -1):
        self.type: CssTokenType = tokenType
        self.value: str = val
        self.start = start
        self.end = end

    def __str__(self):
        return f"{self.type.name}: \t{self.value}"


class CssLexer:
    def __init__(self):
        assets_path = Path(__file__).resolve().parents[2] / "assets" / "css_lexer.json"

        with open(assets_path, encoding="utf-8") as file:
            jsonAssets = json.load(file)

        self.patterns = [
            (CssTokenType[item["type"]], re.compile(item["regex"]))
            for item in jsonAssets["patterns"]
        ]

    def tokenize(self, text: str) -> list[CssToken]:
        tokens = []
        position = 0

        while position < len(text):
            if text[position].isspace():
                position += 1
                continue

            for tokenType, pattern in self.patterns:
                match = pattern.match(text, position)

                if match:
                    tokens.append(CssToken(tokenType, match.group(), position, match.end()))
                    position = match.end()
                    break
            else:
                # Any character not covered by the patterns
                tokens.append(CssToken(CssTokenType.DELIM, text[position], position, position + 1))
                position += 1

        return tokens