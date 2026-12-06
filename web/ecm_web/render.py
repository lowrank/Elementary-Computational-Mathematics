"""Render parsed LaTeX nodes as Zensical (Python-Markdown + pymdownx) Markdown."""

from __future__ import annotations

import posixpath
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Optional

from .builddata import Bibcite
from .latex import THEOREM_ENVS, Cmd, Env, Group, Math, ParBreak, Raw, Text

NBSP = "\u00a0"


@dataclass
class Target:
    page: str      # docs-relative Markdown path
    anchor: str    # "" for the page itself
    number: str    # as printed in the PDF


@dataclass
class Context:
    labels: dict
    bibcites: dict
    page: str
    coderepo: str = ""
    image: Callable[[str], Optional[str]] = lambda path: None   # -> docs-relative path
    tikz: Callable[[str], Optional[str]] = lambda src: None     # -> docs-relative path
    warnings: list = field(default_factory=list)
    unknown: Counter = field(default_factory=Counter)
    in_table: bool = False

    @property
    def refs_page(self) -> str:
        return posixpath.join(posixpath.dirname(self.page), "references.md")

    def link(self, page: str, anchor: str = "") -> str:
        if page == self.page and anchor:
            return f"#{anchor}"
        rel = posixpath.relpath(page, posixpath.dirname(self.page) or ".")
        return rel + (f"#{anchor}" if anchor else "")

    def url(self, page: str, anchor: str = "") -> str:
        """Final site URL (directory URLs) relative to the current page, for raw links."""
        here = url_of(self.page)
        there = url_of(page)
        rel = posixpath.relpath(there or ".", here or ".")
        rel = "./" if rel == "." else rel + "/"
        return rel + (f"#{anchor}" if anchor else "")

    def warn(self, msg: str) -> None:
        self.warnings.append(f"{self.page}: {msg}")


def url_of(page: str) -> str:
    if page == "index.md":
        return ""
    if page.endswith("/index.md"):
        return page[: -len("index.md")]
    return page[:-3] + "/"


def ref_anchor(key: str) -> str:
    return "ref-" + re.sub(r"[^A-Za-z0-9_-]", "-", key)


# --------------------------------------------------------------------------
# Simplification: remove the review markup and PDF-only wrappers.
# --------------------------------------------------------------------------
STYLE_SWITCHES = {"em": "emph", "it": "emph", "itshape": "emph", "sl": "emph",
                  "bf": "textbf", "bfseries": "textbf", "sc": "textsc", "tt": "texttt",
                  "rm": None, "small": None, "footnotesize": None, "large": None,
                  "normalsize": None, "scriptsize": None}
BLOCK_ENVS = set(THEOREM_ENVS) | {
    "proof", "enumerate", "itemize", "description", "figure", "figure*", "table",
    "algorithm", "center", "quotation", "quote", "tcolorbox", "tabular", "minipage",
    "flushleft", "flushright",
}
BLOCK_CMDS = {"part", "chapter", "section", "subsection", "subsubsection", "paragraph", "par"}


def strip_corr_math(src: str) -> str:
    src = src.replace("\\corrcolor", "")
    out = []
    i = 0
    while True:
        j = src.find("\\corr{", i)
        if j < 0:
            out.append(src[i:])
            return "".join(out)
        out.append(src[i:j])
        k = j + len("\\corr")
        depth = 0
        m = k
        while m < len(src):
            if src[m] == "\\":
                m += 2
                continue
            if src[m] == "{":
                depth += 1
            elif src[m] == "}":
                depth -= 1
                if depth == 0:
                    break
            m += 1
        out.append("{" + src[k + 1:m] + "}")
        i = m + 1


def is_block(n) -> bool:
    if isinstance(n, ParBreak):
        return True
    if isinstance(n, Math):
        return n.display
    if isinstance(n, Raw):
        return True
    if isinstance(n, Env):
        return n.name in BLOCK_ENVS
    if isinstance(n, Cmd):
        return n.name in BLOCK_CMDS
    return False


