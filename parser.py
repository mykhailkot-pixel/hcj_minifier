import os
from enum import Enum
import re

class JsTokenType(Enum):
    KEYWORD     = 1
    IDENTIFIER  = 2
    NUMBER      = 3
    STRING      = 4
    OPERATOR    = 5
    PUNCTUATOR  = 6
    COMMENT     = 7
    WHITESPACE  = 8

class JsToken:
    def __init__(self, tokenType: JsTokenType, val: str):
        self.type: JsTokenType = tokenType
        self.value: str = val
        
    def __str__(self):
        return f"""{self.type.name}: \t{self.value}"""

class JsLexer:
    pattern = r'//[^\r\n]*|/\*[\s\S]*?\*/|"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\])*\'|`(?:\\[\s\S]|[^`\\])*`|0[xX][\da-fA-F](?:_?[\da-fA-F])*n?|0[bB][01](?:_?[01])*n?|0[oO][0-7](?:_?[0-7])*n?|\d(?:_?\d)*n|(?:\d(?:_?\d)*(?:\.(?:\d(?:_?\d)*)?)?|\.\d(?:_?\d)*)(?:[eE][+-]?\d(?:_?\d)*)?|===|!==|>>>=|>>>|<<=|>>=|\*\*=|&&=|\|\|=|\?\?=|\.\.\.|=>|==|!=|<=|>=|\+\+|--|&&|\|\||\?\?|\?\.|\*\*|<<|>>|\+=|-=|\*=|/=|%=|&=|\|=|\^=|[a-zA-Z_$][a-zA-Z0-9_$]*|[+\-*/%=<>!&|^~?:;,.()[\]{}#]'
    keywords = [
        "await", "break", "case", "catch", "class",
        "const", "continue", "debugger", "default", "delete",
        "do", "else", "enum", "export", "extends",
        "false", "finally", "for", "function", "if",
        "import", "in", "instanceof", "new", "null",
        "return", "super", "switch", "this", "throw",
        "true", "try", "typeof", "var", "void",
        "while", "with", "yield",
        "as", "async", "from", "get", "meta",
        "of", "set", "target",
        "implements", "interface", "package",
        "private", "protected", "public", "static"
    ]
    operators = [
            "=", "==", "===", "!=", "!==",
            "<", ">", "<=", ">=",
            "=>", "++", "--",
            "+", "-", "*", "/", "%",
            "**", "&&", "||", "!",
            "&", "|", "^", "~",
            "<<", ">>", ">>>",
            "+=", "-=", "*=", "/=", "%=",
            "**=", "&=", "|=", "^=",
            "<<=", ">>=", ">>>=",
            "&&=", "||=", "??=",
            "??", "?."
        ]
    punctuators = [
            "(", ")", "{", "}", "[", "]",
            ";", ",", ".", ":", "?"
        ]
    
    def tokenize(self, text: str) -> list[JsToken]:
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
        


ref = "index.html"
textS = "data:text/html,"


lex = JsLexer()

with open(ref, "r", encoding="utf-8") as f:
    lex.tokenize(f.read())
    
text = """const x <= 123; // asd
/* asdasdasd
*/
const y = "12";"""

tokens = lex.tokenize(text)

for tok in tokens:
    print(tok)
    
pattern = r'//[^\r\n]*|/\*[\s\S]*?\*/|"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\])*\'|`(?:\\[\s\S]|[^`\\])*`|0[xX][\da-fA-F](?:_?[\da-fA-F])*n?|0[bB][01](?:_?[01])*n?|0[oO][0-7](?:_?[0-7])*n?|\d(?:_?\d)*n|(?:\d(?:_?\d)*(?:\.(?:\d(?:_?\d)*)?)?|\.\d(?:_?\d)*)(?:[eE][+-]?\d(?:_?\d)*)?|===|!==|>>>=|>>>|<<=|>>=|\*\*=|&&=|\|\|=|\?\?=|\.\.\.|=>|==|!=|<=|>=|\+\+|--|&&|\|\||\?\?|\?\.|\*\*|<<|>>|\+=|-=|\*=|/=|%=|&=|\|=|\^=|[a-zA-Z_$][a-zA-Z0-9_$]*|[+\-*/%=<>!&|^~?:;,.()[\]{}#]' 
print(re.findall(pattern, text))