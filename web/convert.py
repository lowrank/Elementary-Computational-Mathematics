#!/usr/bin/env python3
"""Generate the website sources (web/build/docs + web/build/zensical.toml) from the LaTeX book.

The LaTeX build must have run first: the converter reads the .aux and .bbl files for
label numbers and citations, so the website numbers everything exactly as the PDF does.

    python web/convert.py --aux-dir .            # after latexmk in the repository root
    python web/convert.py --aux-dir web/build/latex --pdf web/build/latex/main.pdf
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ecm_web.book import build_book  # noqa: E402
from ecm_web.figures import TikzCache  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=HERE.parent, help="book sources (default: repository root)")
    ap.add_argument("--aux-dir", type=Path, required=True, help="directory with the LaTeX .aux/.bbl files")
    ap.add_argument("--out", type=Path, default=HERE / "build", help="output directory (default: web/build)")
    ap.add_argument("--pdf", type=Path, help="built PDF to offer for download")
    ap.add_argument("--strict", action="store_true",
                    help="fail on unresolved references, unknown commands or numbering mismatches")
    args = ap.parse_args(argv)

    tikz = TikzCache(HERE / "figures", HERE / "build" / "tikz")
    report = build_book(args.src, args.aux_dir, args.out, HERE / "zensical.base.toml",
                        pdf=args.pdf, tikz=tikz)

    print(f"pages written: {report.pages}")
    problems = 0
    for w in report.warnings:
        print("warning:", w)
    problems += len(report.warnings)
    if report.unknown:
        print("unknown LaTeX commands:", ", ".join(f"{k} ({v})" for k, v in sorted(report.unknown.items())))
        problems += len(report.unknown)
    for m in report.mismatches:
        print("numbering mismatch:", m)
    problems += len(report.mismatches)
    if report.missing_labels:
        print("labels in the .aux files not found in the sources:", ", ".join(report.missing_labels))
    for w in tikz.warnings:
        print("figure:", w)
    if args.strict and problems:
        print(f"{problems} problem(s); failing because of --strict")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