def simplify(nodes: list) -> list:
    out: list = []
    for n in nodes:
        if isinstance(n, Env):
            n.body = simplify(n.body)
            if n.opt:
                n.opt = simplify(n.opt)
            if n.name == "corrblock":
                out.extend(n.body)
                continue
            out.append(n)
        elif isinstance(n, Cmd):
            n.args = [simplify(a) if isinstance(a, list) else a for a in n.args]
            if n.opt:
                n.opt = simplify(n.opt)
            if n.name in ("corr", "mathtitle"):
                out.extend(n.args[0])
            elif n.name == "texorpdfstring":
                out.extend(n.args[0])
            elif n.name in ("corrcolor", "color"):
                continue
            elif n.name in ("scalebox", "resizebox") and n.args and isinstance(n.args[-1], list):
                out.extend(n.args[-1])
            else:
                out.append(n)
        elif isinstance(n, Group):
            body = simplify(n.body)
            first = next((x for x in body if not (isinstance(x, Text) and not x.s.strip())), None)
            if isinstance(first, Cmd) and first.name in STYLE_SWITCHES and not first.args:
                rest = body[body.index(first) + 1:]
                target = STYLE_SWITCHES[first.name]
                if target:
                    out.append(Cmd(target, args=[rest]))
                else:
                    out.extend(rest)
            elif any(is_block(x) for x in body):
                out.extend(body)
            else:
                out.append(Group(body))
        elif isinstance(n, Math):
            n.src = strip_corr_math(n.src)
            out.append(n)
        else:
            out.append(n)
    # merge adjacent text
    merged: list = []
    for n in out:
        if isinstance(n, Text) and merged and isinstance(merged[-1], Text):
            merged[-1] = Text(merged[-1].s + n.s)
        else:
            merged.append(n)
    return merged


# --------------------------------------------------------------------------
# Inline rendering
# --------------------------------------------------------------------------
_ACCENT = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
           "=": "\u0304", ".": "\u0307", "H": "\u030b", "v": "\u030c", "c": "\u0327",
           "u": "\u0306", "k": "\u0328"}
SYMBOLS = {
    "ldots": "…", "dots": "…", "textellipsis": "…", "S": "§", "P": "¶", "LaTeX": "LaTeX",
    "TeX": "TeX", "quad": "\u2003", "qquad": "\u2003\u2003", ",": "\u202f", " ": " ",
    "-": "", "/": "", "@": "", "!": "", ">": " ", ":": " ", "i": "ı", "j": "ȷ", "ss": "ß",
    "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "l": "ł", "L": "Ł",
    "aa": "å", "AA": "Å", "textendash": "–", "textemdash": "—", "textquoteright": "’",
    "textquoteleft": "‘", "textbackslash": "&#92;", "copyright": "©", "dag": "†", "ddag": "‡",
    ";": "\u2004", "Return": "**return**",
}
DROP = {
    "noindent", "centering", "raggedright", "raggedleft", "newpage", "clearpage",
    "medskip", "bigskip", "smallskip", "vspace", "hspace", "setlength", "setcounter",
    "addtocounter", "bibliography", "bibliographystyle", "nocite", "SetAlgoLined",
    "DontPrintSemicolon", "label", "allowbreak", "qedhere", "protect", "hline", "toprule",
    "midrule", "bottomrule", "linebreak", "nolinebreak", "relax", "index",
    "phantomsection", "small", "footnotesize", "large", "Large", "normalsize", "scriptsize",
    "hfill", "vfill", "null", "leavevmode", "color", "corrcolor", "SetKwInOut", "SetKwInput",
}
TRANSPARENT = {"textrm", "textup", "textnormal", "textsf", "text", "mbox", "scalebox", "resizebox"}


_ESCAPES = str.maketrans({
    "&": "&amp;", "\\": "&#92;", "*": "\\*", "_": "\\_", "[": "&#91;", "]": "&#93;",
    "<": "&lt;", ">": "&gt;", "$": "&#36;", "|": "&#124;", "#": "&#35;",
})


def tex_text(s: str) -> str:
    """Typographic conversion and Markdown escaping of plain LaTeX text."""
    s = s.replace("---", "—").replace("--", "–")
    s = s.replace("``", "“").replace("''", "”").replace("`", "‘").replace("'", "’")
    s = s.replace("~", NBSP)
    return s.translate(_ESCAPES)


def _wrap(inner: str, left: str, right: str) -> str:
    m = re.match(r"^(\s*)(.*?)(\s*)$", inner, re.S)
    lead, core, trail = m.groups()
    if not core:
        return inner
    return f"{lead}{left}{core}{right}{trail}"


