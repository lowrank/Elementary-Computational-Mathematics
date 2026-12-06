#!/usr/bin/env bash
# Build the website locally, exactly as the GitHub workflow does:
#   LaTeX (for numbers, citations and the PDF) -> Markdown (web/convert.py) -> HTML (Zensical).
# Needs TeX Live (latexmk, xelatex, bibtex) and `pip install -r web/requirements.txt`.
# Preview afterwards with:  cd web/build && zensical serve
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=web/build
mkdir -p "$OUT/latex"
latexmk -xelatex -interaction=nonstopmode -halt-on-error -outdir="$OUT/latex" main.tex >"$OUT/latex.log" 2>&1 \
  || { tail -40 "$OUT/latex.log"; echo "LaTeX build failed; see $OUT/latex.log"; exit 1; }
python3 web/convert.py --aux-dir "$OUT/latex" --pdf "$OUT/latex/main.pdf" --strict
(cd "$OUT" && zensical build --clean --strict)
python3 web/check_site.py "$OUT/site"
echo "Site built in $OUT/site. Preview: cd $OUT && zensical serve"
