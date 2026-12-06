"""Assemble the book: parts, chapters, pages, numbering, navigation and config."""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from collections import Counter

from .builddata import Label, mathjax_macros, parse_bbl, read_aux_dir, read_floats
from .latex import Cmd, Env, Group, Math, Raw, Text, parse, strip_comments
from .render import (THEOREM_NAMES, Context, Target, _split_rows, ref_anchor, render_blocks,
                     render_inline, simplify, tex_text)

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


@dataclass
class Page:
    path: str
    nav_title: str
    heading: str            # Markdown of the H1
    nodes: list
    stem: str               # source file stem (for citations)


@dataclass
class Chapter:
    stem: str
    number: str
    title: str
    dir: str
    pages: list = field(default_factory=list)     # intro first, then sections
    references: Optional[Page] = None


@dataclass
class Part:
    title: str
    chapters: list = field(default_factory=list)


@dataclass
class Book:
    title: str
    subtitle: str
    author: str
    affiliation: str
    cover: Optional[str]
    coderepo: str
    preamble: str
    preface_stem: Optional[str]
    parts: list
    labels: dict = field(default_factory=dict)          # key -> Target
    mismatches: list = field(default_factory=list)
    missing_labels: list = field(default_factory=list)


# --------------------------------------------------------------------------
def plain(nodes: list) -> str:
    """Plain text of a title (for navigation and file names)."""
    ctx = Context(labels={}, bibcites={}, page="index.md")
    md = render_inline(nodes, ctx)
    md = re.sub(r"\\\((.*?)\\\)", lambda m: re.sub(r"\\[A-Za-z]+|[{}^_]", "", m.group(1)), md)
    md = md.replace("\\*", "*").replace("\\_", "_").replace("*", "")
    md = re.sub(r"&#(\d+);", lambda m: chr(int(m.group(1))), md)
    md = md.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", md).strip()


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[’'`]", "", text)
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:50].rstrip("-") or "section"


def _brace_arg(src: str, cmd: str) -> Optional[str]:
    m = re.search(r"\\" + cmd + r"\s*\{", src)
    if not m:
        return None
    i = m.end() - 1
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "\\":
            continue
        if src[j] == "{" and src[j - 1] != "\\":
            depth += 1
        elif src[j] == "}" and src[j - 1] != "\\":
            depth -= 1
            if depth == 0:
                return src[i + 1:j]
    return None


def read_book(src_dir: Path) -> Book:
    main = strip_comments((src_dir / "main.tex").read_text(encoding="utf-8"))
    preamble, _, body = main.partition("\\begin{document}")
    title = plain(simplify(parse(_brace_arg(preamble, "title") or "")))
    subtitle = plain(simplify(parse(_brace_arg(preamble, "subtitle") or "")))
    author_src = _brace_arg(preamble, "author") or ""
    cover = None
    m = re.search(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}", author_src)
    if m:
        cover = m.group(1)
    author = plain(simplify(parse(author_src.split("\\\\")[0])))
    affil_src = _brace_arg(preamble, "affil") or ""
    affiliation = ", ".join(plain(simplify(parse(x))).rstrip(",") for x in affil_src.split("\\\\"))
    m = re.search(r"\\newcommand\{\\coderepo\}\{([^}]*)\}", preamble)
    coderepo = m.group(1).strip() if m else ""

    parts: list[Part] = []
    preface = None
    front = True
    for m in re.finditer(r"\\(part|include|input|mainmatter)\b(?:\{)?", body):
        kind = m.group(1)
        if kind == "mainmatter":
            front = False
            continue
        arg = _brace_arg(body[m.start():], kind)
        if kind == "part":
            parts.append(Part(title=plain(simplify(parse(arg)))))
        elif front:
            preface = arg.strip()
        else:
            if not parts:
                parts.append(Part(title=""))
            parts[-1].chapters.append(Chapter(stem=arg.strip(), number="", title="", dir=""))
    return Book(title=title, subtitle=subtitle, author=author, affiliation=affiliation,
                cover=cover, coderepo=coderepo, preamble=preamble, preface_stem=preface,
                parts=parts)


# --------------------------------------------------------------------------
def _is_empty(nodes: list) -> bool:
    for n in nodes:
        if isinstance(n, Text) and not n.s.strip():
            continue
        if isinstance(n, Cmd) and n.name in ("chapter", "label", "bibliography",
                                             "bibliographystyle", "nocite", "setcounter",
                                             "newpage", "clearpage"):
            continue
        if type(n).__name__ == "ParBreak":
            continue
        return False
    return True