def _number_text(number: str, math: bool) -> str:
    """Render a label number; numbers may contain math, e.g. a \\tag{$\\ast$}."""
    if "$" in number:
        inner = number.replace("$", "")
        return inner if math else f"\\({inner}\\)"
    return number


def _math_refs(src: str, ctx: Context) -> str:
    def repl(m):
        kind, key = m.group(1), m.group(2)
        t = ctx.labels.get(key)
        if t is None:
            ctx.warn(f"unresolved \\{kind}{{{key}}} in math")
            return r"\text{??}"
        num = _number_text(t.number, True)
        text = f"({num})" if kind == "eqref" else num
        return rf"\href{{{ctx.url(t.page, t.anchor)}}}{{{text}}}"
    return re.sub(r"\\(eqref|ref)\{([^}]*)\}", repl, src)


def _inline_math(src: str, ctx: Context) -> str:
    src = _math_refs(src, ctx)
    src = re.sub(r"\s+", " ", src).strip()
    if ctx.in_table:
        src = src.replace("\\|", "\\Vert ").replace("|", "\\vert ")
    return f"\\({html_safe_math(src)}\\)"


def html_safe_math(src: str) -> str:
    """Write < and > as \\lt and \\gt, so math never looks like an HTML tag."""
    return src.replace("<", "\\lt ").replace(">", "\\gt ")


def _cite(cmd: Cmd, ctx: Context) -> str:
    keys = [k.strip() for k in cmd.args[0].split(",") if k.strip()]
    note = render_inline(cmd.opt, ctx) if cmd.opt else ""
    groups: list[tuple[str, list[tuple[str, str]]]] = []
    for key in keys:
        bc: Optional[Bibcite] = ctx.bibcites.get(key)
        if bc is None:
            ctx.warn(f"unknown citation {key}")
            groups.append(("??", [(key, "?")]))
            continue
        author = tex_text_inline(bc.author)
        if groups and groups[-1][0] == author:
            groups[-1][1].append((key, bc.year))
        else:
            groups.append((author, [(key, bc.year)]))
    parts = []
    for author, items in groups:
        if len(items) == 1:
            key, year = items[0]
            year_note = f"{year}, {note}" if note else year
            parts.append(f"[{author} ({year_note})]({ctx.link(ctx.refs_page, ref_anchor(key))})")
        else:
            years = ", ".join(f"[{y}]({ctx.link(ctx.refs_page, ref_anchor(k))})" for k, y in items)
            parts.append(f"{author} ({years}{', ' + note if note else ''})")
    return "; ".join(parts)


def tex_text_inline(latex: str) -> str:
    """Render a small LaTeX string (bib author names, titles) inline."""
    from .latex import parse
    return render_inline(simplify(parse(latex)), Context(labels={}, bibcites={}, page="index.md"))


def _accent(cmd: Cmd) -> str:
    arg = cmd.args[0]
    base = {"\\i": "i", "\\j": "j"}.get(arg, arg)
    return unicodedata.normalize("NFC", base + _ACCENT[cmd.name])


def render_inline(nodes: list, ctx: Context) -> str:
    text = "".join(_inline_node(n, ctx) for n in nodes)
    return re.sub(r"[ \t\n]{2,}", " ", text)


