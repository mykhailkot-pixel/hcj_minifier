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

from html_lexer import HTMLLexer

lexer = HTMLLexer()

text = """
<link rel="stylesheet" href="style.css">
<div id="dino">&</div>
<div id="cactus">#</div>
<script src="script.js"></script>
"""

tokens = lexer.tokenize(text)

for token in tokens:
    print(token)