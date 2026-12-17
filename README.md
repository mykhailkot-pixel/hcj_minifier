# HCJ Minimizer

Bundles local CSS and JavaScript into an HTML file, minifying them along the way. Remote resources stay external.

## Usage

```text
python hcjm.py input.html [output.html]
```

By default, the output is written beside the input as `input.min.html`.

Options:

- `--multiline`: format the bundled HTML across multiple lines.
- `--dataurl`: write a gzip-compressed Base64 `data:text/html` URL. The page decompresses itself in browsers supporting `DecompressionStream`.