def _inline_node(n, ctx: Context) -> str:
    if isinstance(n, Text):
        return tex_text(n.s)
    if isinstance(n, Math):
        if n.display:
            return " " + _inline_math(n.src, ctx) + " "
        return _inline_math(n.src, ctx)
    if isinstance(n, Group):
        return render_inline(n.body, ctx)
    if isinstance(n, ParBreak):
        return " "
    if isinstance(n, Env):
        if n.name not in BLOCK_ENVS:
            ctx.unknown["env:" + n.name] += 1
        return render_inline(n.body, ctx)
    if isinstance(n, Raw):
        ctx.warn("TikZ picture inside running text is not shown")
        return ""
    assert isinstance(n, Cmd), n
    name = n.name
    if name in _ACCENT and len(name) == 1:
        return _accent(n)
    if name in ("emph", "textit"):
        return _wrap(render_inline(n.args[0], ctx), "*", "*")
    if name == "textbf":
        return _wrap(render_inline(n.args[0], ctx), "**", "**")
    if name == "underline":
        return _wrap(render_inline(n.args[0], ctx), "<u>", "</u>")
    if name == "textsc":
        return _wrap(render_inline(n.args[0], ctx), '<span class="sc">', "</span>")
    if name == "texttt":
        if all(isinstance(x, Text) for x in n.args[0]):
            raw = re.sub(r"\s+", " ", "".join(x.s for x in n.args[0]).replace("~", NBSP))
            core = raw.strip()
            if not core:
                return raw
            tick = "``" if "`" in core else "`"
            pad = " " if tick == "``" else ""
            return raw[:len(raw) - len(raw.lstrip())] + f"{tick}{pad}{core}{pad}{tick}" + \
                raw[len(raw.rstrip()):]
        inner = render_inline(n.args[0], ctx)
        if "\\(" in inner or "`" in inner:
            return _wrap(inner, "<code>", "</code>")
        plain = inner.replace("\\*", "*").replace("\\_", "_")
        return _wrap(plain, "`", "`")
    if name in TRANSPARENT:
        return render_inline(n.args[-1], ctx) if n.args else ""
    if name in ("ref", "eqref", "autoref", "pageref"):
        key = n.args[0]
        t = ctx.labels.get(key)
        if t is None:
            ctx.warn(f"unresolved \\{name}{{{key}}}")
            return "??"
        num = _number_text(t.number, False)
        text = f"({num})" if name == "eqref" else num
        return f"[{text}]({ctx.link(t.page, t.anchor)})"
    if name in ("cite", "citet", "citep"):
        return _cite(n, ctx)
    if name == "url":
        return f"<{n.args[0]}>"
    if name == "href":
        url = n.args[0].replace("\\%", "%").replace("\\#", "#").replace("\\_", "_").replace("\\&", "&")
        return f"[{render_inline(n.args[1], ctx)}]({url})"
    if name == "samplecodes":
        s = "The sample codes and test cases are available on GitHub"
        return s + (f" at <{ctx.coderepo}>." if ctx.coderepo else ".")
    if name == "\\":
        return "<br>"
    if name == "footnote":
        ctx.warn("footnote rendered inline")
        return " (" + render_inline(n.args[0], ctx) + ")"
    if name == "textcolor":
        return render_inline(n.args[1], ctx)
    if name in SYMBOLS:
        return SYMBOLS[name]
    if name in DROP:
        return ""
    if name in ("caption", "item"):
        return ""
    ctx.unknown[name] += 1
    return "".join(render_inline(a, ctx) for a in n.args if isinstance(a, list))


# --------------------------------------------------------------------------
# Blocks
# --------------------------------------------------------------------------
THEOREM_NAMES = {
    "theorem": "Theorem", "lemma": "Lemma", "definition": "Definition", "corollary": "Corollary",
    "proposition": "Proposition", "question": "Question", "problem": "Problem",
    "hardproblem": "Problem", "easyproblem": "Problem", "example": "Example", "remark": "Remark",
    "exercise": "Exercise", "convention": "Convention", "statement": "Statement", "fact": "Fact",
    "axiom": "Axiom", "notation": "Notation", "assumption": "Assumption",
}
THEOREM_TYPES = {"hardproblem": "problem", "easyproblem": "problem"}


def _paragraph(text: str) -> str:
    p = re.sub(r"[ \t\r\n]+", " ", text).strip()
    if not p:
        return ""
    m = re.match(r"^(\d+)\.(\s)", p)
    if m:
        p = m.group(1) + "\\." + p[m.end(1) + 1:]
    elif re.match(r"^[-+>=:](\s|$)", p):
        p = "\\" + p
    return p


def _indent(text: str, n: int = 4) -> str:
    pad = " " * n
    return "\n".join(pad + line if line.strip() else "" for line in text.split("\n"))


def _max_fence(text: str) -> int:
    best = 0
    for m in re.finditer(r"^[ \t]*(/{3,})", text, re.M):
        best = max(best, len(m.group(1)))
    return best


def _split_rows(src: str) -> list[str]:
    """Split an alignment body at top-level \\\\."""
    rows = []
    depth = 0
    env = 0
    start = 0
    i = 0
    while i < len(src):
        if src.startswith("\\begin{", i):
            env += 1
            i = src.index("}", i) + 1
            continue
        if src.startswith("\\end{", i):
            env -= 1
            i = src.index("}", i) + 1
            continue
        c = src[i]
        if c == "\\":
            if src[i + 1:i + 2] == "\\" and depth == 0 and env == 0:
                rows.append(src[start:i])
                i += 2
                start = i
                continue
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    rows.append(src[start:])
    if len(rows) > 1 and not rows[-1].strip():
        rows.pop()
    return rows


