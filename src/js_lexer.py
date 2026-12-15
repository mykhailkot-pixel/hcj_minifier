from enum import Enum
import re
import json
from pathlib import Path

class JsTokenType(Enum):
    KEYWORD     = 1
    IDENTIFIER  = 2
    NUMBER      = 3
    STRING      = 4
    OPERATOR    = 5
    PUNCTUATOR  = 6
    COMMENT     = 7

class JsToken:
    def __init__(self, tokenType: JsTokenType, val: str):
        self.type: JsTokenType = tokenType
        self.value: str = val
        
    def __str__(self):
        return f"""{self.type.name}: \t{self.value}"""

class JsLexer:
    def __init__(self):
        # Fixed assets path
        assets_path = Path(__file__).parent.parent / "assets" / "js_lexer.json"

        with open(assets_path, encoding="utf-8") as file:
            jsonAssets = json.load(file)
            # Creates pattern for tokenization to words
            self.pattern = "|".join(
                jsonAssets["pattern"] +
                [re.escape(op) for op in jsonAssets["operators"]]
            )
            self.keywords = jsonAssets["keywords"]
            self.operators = jsonAssets["operators"]
            self.punctuators = jsonAssets["punctuators"]
            
    def tokenize(self, text: str) -> list[JsToken]:
        print(repr(self.pattern))
        print(self.pattern[270:315])
        print(" " * (294 - 270) + "^")
        worded = re.findall(self.pattern, text)
        tokens = []
        for tok in worded:
            tokens.append(self._determine_token(tok))
        
        return tokens
            
    def _determine_token(self, tok: str) -> JsToken:
        if tok in self.keywords:
            return JsToken(JsTokenType.KEYWORD, tok)
        elif tok.isdigit():
            return JsToken(JsTokenType.NUMBER, tok)
        elif tok[0] in ["'", '"', '`']:
            return JsToken(JsTokenType.STRING, tok)
        elif tok.startswith("//") or tok.startswith("/*"):
            return JsToken(JsTokenType.COMMENT, tok)
        elif tok in self.operators:
            return JsToken(JsTokenType.OPERATOR, tok)
        elif tok in self.punctuators or tok == "...":
            return JsToken(JsTokenType.PUNCTUATOR, tok)
        else:
            return JsToken(JsTokenType.IDENTIFIER, tok)