def split_chapter(ch: Chapter, nodes: list) -> None:
    """Fill ch.title and ch.pages from the chapter's top-level nodes."""
    chunks: list[list] = [[]]
    for n in nodes:
        if isinstance(n, Cmd) and n.name == "section":
            chunks.append([n])
        else:
            chunks[-1].append(n)
    intro = chunks[0]
    chap_cmd = next((n for n in intro if isinstance(n, Cmd) and n.name == "chapter"), None)
    ch.title = plain(chap_cmd.args[0]) if chap_cmd else ch.stem
    ch.pages = [Page(path=f"{{dir}}/index.md", nav_title="", heading="", nodes=intro, stem=ch.stem)]
    used = set()
    for chunk in chunks[1:]:
        sec = chunk[0]
        t = plain(sec.args[0])
        slug = slugify(t)
        while slug in used:
            slug += "-x"
        used.add(slug)
        ch.pages.append(Page(path=slug, nav_title=t, heading="", nodes=chunk, stem=ch.stem))


class Numberer:
    """Assign PDF numbers and anchors to every numbered object, in document order."""

    def __init__(self, aux_labels: dict[str, Label]):
        self.aux = aux_labels
        self.chapter = 0
        self.section = 0
        self.subsection = 0
        self.thm = 0
        self.eq = 0
        self.fig = 0
        self.tab = 0
        self.alg = 0
        self.notation = 0
        self.assumption = 0
        self.anon = 0
        self.targets: dict[str, Target] = {}
        self.mismatches: list[str] = []
        self.floats: list[tuple[str, str]] = []      # (kind, number) as the .aux files name them
        self.page = ""
        self.current: Optional[Target] = None

    def _label(self, key: str, target: Target, check: bool = True) -> None:
        aux = self.aux.get(key)
        number = target.number
        if aux is not None:
            if check and aux.number != target.number:
                self.mismatches.append(f"{key}: converter {target.number!r}, LaTeX {aux.number!r}")
            number = aux.number
        self.targets[key] = Target(target.page, target.anchor, number)

    def page_start(self, page: Page) -> None:
        self.page = page.path

    def walk(self, nodes: list) -> None:
        for n in nodes:
            self.node(n)

    def node(self, n) -> None:
        if isinstance(n, Cmd):
            self.cmd(n)
        elif isinstance(n, Env):
            self.env(n)
        elif isinstance(n, Group):
            self.walk(n.body)
        elif isinstance(n, Math) and n.display:
            self.math(n)

    def cmd(self, n: Cmd) -> None:
        name = n.name
        if name == "setcounter" and n.args and n.args[0] == "chapter":
            self.chapter = int(n.args[1])
        elif name == "chapter" and not n.star:
            self.chapter += 1
            self.section = self.subsection = self.thm = self.eq = self.fig = self.tab = 0
            n.number = str(self.chapter)
            self.current = Target(self.page, "", n.number)
        elif name == "section" and not n.star:
            self.section += 1
            self.subsection = self.thm = 0
            n.number = f"{self.chapter}.{self.section}"
            self.current = Target(self.page, "", n.number)
        elif name == "subsection" and not n.star:
            self.subsection += 1
            n.number = f"{self.chapter}.{self.section}.{self.subsection}"
            n.anchor = "sec-" + n.number.replace(".", "-")
            self.current = Target(self.page, n.anchor, n.number)
        elif name in ("subsubsection", "paragraph", "section", "subsection"):
            self.anon += 1
            n.anchor = f"s-{self.anon}"
            number = self.current.number if self.current else ""
            self.current = Target(self.page, n.anchor, number)
        elif name == "label":
            if self.current is None:
                return
            self._label(n.args[0], self.current)
        for a in n.args:
            if isinstance(a, list):
                self.walk(a)

    def env(self, n: Env) -> None:
        saved = self.current
        name = n.name
        if name in THEOREM_NAMES:
            if name == "notation":
                self.notation += 1
                n.number = str(self.notation)
            elif name == "assumption":
                self.assumption += 1
                n.number = str(self.assumption)
            else:
                self.thm += 1
                n.number = f"{self.chapter}.{self.section}.{self.thm}"
            n.anchor = f"{'thm' if name not in ('notation', 'assumption') else name}-" + \
                n.number.replace(".", "-")
            self.current = Target(self.page, n.anchor, n.number)
            self.walk(n.body)
        elif name in ("figure", "figure*", "table", "algorithm"):
            self._float_walk(n, n.body)
        else:
            self.walk(n.body)
        self.current = saved

    def _float_walk(self, flt: Env, nodes: list) -> None:
        """Walk a float; its \\caption (at any depth) steps the counter."""
        for m in nodes:
            if isinstance(m, Cmd) and m.name == "caption" and flt.number is None:
                if flt.name == "algorithm":
                    self.alg += 1
                    flt.number, flt.anchor, kind = str(self.alg), f"alg-{self.alg}", "algocf"
                elif flt.name == "table":
                    self.tab += 1
                    flt.number = f"{self.chapter}.{self.tab}"
                    flt.anchor, kind = f"tab-{self.chapter}-{self.tab}", "table"
                else:
                    self.fig += 1
                    flt.number = f"{self.chapter}.{self.fig}"
                    flt.anchor, kind = f"fig-{self.chapter}-{self.fig}", "figure"
                self.floats.append((kind, flt.number))
                self.current = Target(self.page, flt.anchor, flt.number)
                self.node(m)
            elif isinstance(m, Group) or (isinstance(m, Env) and m.name in ("center", "minipage",
                                                                             "flushleft", "flushright")):
                self._float_walk(flt, m.body)
            else:
                self.node(m)

    def math(self, m: Math) -> None:
        src = m.src
        env = m.env
        if env in ("align", "eqnarray", "gather", "multline", "flalign"):
            rows = _split_rows(src)
        else:
            rows = [src]
        numbered_env = env in ("equation", "align", "eqnarray", "gather", "multline", "flalign")
        m.tags = []
        for k, row in enumerate(rows):
            labels = re.findall(r"\\label\{([^}]*)\}", row)
            custom = "\\tag{" in row or "\\tag*{" in row
            if numbered_env and not custom and not re.search(r"\\(nonumber|notag)\b", row):
                self.eq += 1
                number = f"{self.chapter}.{self.eq}"
                anchor = f"eq-{self.chapter}-{self.eq}"
                m.tags.append((k, number, anchor))
                for key in labels:
                    self._label(key, Target(self.page, anchor, number))
            elif labels:
                self.anon += 1
                anchor = f"eq-x{self.anon}"
                m.tags.append((k, None, anchor))
                tag = re.search(r"\\tag\*?\{([^}]*)\}", row)
                for key in labels:
                    self._label(key, Target(self.page, anchor, tag.group(1) if tag else "?"),
                                check=False)


