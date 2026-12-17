import argparse
from base64 import b64encode
import gzip
import os
from pathlib import Path
import sys

from ..core.bundler import DependencyGraph, MissingDependency, build_bundle


_CLI_COLORS = {
    "green": "\033[32m",
    "cyan": "\033[36m",
    "blue": "\033[34m",
    "gray": "\033[90m",
}
_RESET_COLOR = "\033[0m"
_PROGRESS_WIDTH = 20


def _format_percent(value):
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _colorize(value, color, enabled):
    if not enabled:
        return value
    return f"{_CLI_COLORS[color]}{value}{_RESET_COLOR}"


def _format_bytes(value):
    return f"{value:,} B"


def _build_gzipped_dataurl(html):
    compressed_html = gzip.compress(
        html.encode("utf-8"),
        compresslevel=9,
        mtime=0,
    )
    compressed_payload = b64encode(compressed_html).decode("ascii")
    loader = (
        "<script>new Response(new Blob([Uint8Array.from(atob('"
        f"{compressed_payload}"
        "'),c=>c.charCodeAt(0))]).stream().pipeThrough("
        "new DecompressionStream('gzip'))).text().then(h=>{document.open();"
        "document.write(h);document.close()})</script>"
    )
    encoded_loader = b64encode(loader.encode("utf-8")).decode("ascii")
    return f"data:text/html;base64,{encoded_loader}", len(compressed_html)


def _progress_bar(saved_fraction, color_enabled, color="green"):
    saved_segments = round(_PROGRESS_WIDTH * max(0, min(1, saved_fraction)))
    retained_segments = _PROGRESS_WIDTH - saved_segments
    bar = _colorize("█" * retained_segments, color, color_enabled)
    return bar + _colorize("░" * saved_segments, "gray", color_enabled)


def _dataurl_bar(payload_size, dataurl_size, color_enabled):
    overhead_fraction = (
        max(0, min(1, (dataurl_size - payload_size) / dataurl_size))
        if dataurl_size else 0
    )
    overhead_segments = round(_PROGRESS_WIDTH * overhead_fraction)
    payload_segments = _PROGRESS_WIDTH - overhead_segments
    bar = _colorize("█" * payload_segments, "green", color_enabled)
    return bar + _colorize("░" * overhead_segments, "gray", color_enabled)


