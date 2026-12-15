import os
from enum import Enum
import re

from js_lexer import *

lex = JsLexer()

    
text = """const x <= 123; // asd
/* asdasdasd
*/
const y = "12";"""

tokens = lex.tokenize(text)

for tok in tokens:
    print(tok)