# --------------------------------------------------------------------------
class Assets:
    """Copies images into docs/assets and turns TikZ pictures into SVG files."""

    def __init__(self, src_dir: Path, docs: Path, tikz: Optional[Callable[[str], Optional[Path]]]):
        self.src_dir = src_dir
        self.docs = docs
        self.tikz_builder = tikz
        (docs / "assets" / "figures").mkdir(parents=True, exist_ok=True)

    def image(self, path: str) -> Optional[str]:
        exts = ("", ".png", ".jpg", ".jpeg", ".svg") if not Path(path).suffix else ("",)
        for base in (self.src_dir / path, self.src_dir / "Figures" / path):
            for ext in exts:
                cand = base.with_name(base.name + ext)
                if not cand.is_file():
                    continue
                shutil.copy2(cand, self.docs / "assets" / "figures" / cand.name)
                return f"assets/figures/{cand.name}"
        return None

    def tikz(self, src: str) -> Optional[str]:
        if self.tikz_builder is None:
            return None
        svg = self.tikz_builder(src)
        if svg is None:
            return None
        shutil.copy2(svg, self.docs / "assets" / "figures" / svg.name)
        return f"assets/figures/{svg.name}"


def _page_ctx(book: Book, page: Page, bibcites: dict, assets: Assets) -> Context:
    return Context(labels=book.labels, bibcites=bibcites.get(page.stem, {}), page=page.path,
                   coderepo=book.coderepo, image=assets.image, tikz=assets.tikz)


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


@dataclass
class Report:
    pages: int = 0
    warnings: list = field(default_factory=list)
    unknown: dict = field(default_factory=dict)
    mismatches: list = field(default_factory=list)
    missing_labels: list = field(default_factory=list)


