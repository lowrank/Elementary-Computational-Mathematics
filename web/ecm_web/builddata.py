"""Read what the LaTeX build knows: label numbers, citations, bibliographies, macros."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Label:
    number: str
    anchor: str
    title: str


@dataclass
class Bibcite:
    author: str
    year: str


@dataclass
class BibEntry:
    key: str
    latex: str


def _braced(s: str, i: int) -> tuple[str, int]:
    """Return the contents of the brace group starting at s[i] == '{' and the index after it."""
    assert s[i] == "{", s[i:i + 30]
    depth = 0
    j = i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    raise ValueError("unbalanced braces in aux line")


def _groups(s: str) -> list[str]:
    out = []
    i = 0
    while i < len(s):
        if s[i] == "{":
            g, i = _braced(s, i)
            out.append(g)
        else:
            i += 1
    return out


def parse_aux(text: str) -> tuple[dict[str, Label], dict[str, Bibcite]]:
    labels: dict[str, Label] = {}
    cites: dict[str, Bibcite] = {}
    for line in text.splitlines():
        if line.startswith("\\newlabel{"):
            key, i = _braced(line, len("\\newlabel"))
            data, _ = _braced(line, i)
            parts = _groups(data)
            parts += [""] * (5 - len(parts))
            labels[key] = Label(number=parts[0], anchor=parts[3], title=parts[2])
        elif line.startswith("\\bibcite{"):
            key, i = _braced(line, len("\\bibcite"))
            data, _ = _braced(line, i)
            parts = _groups(data)
            author = parts[2]
            if author.startswith("{") and author.endswith("}"):
                author = author[1:-1]
            cites[key] = Bibcite(author=author, year=parts[1])
    return labels, cites


def read_aux_dir(aux_dir: Path) -> tuple[dict[str, Label], dict[str, dict[str, Bibcite]]]:
    """All labels of the book, and the citations of each included file (by stem)."""
    labels: dict[str, Label] = {}
    cites: dict[str, dict[str, Bibcite]] = {}
    for aux in sorted(Path(aux_dir).glob("*.aux")):
        lab, cit = parse_aux(aux.read_text(encoding="utf-8", errors="replace"))
        labels.update(lab)
        cites[aux.stem] = cit
    return labels, cites


_FLOAT = re.compile(r"\\@writefile\{lo[fta]\}\{\\contentsline \{(\w+)\}\{\\numberline \{([^}]*)\}")


def parse_floats(text: str) -> list[tuple[str, str]]:
    """(kind, number) of every figure, table and algorithm caption in an .aux file."""
    return [(m.group(1), m.group(2)) for m in _FLOAT.finditer(text)]


def read_floats(aux_dir: Path) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for aux in sorted(Path(aux_dir).glob("*.aux")):
        out += parse_floats(aux.read_text(encoding="utf-8", errors="replace"))
    return out


_BIBITEM = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}")


def parse_bbl(text: str) -> list[BibEntry]:
    body = text.split("\\begin{thebibliography}", 1)[-1]
    body = body.split("\\end{thebibliography}", 1)[0]
    entries = []
    matches = list(_BIBITEM.finditer(body))
    for k, m in enumerate(matches):
        end = matches[k + 1].start() if k + 1 < len(matches) else len(body)
        latex = body[m.end():end].replace("\\newblock", " ")
        latex = re.sub(r"\s+", " ", latex).strip()
        entries.append(BibEntry(key=m.group(1), latex=latex))
    return entries


# Macros that only make sense in text, or are replaced below.
_TEXT_ONLY = {"rv", "samplecodes", "corr", "corrcolor", "hotspring", "leaves", "coffee",
              "subtitle", "mathtitle", "coderepo"}
_OVERRIDES = {
    "fl": [r"\mathrm{fl}(#1)", 1],
    "sfrac": [r"{}^{#1}\!/\!{}_{#2}", 2],
    # text-mode commands that the book also uses inside math; MathJax 3 lacks them
    "textsc": [r"\mathrm{#1}", 1],
    "allowbreak": "",
    "qedhere": "",
}


def _read_def(src: str, i: int) -> tuple[str, int]:
    """Read a {..} group or a single control sequence starting at src[i] (after blanks)."""
    while src[i] in " \t\n":
        i += 1
    if src[i] == "{":
        return _braced(src, i)
    m = re.match(r"\\[A-Za-z]+", src[i:])
    return m.group(0), i + m.end()


def mathjax_macros(preamble: str) -> dict:
    """MathJax ``tex.macros`` built from the preamble's definitions."""
    preamble = re.sub(r"(?<!\\)%[^\n]*", "", preamble)
    macros: dict = {}
    for m in re.finditer(r"\\(newcommand|renewcommand|DeclareMathOperator)(\*?)", preamble):
        kind, star = m.group(1), m.group(2)
        name_src, i = _read_def(preamble, m.end())
        name = name_src.strip().lstrip("\\")
        nargs = 0
        j = i
        while preamble[j] in " \t\n":
            j += 1
        if preamble[j] == "[":
            k = preamble.index("]", j)
            nargs = int(preamble[j + 1:k])
            i = k + 1
        body, _ = _read_def(preamble, i)
        if kind == "DeclareMathOperator":
            text = body.replace("\\arg\\min", "arg\\,min").replace("\\arg\\max", "arg\\,max")
            body = rf"\operatorname{'*' if star else ''}{{{text}}}"
        if name in _TEXT_ONLY:
            continue
        body = re.sub(r"\\mbox\{\\boldmath\{\$(.*?)\$\}\}", r"\\boldsymbol{\1}", body)
        body = body.strip()
        macros[name] = [body, nargs] if nargs else body
    macros.update(_OVERRIDES)
    return macros
