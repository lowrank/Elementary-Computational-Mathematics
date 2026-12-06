# Website

The HTML version of the book is published at
<https://lowrank.github.io/Elementary-Computational-Mathematics/>.
It is generated from the LaTeX sources on every push to `main`
(`.github/workflows/pages.yml`), so the LaTeX stays the only source: never edit
the generated Markdown.

## How it works

1. **LaTeX build.** `latexmk -xelatex main.tex` produces the PDF and the `.aux`/`.bbl`
   files. The website takes every theorem, equation, figure, algorithm and section
   number from the `.aux` files and the Extended Reading lists from the `.bbl` files,
   so its numbering and citations are the PDF's.
2. **Conversion.** `web/convert.py` parses `main.tex` (parts, chapter order, title,
   macros) and each `chapN.tex`, and writes one Markdown page per section into
   `web/build/docs/`, plus `web/build/zensical.toml` (the settings in
   `web/zensical.base.toml` with the generated navigation).
   - Theorem-like environments become coloured boxes, proofs collapsible blocks,
     `algorithm2e` algorithms pseudo-code blocks, and cross-references links.
   - Math stays TeX and is rendered by MathJax, with the macros of `main.tex`.
   - `\corr{...}` and `corrblock` print their content as plain text, as in the
     clean PDF.
   - Chapters without content (the Lean and Solutions stubs) get no page until
     they are written.
3. **Site.** `zensical build` turns `web/build/docs` into `web/build/site`, and
   `web/check_site.py` checks every internal link and anchor and that no LaTeX leaked
   into the text.

## Local preview

```sh
pip install -r web/requirements.txt
web/build.sh                       # LaTeX + conversion + site + checks
cd web/build && zensical serve     # http://localhost:8000
```

## When something changes in the book

- **New LaTeX command or environment.** The converter reports commands it does not
  know (`unknown LaTeX commands: ...`), and the workflow fails on them (`--strict`).
  Add the command to `SIGNATURES` in `web/ecm_web/latex.py` (its arguments) and to
  `web/ecm_web/render.py` (its output). A new math macro in `main.tex` needs nothing:
  MathJax receives all `\newcommand`s automatically.
- **New or changed TikZ picture.** The SVG files in `web/figures/` are named by a hash
  of the picture's source. The workflow has no TeX for them, so after changing a
  picture run `web/build.sh` once locally (it creates the new SVG with `latex` and
  `dvisvgm`) and commit `web/figures/`.
- **New image** in `Figures/`: nothing to do.

## Tests

```sh
pip install pytest
cd web && python -m pytest
```

## GitHub Pages

Repository settings → Pages → Source: **GitHub Actions** (already set). The workflow
builds on every push and pull request, and deploys only from `main`.