def build_book(src_dir: Path, aux_dir: Path, out_dir: Path, base_config: Path,
               pdf: Optional[Path] = None,
               tikz: Optional[Callable[[str], Optional[Path]]] = None) -> Report:
    src_dir, aux_dir, out_dir = Path(src_dir), Path(aux_dir), Path(out_dir)
    docs = out_dir / "docs"
    if docs.exists():
        shutil.rmtree(docs)
    docs.mkdir(parents=True)
    book = read_book(src_dir)
    aux_labels, bibcites = read_aux_dir(aux_dir)
    numberer = Numberer(aux_labels)
    assets = Assets(src_dir, docs, tikz)

    # pass 1: parse, split, number
    empty: dict[str, list] = {}
    for part in book.parts:
        for ch in part.chapters:
            nodes = simplify(parse(strip_comments((src_dir / f"{ch.stem}.tex").read_text(encoding="utf-8"))))
            if _is_empty(nodes):
                empty[ch.stem] = nodes
            else:
                split_chapter(ch, nodes)
    for part in book.parts:
        for ch in part.chapters:
            if ch.stem in empty:
                # empty chapters get no page, but they still step the counters
                numberer.page = ""
                numberer.walk(empty[ch.stem])
                continue
            first = True
            for page in ch.pages:
                for n in page.nodes:
                    if isinstance(n, Cmd) and n.name == "chapter" and first:
                        numberer.node(n)
                        ch.number = n.number or ""
                        ch.dir = f"ch{int(ch.number):02d}" if ch.number.lstrip("-").isdigit() else ch.stem
                        page.path = f"{ch.dir}/index.md"
                        numberer.page = page.path
                        if numberer.current:
                            numberer.current.page = page.path
                        continue
                    if isinstance(n, Cmd) and n.name == "section" and n is page.nodes[0]:
                        sec_no = numberer.section + 1 if not n.star else None
                        page.path = f"{ch.dir}/{sec_no:02d}-{page.path}.md" if sec_no else f"{ch.dir}/{page.path}.md"
                        numberer.page = page.path
                    numberer.node(n)
                first = False
            bbl = aux_dir / f"{ch.stem}.bbl"
            if bbl.is_file() and parse_bbl(bbl.read_text(encoding="utf-8")):
                ch.references = Page(path=f"{ch.dir}/references.md", nav_title="Extended Reading",
                                     heading="Extended Reading", nodes=[], stem=ch.stem)
    for part in book.parts:
        part.chapters = [ch for ch in part.chapters if ch.stem not in empty]
    book.parts = [p for p in book.parts if p.chapters]
    book.labels = numberer.targets
    report = Report(mismatches=numberer.mismatches)
    ours, latex = Counter(numberer.floats), Counter(read_floats(aux_dir))
    for kind, number in sorted((latex - ours).elements()):
        report.mismatches.append(f"{kind} {number} is in the PDF but the converter numbered no such float")
    for kind, number in sorted((ours - latex).elements()):
        report.mismatches.append(f"{kind} {number} was numbered by the converter but is not in the PDF")
    # numbered navigation titles ("2.1 Polynomial Interpolation"), needed by the chapter index
    for part in book.parts:
        for ch in part.chapters:
            for page in ch.pages[1:]:
                sec = page.nodes[0]
                if sec.number and not sec.star:
                    page.nav_title = f"{sec.number} {page.nav_title}"
    for key in aux_labels:
        if key not in book.labels:
            report.missing_labels.append(key)

    # pass 2: render
    nav_parts = []
    for pi, part in enumerate(book.parts):
        nav_chapters = []
        for ch in part.chapters:
            nav_items = []
            for k, page in enumerate(ch.pages):
                ctx = _page_ctx(book, page, bibcites, assets)
                nodes = page.nodes
                if k == 0:
                    chap_cmd = next(n for n in nodes if isinstance(n, Cmd) and n.name == "chapter")
                    head = f"# {ch.number} {render_inline(chap_cmd.args[0], ctx).strip()}"
                    body_nodes = [n for n in nodes if n is not chap_cmd]
                    sections = [p for p in ch.pages[1:]]
                    body = render_blocks(body_nodes, ctx)
                    toc = "\n".join(f"- [{_nav_label(p)}]({ctx.link(p.path)})" for p in sections)
                    if ch.references:
                        toc += f"\n- [Extended Reading]({ctx.link(ch.references.path)})"
                    text = head + "\n\n" + body + ("\n\n" if body else "") + toc + "\n"
                    nav_items.append(page.path)
                else:
                    sec = nodes[0]
                    title = render_inline(sec.args[0], ctx).strip()
                    head = f"# {sec.number} {title}" if sec.number and not sec.star else f"# {title}"
                    page.heading = head
                    body = render_blocks(nodes[1:], ctx)
                    text = head + "\n\n" + body + "\n"
                    nav_items.append({page.nav_title: page.path})
                _write(docs / page.path, text)
                report.pages += 1
                report.warnings += ctx.warnings
                for name, c in ctx.unknown.items():
                    report.unknown[name] = report.unknown.get(name, 0) + c
            if ch.references:
                text = _references(ch, aux_dir, book, report)
                _write(docs / ch.references.path, text)
                report.pages += 1
                nav_items.append({"Extended Reading": ch.references.path})
            nav_chapters.append({f"{ch.number} {ch.title}": nav_items})
        label = f"Part {ROMAN[pi]}" + (f": {part.title}" if part.title else "")
        nav_parts.append({label: nav_chapters})

    # home page, PDF, macros, config
    pdf_name = None
    if pdf is not None and Path(pdf).is_file():
        pdf_name = "Elementary-Computational-Mathematics.pdf"
        shutil.copy2(pdf, docs / pdf_name)
    home_ctx = Context(labels=book.labels, bibcites={}, page="index.md",
                       coderepo=book.coderepo, image=assets.image, tikz=assets.tikz)
    _write(docs / "index.md", _home(book, home_ctx, src_dir, pdf_name))
    report.pages += 1
    report.warnings += home_ctx.warnings
    for name, c in home_ctx.unknown.items():
        report.unknown[name] = report.unknown.get(name, 0) + c
    macros = mathjax_macros(book.preamble)
    _write(docs / "javascripts" / "macros.js",
           "window.ECM_MACROS = " + json.dumps(macros, indent=1, ensure_ascii=False) + ";\n")
    assets_src = Path(__file__).resolve().parent.parent / "assets"
    if assets_src.is_dir():
        shutil.copytree(assets_src, docs, dirs_exist_ok=True)
    nav = [{"Home": "index.md"}] + nav_parts
    config = Path(base_config).read_text(encoding="utf-8")
    config = config.replace("#@NAV@", "nav = " + _toml_value(nav))
    _write(out_dir / "zensical.toml", config)
    return report