def _clean_math_lines(src: str) -> str:
    lines = [ln.strip() for ln in src.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _display(m: Math, ctx: Context) -> str:
    src = re.sub(r"\\label\{[^}]*\}", "", m.src)
    tags = {row: num for row, num, _ in m.tags if num is not None}
    anchors = [anchor for _, _, anchor in m.tags if anchor]
    env = m.env
    if env in (None, "equation*", "displaymath"):
        body = src
    elif env == "equation":
        body = src.strip()
        if 0 in tags:
            body = f"{body} \\tag{{{_number_text(tags[0], True)}}}"
    else:
        base = env.rstrip("*")
        rows = _split_rows(src)
        new_rows = []
        for k, row in enumerate(rows):
            row = row.strip()
            if k in tags:
                row = f"{row} \\tag{{{_number_text(tags[k], True)}}}"
            new_rows.append(row)
        body = f"\\begin{{{base}*}}\n" + "\\\\\n".join(new_rows) + f"\n\\end{{{base}*}}"
    body = html_safe_math(_math_refs(body, ctx))
    out = "$$\n" + _clean_math_lines(body) + "\n$$"
    if anchors:
        divs = "\n".join(f'<div id="{a}" class="eq-anchor"></div>' for a in anchors)
        out = divs + "\n\n" + out
    return out


def _theorem(env: Env, ctx: Context) -> str:
    body = render_blocks(env.body, ctx)
    fence = "/" * max(3, _max_fence(body) + 1)
    title = THEOREM_NAMES[env.name]
    if env.number:
        title += f" {env.number}"
    if env.opt:
        title += f" ({_paragraph(render_inline(env.opt, ctx))})"
    kind = THEOREM_TYPES.get(env.name, env.name)
    head = f"{fence} {kind} | {title}"
    if env.anchor:
        head += f"\n    attrs: {{id: {env.anchor}}}"
    return head + "\n\n" + (body + "\n\n" if body else "") + fence


def _proof(env: Env, ctx: Context) -> str:
    body = render_blocks(env.body, ctx)
    fence = "/" * max(3, _max_fence(body) + 1)
    title = _paragraph(render_inline(env.opt, ctx)) if env.opt else "Proof"
    head = f"{fence} details | {title}\n    type: proof\n    open: True"
    return head + "\n\n" + (body + "\n\n" if body else "") + fence


def _items(body: list) -> list[tuple[Optional[list], list]]:
    items: list = []
    for n in body:
        if isinstance(n, Cmd) and n.name == "item":
            items.append((n.opt, []))
        elif items:
            items[-1][1].append(n)
    return items


def _list(env: Env, ctx: Context) -> str:
    items = _items(env.body)
    labeled = any(opt is not None for opt, _ in items)
    out = []
    for k, (opt, body) in enumerate(items):
        content = render_blocks(body, ctx)
        if labeled:
            marker = "- "
            if opt is not None:
                label = _paragraph(render_inline(opt, ctx))
                content = f"**{label}** " + content if not content.startswith(("$$", "<", "/")) \
                    else f"**{label}**\n\n" + content
        else:
            marker = f"{k + 1}. " if env.name == "enumerate" else "- "
        first, _, rest = content.partition("\n")
        item = marker + first
        if rest:
            item += "\n" + _indent(rest)
        out.append(item)
    text = "\n\n".join(out)
    if labeled:
        text = _html_block("div.labeled-list", text)
    return text


def _html_block(selector: str, body: str, markdown: Optional[str] = None) -> str:
    """A pymdownx.blocks.html block; unlike md_in_html it also works inside list items."""
    fence = "/" * max(3, _max_fence(body) + 1)
    head = f"{fence} html | {selector}"
    if markdown:
        head += f"\n    markdown: {markdown}"
    return head + "\n\n" + (body + "\n\n" if body else "") + fence


def _extract_caption(nodes: list) -> tuple[Optional[list], list]:
    """Find the first \\caption at any depth; return it and the nodes without it."""
    caption = None
    out = []
    for n in nodes:
        if caption is None and isinstance(n, Cmd) and n.name == "caption":
            caption = n.args[0]
            continue
        if caption is None and isinstance(n, (Env, Group)):
            cap, rest = _extract_caption(n.body)
            if cap is not None:
                caption = cap
                n = Env(n.name, n.opt, n.args, rest, n.number, n.anchor) if isinstance(n, Env) else Group(rest)
        out.append(n)
    return caption, out


def _image_md(path_docs: str, ctx: Context, width: Optional[str], alt: str = "") -> str:
    style = f'{{ style="width: {width}" }}' if width else ""
    return f"![{alt}]({ctx.link(path_docs)}){style}"


def _alt_text(caption: Optional[list]) -> str:
    """Plain text of a caption, for the image's alternative text."""
    if not caption:
        return ""
    md = render_inline(caption, Context(labels={}, bibcites={}, page="index.md"))
    md = re.sub(r"\\\((.*?)\\\)", lambda m: re.sub(r"\\[A-Za-z]+|[{}^_\\]", "", m.group(1)), md)
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"&#\d+;|&\w+;|[*`\\\[\]<>]", "", md)
    return re.sub(r"\s+", " ", md).strip()


