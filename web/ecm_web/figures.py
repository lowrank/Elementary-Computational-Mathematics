"""TikZ/pgfplots pictures as SVG files, cached by a hash of their source.

The SVG files live in web/figures/ and are committed, so the website build does not
need TeX for them.  When a picture changes, its hash changes; run the converter once
on a machine with ``latex`` and ``dvisvgm`` (any TeX Live) and commit the new SVG.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path
from typing import Optional

STANDALONE = r"""\documentclass[dvisvgm,border=4pt]{standalone}
\usepackage{amsmath,amssymb}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}
\usetikzlibrary{arrows, arrows.meta, decorations.markings, positioning}
\setlength{\textwidth}{5.1in}
\begin{document}
\begin{tikzpicture}@BODY@\end{tikzpicture}
\end{document}
"""


def tikz_key(src: str) -> str:
    norm = "\n".join(line.strip() for line in src.strip().splitlines())
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


class TikzCache:
    def __init__(self, cache_dir: Path, work_dir: Path):
        self.cache_dir = Path(cache_dir)
        self.work_dir = Path(work_dir)
        self.warnings: list[str] = []
        self.used: set[str] = set()

    def __call__(self, src: str) -> Optional[Path]:
        key = tikz_key(src)
        svg = self.cache_dir / f"tikz-{key}.svg"
        self.used.add(svg.name)
        if svg.is_file():
            return svg
        if not (shutil.which("latex") and shutil.which("dvisvgm")):
            self.warnings.append(f"{svg.name} is missing and latex/dvisvgm are not available; "
                                 "run the converter locally and commit web/figures/")
            return None
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tex = self.work_dir / f"tikz-{key}.tex"
        tex.write_text(STANDALONE.replace("@BODY@", src), encoding="utf-8")
        run = subprocess.run(["latex", "-interaction=nonstopmode", "-halt-on-error", tex.name],
                             cwd=self.work_dir, capture_output=True, text=True)
        if run.returncode != 0:
            self.warnings.append(f"latex failed for {tex}: see {tex.with_suffix('.log')}")
            return None
        run = subprocess.run(["dvisvgm", "--no-fonts", "--exact-bbox", "-o", str(svg.resolve()),
                              tex.with_suffix(".dvi").name],
                             cwd=self.work_dir, capture_output=True, text=True)
        if run.returncode != 0 or not svg.is_file():
            self.warnings.append(f"dvisvgm failed for {tex}: {run.stderr.strip()[-300:]}")
            return None
        self.warnings.append(f"created {svg.name}; commit it")
        return svg