def _nav_label(page: Page) -> str:
    return re.sub(r"([\\`*_\[\]<>])", r"\\\1", page.nav_title)


def _toml_value(v) -> str:
    if isinstance(v, str):
        return _toml_str(v)
    if isinstance(v, list):
        return "[\n" + ",\n".join(_toml_value(x) for x in v) + "\n]"
    if isinstance(v, dict):
        (k, val), = v.items()
        return "{ " + _toml_str(k) + " = " + _toml_value(val) + " }"
    raise TypeError(v)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _references(ch: Chapter, aux_dir: Path, book: Book, report: "Report") -> str:
    entries = parse_bbl((aux_dir / f"{ch.stem}.bbl").read_text(encoding="utf-8"))
    ctx = Context(labels=book.labels, bibcites={}, page=ch.references.path)
    out = [f"# Extended Reading", ""]
    for e in entries:
        text = render_inline(simplify(parse(e.latex)), ctx).strip()
        out.append(text)
        out.append(f"{{: #{ref_anchor(e.key)} .bib-entry }}")
        out.append("")
    report.warnings += ctx.warnings
    for name, c in ctx.unknown.items():
        report.unknown[name] = report.unknown.get(name, 0) + c
    return "\n".join(out)


def _home(book: Book, ctx: Context, src_dir: Path, pdf_name: Optional[str]) -> str:
    lines = [f"# {tex_text(book.title)}", ""]
    if book.subtitle:
        lines += [f'<p class="book-subtitle">{tex_text(book.subtitle)}</p>', ""]
    lines += [f'<p class="book-author">{tex_text(book.author)}<br>{tex_text(book.affiliation)}</p>', ""]
    if book.cover:
        path = ctx.image(book.cover)
        if path:
            lines += [f'<figure markdown="span" class="book-cover">\n![]({path}){{ width="260" }}\n</figure>', ""]
    if pdf_name:
        lines += [f"[Download the PDF]({pdf_name}){{ .md-button .md-button--primary }}", ""]
    if book.preface_stem:
        nodes = simplify(parse(strip_comments((src_dir / f"{book.preface_stem}.tex").read_text(encoding="utf-8"))))
        body = []
        for n in nodes:
            if isinstance(n, Cmd) and n.name == "chapter":
                body.append(Cmd("subsection", star=True, args=[n.args[0]]))
            elif isinstance(n, Cmd) and n.name == "section":
                body.append(Cmd("subsubsection", star=True, args=[n.args[0]]))
            else:
                body.append(n)
        lines += [render_blocks(body, ctx), ""]
    lines += ["## Contents", ""]
    for pi, part in enumerate(book.parts):
        lines.append(f"**Part {ROMAN[pi]}: {tex_text(part.title)}**" if part.title else f"**Part {ROMAN[pi]}**")
        lines.append("")
        for ch in part.chapters:
            lines.append(f"- [{ch.number} {tex_text(ch.title)}]({ch.dir}/index.md)")
        lines.append("")
    return "\n".join(lines)