def _width(opt) -> Optional[str]:
    if not opt:
        return None
    text = "".join(x.s for x in opt if isinstance(x, Text))
    m = re.search(r"width\s*=\s*([0-9.]+)\s*$", text.split(",")[0]) or \
        re.search(r"width\s*=\s*([0-9.]+)", text)
    if m:
        frac = float(m.group(1))
        if frac <= 1:
            return f"{round(frac * 100)}%"
    return None


def _figure(env: Env, ctx: Context) -> str:
    images: list[str] = []
    extra: list = []
    caption, body = _extract_caption(env.body)
    alt = _alt_text(caption)

    def walk(nodes):
        for n in nodes:
            if isinstance(n, Cmd) and n.name == "includegraphics":
                path = ctx.image(n.args[0])
                if path is None:
                    ctx.warn(f"missing image {n.args[0]}")
                else:
                    images.append(_image_md(path, ctx, _width_raw(n), alt))
            elif isinstance(n, Raw):
                path = ctx.tikz(n.src)
                if path is None:
                    ctx.warn("TikZ picture without SVG")
                else:
                    images.append(_image_md(path, ctx, "60%", alt))
            elif isinstance(n, (Env, Group)) and not (isinstance(n, Env) and n.name in BLOCK_ENVS
                                                       and n.name not in ("center", "minipage")):
                walk(n.body)
            elif isinstance(n, Cmd) and n.name in ("label", "centering", "hfill", "vspace", "hspace",
                                                    "small", "footnotesize"):
                continue
            else:
                extra.append(n)

    walk(body)
    parts = list(images)
    leftover = render_blocks(extra, ctx)
    if leftover:
        parts.append(leftover)
    if caption is not None:
        cap = _paragraph(render_inline(caption, ctx))
        parts.append(_html_block("figcaption", f"Figure {env.number}: {cap}", markdown="inline"))
    selector = "figure" + (f"#{env.anchor}" if env.anchor else "")
    return _html_block(selector, "\n\n".join(parts))


def _width_raw(cmd: Cmd) -> Optional[str]:
    return _width(cmd.opt)


def _tabular(env: Env, ctx: Context) -> str:
    spec = re.sub(r"[^lcrp]", "", env.args[0]) if env.args else ""
    rows: list[list[list]] = [[[]]]
    for n in env.body:
        if isinstance(n, Text):
            parts = n.s.split("&")
            for k, part in enumerate(parts):
                if k:
                    rows[-1].append([])
                rows[-1][-1].append(Text(part))
        elif isinstance(n, Cmd) and n.name == "\\":
            rows.append([[]])
        elif isinstance(n, Cmd) and n.name in ("hline", "toprule", "midrule", "bottomrule"):
            continue
        else:
            rows[-1][-1].append(n)
    ctx.in_table = True
    try:
        table = [[_paragraph(render_inline(c, ctx)) for c in row] for row in rows]
    finally:
        ctx.in_table = False
    table = [r for r in table if any(c for c in r)]
    if not table:
        return ""
    ncol = max(len(r) for r in table)
    table = [r + [""] * (ncol - len(r)) for r in table]
    align = {"l": ":--", "c": ":-:", "r": "--:", "p": ":--"}
    sep = [align.get(spec[k], "---") if k < len(spec) else "---" for k in range(ncol)]
    lines = ["| " + " | ".join(table[0]) + " |", "| " + " | ".join(sep) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in table[1:]]
    return "\n".join(lines)


