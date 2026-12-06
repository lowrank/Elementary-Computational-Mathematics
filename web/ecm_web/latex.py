"""A small parser for the LaTeX subset used by the book.

The parser turns source text into a list of nodes.  Math is kept as raw TeX
(MathJax renders it), everything else becomes a tree of commands,
environments, groups and text.  Each command's arguments are read according
to ``SIGNATURES``; a command that is not listed takes no arguments (a
following ``{...}`` becomes a ``Group``), and the renderer reports it.

Signature characters: ``*`` optional star, ``[`` optional argument (parsed),
``{`` mandatory argument (parsed), ``r`` mandatory argument kept as a raw
string (labels, keys, URLs, file names, column specs).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Union


@dataclass
class Text:
    s: str


@dataclass
class ParBreak:
    pass


@dataclass
class Math:
    display: bool
    env: Optional[str]
    src: str
    # Filled in by the numbering pass: one entry per output row that gets a
    # number, (row index, number, anchor); and the labels it defines.
    tags: list = field(default_factory=list)


@dataclass
class Raw:
    """An environment whose body is kept verbatim (TikZ pictures)."""

    env: str
    src: str
    opt: Optional[str] = None


@dataclass
class Group:
    body: list


@dataclass
class Cmd:
    name: str
    star: bool = False
    opt: Optional[list] = None
    args: list = field(default_factory=list)
    # Filled in by the numbering pass (sectioning commands).
    number: Optional[str] = None
    anchor: Optional[str] = None


@dataclass
class Env:
    name: str
    opt: Optional[list] = None
    args: list = field(default_factory=list)
    body: list = field(default_factory=list)
    # Filled in by the numbering pass.
    number: Optional[str] = None
    anchor: Optional[str] = None


Node = Union[Text, ParBreak, Math, Raw, Group, Cmd, Env]

MATH_ENVS = {
    "equation", "equation*", "align", "align*", "eqnarray", "eqnarray*",
    "gather", "gather*", "multline", "multline*", "displaymath", "flalign", "flalign*",
}
RAW_ENVS = {"tikzpicture"}

SIGNATURES = {
    # structure
    "part": "*[{", "chapter": "*[{", "section": "*[{", "subsection": "*[{",
    "subsubsection": "*[{", "paragraph": "*[{",
    # text style
    "emph": "{", "textbf": "{", "textit": "{", "texttt": "{", "textsc": "{",
    "textrm": "{", "textup": "{", "textsf": "{", "textnormal": "{", "underline": "{",
    "text": "{", "mbox": "{", "footnote": "[{",
    # references
    "label": "r", "ref": "r", "eqref": "r", "pageref": "r", "autoref": "r",
    "cite": "[r", "citet": "[r", "citep": "[r", "nocite": "r",
    "url": "r", "href": "r{",
    # floats
    "caption": "[{", "includegraphics": "[r",
    # lists
    "item": "[",
    # review markup and pdf strings
    "corr": "{", "texorpdfstring": "{{", "mathtitle": "{",
    # colour
    "color": "r", "textcolor": "r{",
    # spacing / layout (dropped)
    "vspace": "*r", "hspace": "*r", "setlength": "rr", "setcounter": "rr",
    "addtocounter": "rr", "bibliography": "r", "bibliographystyle": "r",
    "scalebox": "r{", "resizebox": "rr{",
    # algorithm2e
    "KwData": "{", "KwResult": "{", "KwIn": "{", "KwOut": "{", "KwRet": "{",
    "While": "{{", "For": "{{", "ForEach": "{{", "ForAll": "{{", "If": "{{",
    "uIf": "{{", "ElseIf": "{{", "uElseIf": "{{", "Else": "{", "uElse": "{",
    "eIf": "{{{", "lIf": "{{", "lElse": "{", "lFor": "{{", "lWhile": "{{",
    "lForEach": "{{", "Repeat": "{{", "tcc": "{", "tcp": "{", "tcc*": "{",
    "SetKwInOut": "{{", "SetKwInput": "{{",
}
ACCENTS = set("'\"`^~=.Hvcuk")

_COMMENT = re.compile(r"%[^\n]*(\n[ \t]*|$)")


def strip_comments(src: str) -> str:
    """Remove ``%`` comments with TeX semantics.

    The comment, its end of line and the next line's leading blanks vanish;
    a following blank line still ends the paragraph.
    """
    out = []
    i = 0
    while True:
        m = _COMMENT.search(src, i)
        if not m:
            out.append(src[i:])
            break
        start = m.start()
        # count backslashes in front of %: odd means an escaped percent sign
        k = start - 1
        nb = 0
        while k >= 0 and src[k] == "\\":
            nb += 1
            k -= 1
        if nb % 2 == 1:
            out.append(src[i:start + 1])
            i = start + 1
            continue
        out.append(src[i:start])
        end = m.end()
        if end < len(src) and src[end] == "\n":
            out.append("\n")
        i = end
    return "".join(out)


class ParseError(Exception):
    pass


class _Parser:
    def __init__(self, s: str):
        self.s = s
        self.i = 0

    # -- helpers -----------------------------------------------------------
    def peek(self, k: int = 0) -> str:
        j = self.i + k
        return self.s[j] if j < len(self.s) else ""

    def skip_spaces(self, newline: bool = True) -> None:
        """Skip blanks and at most one newline (never a paragraph break)."""
        s = self.s
        seen_nl = False
        j = self.i
        while j < len(s):
            c = s[j]
            if c in " \t":
                j += 1
            elif c == "\n" and newline and not seen_nl:
                # a newline followed by a blank line is a paragraph break
                k = j + 1
                while k < len(s) and s[k] in " \t":
                    k += 1
                if k < len(s) and s[k] == "\n":
                    break
                seen_nl = True
                j += 1
            else:
                break
        self.i = j

    def read_balanced(self, open_: str, close: str) -> str:
        """Read from an opening delimiter to its match; return the inside."""
        s = self.s
        assert s[self.i] == open_
        depth = 0
        braces = 0          # brace depth inside an optional argument
        j = self.i
        while j < len(s):
            c = s[j]
            if c == "\\":
                j += 2
                continue
            if open_ == "[" and braces and c not in "{}":
                j += 1
                continue
            if c == "$" and open_ == "[":
                # skip inline math inside optional arguments
                k = j + 1
                while k < len(s) and not (s[k] == "$" and s[k - 1] != "\\"):
                    k += 1
                j = k + 1
                continue
            if c == "{" and open_ == "[":
                braces += 1
            elif c == "}" and open_ == "[":
                braces -= 1
            elif c == open_:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    inner = s[self.i + 1:j]
                    self.i = j + 1
                    return inner
            j += 1
        raise ParseError(f"unbalanced {open_} at {self.i}: {s[self.i:self.i+60]!r}")

    def read_brace_raw(self) -> str:
        self.skip_spaces()
        if self.peek() != "{":
            # a single token
            if self.peek() == "\\":
                m = re.match(r"\\([A-Za-z]+|.)", self.s[self.i:])
                self.i += m.end()
                return m.group(0)
            c = self.peek()
            self.i += 1
            return c
        return self.read_balanced("{", "}")

    def read_arg(self) -> list:
        self.skip_spaces()
        if self.peek() == "{":
            return parse(self.read_balanced("{", "}"))
        if self.peek() == "\\":
            return [self.parse_command()]
        c = self.peek()
        self.i += 1
        return [Text(c)]

    def read_opt(self) -> Optional[list]:
        save = self.i
        self.skip_spaces()
        if self.peek() == "[":
            return parse(self.read_balanced("[", "]"))
        self.i = save
        return None

    def read_signature(self, sig: str):
        star = False
        opt = None
        args = []
        for ch in sig:
            if ch == "*":
                if self.peek() == "*":
                    star = True
                    self.i += 1
            elif ch == "[":
                o = self.read_opt()
                if opt is None:
                    opt = o
            elif ch == "{":
                args.append(self.read_arg())
            elif ch == "r":
                args.append(self.read_brace_raw())
        return star, opt, args

    # -- main loop ---------------------------------------------------------
    def parse_nodes(self, end_env: Optional[str] = None) -> list:
        out: list = []
        buf: list[str] = []
        s = self.s

        def flush():
            if buf:
                out.append(Text("".join(buf)))
                buf.clear()

        while self.i < len(s):
            c = s[self.i]
            if c == "\\":
                if s.startswith("\\end{", self.i) and end_env is not None:
                    m = re.match(r"\\end\{([^}]*)\}", s[self.i:])
                    if m.group(1) != end_env:
                        raise ParseError(
                            f"\\end{{{m.group(1)}}} closes \\begin{{{end_env}}} near {s[self.i-80:self.i]!r}")
                    self.i += m.end()
                    flush()
                    return out
                if s.startswith("\\[", self.i):
                    flush()
                    j = s.find("\\]", self.i + 2)
                    out.append(Math(True, None, s[self.i + 2:j]))
                    self.i = j + 2
                    continue
                if s.startswith("\\(", self.i):
                    flush()
                    j = s.find("\\)", self.i + 2)
                    out.append(Math(False, None, s[self.i + 2:j]))
                    self.i = j + 2
                    continue
                if self.peek(1) in "$%&#_{}":
                    buf.append(self.peek(1))
                    self.i += 2
                    continue
                flush()
                out.append(self.parse_command())
            elif c == "{":
                flush()
                out.append(Group(parse(self.read_balanced("{", "}"))))
            elif c == "}":
                raise ParseError(f"unbalanced }} near {s[max(0,self.i-80):self.i]!r}")
            elif c == "$":
                flush()
                if s.startswith("$$", self.i):
                    j = s.find("$$", self.i + 2)
                    out.append(Math(True, None, s[self.i + 2:j]))
                    self.i = j + 2
                else:
                    j = self.i + 1
                    while j < len(s) and not (s[j] == "$" and s[j - 1] != "\\"):
                        j += 1
                    out.append(Math(False, None, s[self.i + 1:j]))
                    self.i = j + 1
            elif c == "\n":
                k = self.i + 1
                while k < len(s) and s[k] in " \t":
                    k += 1
                if k < len(s) and s[k] == "\n":
                    flush()
                    while k < len(s) and s[k] in " \t\n":
                        k += 1
                    out.append(ParBreak())
                    self.i = k
                else:
                    buf.append("\n")
                    self.i += 1
            else:
                buf.append(c)
                self.i += 1
        if end_env is not None:
            raise ParseError(f"missing \\end{{{end_env}}}")
        flush()
        return out

    def parse_command(self) -> Node:
        s = self.s
        m = re.match(r"\\([A-Za-z]+\*?|.)", s[self.i:])
        name = m.group(1)
        if name.endswith("*") and name[:-1] in SIGNATURES and "*" in SIGNATURES[name[:-1]]:
            name = name[:-1]
            self.i += m.end() - 1
        else:
            self.i += m.end()
        if name == "begin":
            return self.parse_env()
        if name in ACCENTS and len(name) == 1:
            arg = self.read_brace_raw()
            return Cmd(name, args=[arg])
        if name[0].isalpha():
            self.skip_spaces()
        sig = SIGNATURES.get(name, "")
        star, opt, args = self.read_signature(sig)
        return Cmd(name, star, opt, args)

    def parse_env(self) -> Node:
        name = self.read_brace_raw()
        s = self.s
        if name in MATH_ENVS:
            end = f"\\end{{{name}}}"
            j = s.find(end, self.i)
            if j < 0:
                raise ParseError(f"missing {end}")
            src = s[self.i:j]
            self.i = j + len(end)
            return Math(True, name, src)
        if name in RAW_ENVS:
            end = f"\\end{{{name}}}"
            j = s.find(end, self.i)
            src = s[self.i:j]
            self.i = j + len(end)
            return Raw(name, src)
        sig = ENV_SIGNATURES.get(name, "")
        _, opt, args = self.read_signature(sig)
        body = self.parse_nodes(end_env=name)
        return Env(name, opt, args, body)


THEOREM_ENVS = [
    "theorem", "lemma", "definition", "corollary", "proposition", "question",
    "problem", "hardproblem", "easyproblem", "example", "remark", "exercise",
    "convention", "statement", "fact", "axiom", "notation", "assumption",
]
ENV_SIGNATURES = {name: "[" for name in THEOREM_ENVS}
ENV_SIGNATURES.update({
    "proof": "[", "figure": "[", "figure*": "[", "table": "[", "algorithm": "[",
    "tcolorbox": "[", "tabular": "r", "minipage": "[r",
})


def parse(src: str) -> list:
    """Parse comment-free LaTeX into nodes (call strip_comments first)."""
    if "%" in src and _COMMENT.search(src):
        src = strip_comments(src)
    return _Parser(src).parse_nodes()
