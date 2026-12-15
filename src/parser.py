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

from css_lexer import CssLexer

lexer = CssLexer()

text = """
@media screen and (max-width: 768px) {
    #container {
        width: 100%;
        background: rgb(255, 0, 0);
        margin: 10px 2rem;
    }
}
"""

tokens = lexer.tokenize(text)

for token in tokens:
    print(token)