def _enable_unicode_stdout():
    encoding = getattr(sys.stdout, "encoding", None)
    if not encoding:
        return
    try:
        "·→█░".encode(encoding)
    except (LookupError, UnicodeEncodeError):
        reconfigure = getattr(sys.stdout, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


def print_size_report(
    html_path: Path,
    output_path: Path,
    graph: DependencyGraph,
    dependency_count: int,
    html_bundle_size=None,
    dataurl=False,
    dataurl_gzip_size=None,
):
    _enable_unicode_stdout()
    color_enabled = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    source_paths = [html_path]
    source_paths.extend(
        edge.target
        for edge in graph.edges
        if edge.source == html_path and edge.target not in source_paths
    )
    original_sizes = {path: path.stat().st_size for path in source_paths}
    output_size = output_path.stat().st_size
    report_bundle_size = (
        output_size if html_bundle_size is None else html_bundle_size
    )
    bundled_sizes = {
        path: graph.bundled_sizes.get(path, 0)
        for path in source_paths
        if path != html_path
    }
    bundled_sizes[html_path] = report_bundle_size - sum(bundled_sizes.values())

    original_total = sum(original_sizes.values())
    source_kinds = {
        html_path: "HTML",
        **{
            path: graph.nodes[path].kind.upper()
            for path in source_paths
            if path != html_path
        },
    }

    print(_colorize("  HCJ MINIMIZER  ·  BUNDLE COMPLETE", "cyan", color_enabled))
    print(_colorize(
        f"  Output  {_colorize(str(output_path), 'blue', color_enabled)}",
        "gray",
        color_enabled,
    ))
    print(_colorize(
        f"  {dependency_count} local dependencies bundled",
        "green",
        color_enabled,
    ))
    print()
    print(_colorize(
        "  FILES  ·  original → minimized · saved · reduction",
        "cyan",
        color_enabled,
    ))

    for kind in ("HTML", "CSS", "JS"):
        kind_paths = [path for path in source_paths if source_kinds[path] == kind]
        if not kind_paths:
            empty_label = "JavaScript" if kind == "JS" else kind
            print(_colorize(f"  {empty_label:<10} (no local files)", "gray", color_enabled))
            continue

        for path in kind_paths:
            original_size = original_sizes[path]
            minified_size = bundled_sizes[path]
            saved_size = original_size - minified_size
            reduction = saved_size / original_size * 100 if original_size else 0
            original_share = original_size / original_total * 100 if original_total else 0
            bundled_share = (
                minified_size / report_bundle_size * 100
                if report_bundle_size else 0
            )
            label = (
                path.name
                if path == html_path
                else Path(os.path.relpath(path, html_path.parent)).as_posix()
            )
            kind_label = "JavaScript" if kind == "JS" else kind
            print(
                f"  {_colorize(f'{kind_label:<10}', 'cyan', color_enabled)}  "
                f"{_colorize(label, 'blue', color_enabled)}"
            )
            saved_label = (
                f"saved {_format_bytes(saved_size)}"
                if saved_size >= 0
                else f"grew {_format_bytes(-saved_size)}"
            )
            size_line = (
                f"  {'':10}{_format_bytes(original_size)} → "
                f"{_format_bytes(minified_size)} · {saved_label} · "
                f"{_format_percent(reduction)}% smaller"
            )
            print(_colorize(
                size_line,
                "green" if saved_size > 0 else "gray",
                color_enabled,
            ))
            saved_fraction = (
                max(0, min(1, saved_size / original_size))
                if original_size else 0
            )
            bar_color = "green" if saved_size > 0 else "gray"
            bar = _progress_bar(saved_fraction, color_enabled, bar_color)
            print(
                f"  {'':10}{bar}  "
                f"{_colorize('share', 'gray', color_enabled)} "
                f"{_format_percent(original_share)}% → "
                f"{_format_percent(bundled_share)}%"
            )

    saved_total = original_total - report_bundle_size
    overall_reduction = saved_total / original_total * 100 if original_total else 0
    print()
    print(_colorize("  OVERALL", "cyan", color_enabled))
    overall_saved = (
        f"saved {_format_bytes(saved_total)}"
        if saved_total >= 0
        else f"grew {_format_bytes(-saved_total)}"
    )
    overall_line = (
        f"  {_format_bytes(original_total)} → {_format_bytes(report_bundle_size)} · "
        f"{overall_saved} · {_format_percent(overall_reduction)}% smaller"
    )
    print(_colorize(
        overall_line,
        "green" if saved_total > 0 else "gray",
        color_enabled,
    ))
    overall_fraction = saved_total / original_total if original_total else 0
    overall_color = "green" if saved_total > 0 else "gray"
    overall_bar = _progress_bar(overall_fraction, color_enabled, overall_color)
    print(f"  {overall_bar}")
    if dataurl and html_bundle_size is not None:
        url_overhead = output_size - html_bundle_size
        url_growth = (
            url_overhead / html_bundle_size * 100
            if html_bundle_size else 0
        )
        print()
        print(_colorize("  DATA URL ENCODING", "cyan", color_enabled))
        if dataurl_gzip_size is not None:
            print(
                f"  {_format_bytes(html_bundle_size)} → "
                f"{_format_bytes(dataurl_gzip_size)} gzip → "
                f"{_format_bytes(output_size)} Base64 URL"
            )
            encoding_label = "minified HTML → gzip loader + Base64 URL"
        else:
            print(
                f"  {_format_bytes(html_bundle_size)} → {_format_bytes(output_size)} · "
                f"added {_format_bytes(url_overhead)} · "
                f"{_format_percent(url_growth)}% overhead"
            )
            encoding_label = "minified HTML → Base64 overhead"
        print(
            f"  {_dataurl_bar(html_bundle_size, output_size, color_enabled)}  "
            f"{_colorize(encoding_label, 'gray', color_enabled)}"
        )


def warn_missing_dependencies(dependencies: list[MissingDependency]):
    for dependency in dependencies:
        print(
            f"hcjm: warning: local {dependency.kind} dependency "
            f"{dependency.reference!r} referenced by {dependency.source} "
            f"was not found at {dependency.target}; original reference kept",
            file=sys.stderr,
        )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Inline and minimize local CSS and JavaScript dependencies in an HTML file. "
            "Remote resources are left external."
        )
    )
    parser.add_argument("html_file", type=Path, help="HTML file to bundle")
    parser.add_argument(
        "output_file",
        type=Path,
        nargs="?",
        help="destination HTML file (defaults to <input>.min.html beside the input)",
    )
    parser.add_argument(
        "--multiline",
        action="store_true",
        help="format the bundled HTML across multiple lines",
    )
    parser.add_argument(
        "--dataurl",
        action="store_true",
        help="write a gzip-compressed, browser-decompressed Base64 data:text/html URL",
    )
    args = parser.parse_args(argv)

    html_path = args.html_file.resolve()
    if not html_path.is_file():
        parser.error(f"HTML file not found: {html_path}")
    output_path = (
        args.output_file.resolve()
        if args.output_file
        else html_path.with_name(f"{html_path.stem}.min{html_path.suffix}")
    )
    if output_path == html_path:
        parser.error("output file must be different from the input HTML file")

    try:
        bundled_html, graph = build_bundle(
            html_path,
            output_path,
            multiline=args.multiline,
        )
        raw_bundle_size = len(bundled_html.encode("utf-8"))
        dataurl_gzip_size = None
        if args.dataurl:
            output, dataurl_gzip_size = _build_gzipped_dataurl(bundled_html)
        else:
            output = bundled_html
        output_path.write_text(output, encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as error:
        print(f"hcjm: error: {error}", file=sys.stderr)
        return 1

    print_size_report(
        html_path,
        output_path,
        graph,
        len(graph.edges),
        html_bundle_size=raw_bundle_size,
        dataurl=args.dataurl,
        dataurl_gzip_size=dataurl_gzip_size,
    )
    warn_missing_dependencies(graph.missing_dependencies)
    return 0
