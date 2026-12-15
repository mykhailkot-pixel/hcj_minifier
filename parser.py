import os
from enum import Enum
import re

from js_lexer import *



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