def _table(env: Env, ctx: Context) -> str:
    caption, body_nodes = _extract_caption(env.body)
    parts = []
    if caption is not None:
        cap = _paragraph(render_inline(caption, ctx))
        parts.append(f"Table {env.number}: {cap}\n{{: .table-caption }}")
    body = render_blocks(body_nodes, ctx)
    if body:
        parts.append(body)
    selector = "div.table-wrap" + (f"#{env.anchor}" if env.anchor else "")
    return _html_block(selector, "\n\n".join(parts))


# --------------------------------------------------------------------------
# algorithm2e
# --------------------------------------------------------------------------
_ALGO_BLOCKS = {
    "While": ("while", "do"), "For": ("for", "do"), "ForEach": ("foreach", "do"),
    "ForAll": ("forall", "do"), "If": ("if", "then"), "uIf": ("if", "then"),
}
_ALGO_KW = {"KwData": "Data:", "KwResult": "Result:", "KwIn": "Input:", "KwOut": "Output:"}


def _algo_block(nodes: list, ctx: Context) -> str:
    return _html_block("div.algo-block", "\n\n".join(_algo_lines(nodes, ctx)))


def _algo_lines(nodes: list, ctx: Context) -> list[str]:
    out: list[str] = []
    buf: list = []

    def flush():
        if buf:
            p = _paragraph(render_inline(buf, ctx))
            if p:
                out.append(p)
            buf.clear()

    for n in nodes:
        if isinstance(n, ParBreak) or (isinstance(n, Cmd) and n.name in ("\\", ";")):
            flush()
        elif isinstance(n, Math) and n.display:
            flush()
            out.append(_display(n, ctx))
        elif isinstance(n, Group):
            flush()
            out.extend(_algo_lines(n.body, ctx))
        elif isinstance(n, Cmd) and n.name in _ALGO_BLOCKS:
            flush()
            kw, kw2 = _ALGO_BLOCKS[n.name]
            out.append(f"**{kw}** {_paragraph(render_inline(n.args[0], ctx))} **{kw2}**")
            out.append(_algo_block(n.args[1], ctx))
            if n.name != "uIf":
                out.append("**end**")
        elif isinstance(n, Cmd) and n.name in ("ElseIf", "uElseIf"):
            flush()
            out.append(f"**else if** {_paragraph(render_inline(n.args[0], ctx))} **then**")
            out.append(_algo_block(n.args[1], ctx))
            if n.name == "ElseIf":
                out.append("**end**")
        elif isinstance(n, Cmd) and n.name in ("Else", "uElse"):
            flush()
            out.append("**else**")
            out.append(_algo_block(n.args[0], ctx))
            if n.name == "Else":
                out.append("**end**")
        elif isinstance(n, Cmd) and n.name == "eIf":
            flush()
            out.append(f"**if** {_paragraph(render_inline(n.args[0], ctx))} **then**")
            out.append(_algo_block(n.args[1], ctx))
            out.append("**else**")
            out.append(_algo_block(n.args[2], ctx))
            out.append("**end**")
        elif isinstance(n, Cmd) and n.name in ("lIf", "lFor", "lWhile", "lForEach"):
            flush()
            kw, kw2 = {"lIf": ("if", "then"), "lFor": ("for", "do"), "lWhile": ("while", "do"),
                       "lForEach": ("foreach", "do")}[n.name]
            out.append(f"**{kw}** {_paragraph(render_inline(n.args[0], ctx))} **{kw2}** "
                       f"{_paragraph(render_inline(n.args[1], ctx))}")
        elif isinstance(n, Cmd) and n.name == "lElse":
            flush()
            out.append(f"**else** {_paragraph(render_inline(n.args[0], ctx))}")
        elif isinstance(n, Cmd) and n.name == "Repeat":
            flush()
            out.append("**repeat**")
            out.append(_algo_block(n.args[1], ctx))
            out.append(f"**until** {_paragraph(render_inline(n.args[0], ctx))}")
        elif isinstance(n, Cmd) and n.name in _ALGO_KW:
            flush()
            out.append(f"**{_ALGO_KW[n.name]}** {_paragraph(render_inline(n.args[0], ctx))}")
        elif isinstance(n, Cmd) and n.name == "KwRet":
            flush()
            out.append(f"**return** {_paragraph(render_inline(n.args[0], ctx))}")
        elif isinstance(n, Cmd) and n.name in ("tcc", "tcp"):
            buf.append(Text(" /* "))
            buf.extend(n.args[0])
            buf.append(Text(" */"))
        elif isinstance(n, Cmd) and n.name in ("caption", "label", "SetAlgoLined",
                                                "DontPrintSemicolon"):
            continue
        else:
            buf.append(n)
    flush()
    return out


def _algorithm(env: Env, ctx: Context) -> str:
    caption, body_nodes = _extract_caption(env.body)
    head = f"**Algorithm {env.number}:**"
    if caption is not None:
        head += " " + _paragraph(render_inline(caption, ctx))
    body = "\n\n".join([f"{head}\n{{: .algorithm-caption }}"] + _algo_lines(body_nodes, ctx))
    selector = "div.algorithm" + (f"#{env.anchor}" if env.anchor else "")
    return _html_block(selector, body)


# --------------------------------------------------------------------------
def _heading(cmd: Cmd, ctx: Context, level: int) -> str:
    title = _paragraph(render_inline(cmd.args[0], ctx))
    if cmd.number and not cmd.star:
        title = f"{cmd.number} {title}"
    attr = f" {{#{cmd.anchor}}}" if getattr(cmd, "anchor", None) else ""
    return "#" * level + " " + title + attr


def render_blocks(nodes: list, ctx: Context) -> str:
    blocks: list[str] = []
    buf: list = []

    def flush():
        if buf:
            p = _paragraph(render_inline(buf, ctx))
            if p:
                blocks.append(p)
            buf.clear()

    for n in nodes:
        if not is_block(n):
            buf.append(n)
            continue
        flush()
        if isinstance(n, ParBreak):
            continue
        if isinstance(n, Math):
            blocks.append(_display(n, ctx))
        elif isinstance(n, Raw):
            path = ctx.tikz(n.src)
            if path:
                blocks.append(_html_block("figure", _image_md(path, ctx, "60%")))
            else:
                ctx.warn("TikZ picture without SVG")
        elif isinstance(n, Cmd):
            if n.name == "subsection":
                blocks.append(_heading(n, ctx, 2))
            elif n.name == "subsubsection":
                blocks.append(_heading(n, ctx, 3))
            elif n.name == "paragraph":
                blocks.append(_heading(n, ctx, 4))
            elif n.name == "par":
                pass
            else:
                ctx.warn(f"unexpected \\{n.name} inside a page")
                blocks.append(_heading(n, ctx, 2))
        elif isinstance(n, Env):
            name = n.name
            if name in THEOREM_NAMES:
                blocks.append(_theorem(n, ctx))
            elif name == "proof":
                blocks.append(_proof(n, ctx))
            elif name in ("enumerate", "itemize", "description"):
                text = _list(n, ctx)
                if text:
                    blocks.append(text)
            elif name in ("figure", "figure*"):
                blocks.append(_figure(n, ctx))
            elif name == "table":
                blocks.append(_table(n, ctx))
            elif name == "tabular":
                blocks.append(_tabular(n, ctx))
            elif name == "algorithm":
                blocks.append(_algorithm(n, ctx))
            elif name in ("quotation", "quote"):
                inner = render_blocks(n.body, ctx)
                blocks.append("\n".join("> " + ln if ln else ">" for ln in inner.split("\n")))
            elif name == "center":
                inner = render_blocks(n.body, ctx)
                blocks.append(_html_block("div.center", inner))
            elif name == "tcolorbox":
                inner = render_blocks(n.body, ctx)
                blocks.append(_html_block("div.tcolorbox", inner))
            else:
                inner = render_blocks(n.body, ctx)
                if inner:
                    blocks.append(inner)
    flush()
    return "\n\n".join(_separate_lists([b for b in blocks if b]))


_LIST_START = re.compile(r"^(\d+\.|[-*+]) ")


def _separate_lists(blocks: list[str]) -> list[str]:
    """Markdown merges a list into the list right before it; an HTML comment ends a list."""
    out: list[str] = []
    for b in blocks:
        if out and _LIST_START.match(b) and _LIST_START.match(out[-1].split("\n")[0]):
            out.append("<!-- -->")
        out.append(b)
    return out
