from pathlib import Path

from ecm_web.book import build_book

MAIN = r"""
\newcommand{\bx}{\mathbf x}
\newcommand{\coderepo}{}
\title{Test Book}
\subtitle{Sub}
\author{A. Author\\\vspace{1cm}}
\affil{Dept,\\Univ}
\begin{document}
\frontmatter
\include{preface}
\mainmatter
\part{First}
\include{chA}
\part{Second}
\include{chB}
\part{Empty}
\include{stub}
\end{document}
"""
CHA = r"""\setcounter{chapter}{-1}
\chapter{Alpha}\label{Ch: A}
Intro text.
\section{One}\label{Sec: A1}
\begin{theorem}[Named]\label{Thm: A}
Statement.
\end{theorem}
\begin{equation}\label{EQ: A}
x = 1
\end{equation}
\subsection{Sub}\label{SSec: A11}
\begin{remark} R. \end{remark}
\section{Exercises}
\begin{problem}\label{Prb: A} P. \end{problem}
\bibliographystyle{apalike}
\bibliography{chA}
"""
CHB = r"""\chapter{Beta}
\section{Two}
See Theorem~\ref{Thm: A}, \eqref{EQ: A}, Problem~\ref{Prb: A} and \cite{k1}.
"""
AUX_A = r"""
\newlabel{Ch: A}{{0}{1}{Alpha}{chapter.0}{}}
\newlabel{Sec: A1}{{0.1}{1}{One}{section.0.1}{}}
\newlabel{Thm: A}{{0.1.1}{1}{}{theorem.0.1.1}{}}
\newlabel{EQ: A}{{0.1}{1}{}{equation.0.1}{}}
\newlabel{SSec: A11}{{0.1.1}{1}{Sub}{subsection.0.1.1}{}}
\newlabel{Prb: A}{{0.2.1}{2}{}{theorem.0.2.1}{}}
"""
AUX_B = r"""
\bibcite{k1}{{1}{2001}{{Knuth}}{{}}}
"""
BBL_B = r"""\begin{thebibliography}{}
\bibitem[Knuth, 2001]{k1}
Knuth, D. (2001).
\newblock {\em Things}.
\end{thebibliography}
"""


def make_src(tmp: Path) -> Path:
    src = tmp / "src"
    src.mkdir()
    (src / "main.tex").write_text(MAIN)
    (src / "preface.tex").write_text("\\chapter*{Preface}\nHello.\n")
    (src / "chA.tex").write_text(CHA)
    (src / "chB.tex").write_text(CHB)
    (src / "stub.tex").write_text("\\chapter{Stub}\n")
    (src / "chA.aux").write_text(AUX_A)
    (src / "chB.aux").write_text(AUX_B)
    (src / "chB.bbl").write_text(BBL_B)
    (tmp / "base.toml").write_text('[project]\nsite_name = "T"\n#@NAV@\n')
    return src


def test_build_book_pages_links_and_numbers(tmp_path):
    src = make_src(tmp_path)
    out = tmp_path / "out"
    report = build_book(src, src, out, tmp_path / "base.toml")
    docs = out / "docs"
    assert report.mismatches == []
    assert report.missing_labels == []
    assert (docs / "ch00" / "index.md").is_file()
    one = (docs / "ch00" / "01-one.md").read_text()
    assert one.startswith("# 0.1 One\n")
    assert "/// theorem | Theorem 0.1.1 (Named)" in one
    assert "\\tag{0.1}" in one and 'id="eq-0-1"' in one
    assert "## 0.1.1 Sub {#sec-0-1-1}" in one
    assert "/// remark | Remark 0.1.2" in one
    two = (docs / "ch01" / "01-two.md").read_text()
    assert "Theorem\u00a0[0.1.1](../ch00/01-one.md#thm-0-1-1)" in two
    assert "[(0.1)](../ch00/01-one.md#eq-0-1)" in two
    assert "Problem\u00a0[0.2.1](../ch00/02-exercises.md#thm-0-2-1)" in two
    assert "[Knuth (2001)](references.md#ref-k1)" in two
    refs = (docs / "ch01" / "references.md").read_text()
    assert "Knuth, D. (2001). *Things*." in refs and "{: #ref-k1 .bib-entry }" in refs
    assert not (docs / "ch02").exists()          # the empty chapter has no pages
    config = (out / "zensical.toml").read_text()
    assert '"Part I: First"' in config and '"Part II: Second"' in config
    assert "Empty" not in config
    assert '{ "0.1 One" = "ch00/01-one.md" }' in config
    home = (docs / "index.md").read_text()
    assert home.startswith("# Test Book")
    assert "Hello." in home
    assert "- [0 Alpha](ch00/index.md)" in home


def test_slugify_transliterates():
    from ecm_web.book import slugify
    assert slugify("Nyström Method") == "nystrom-method"
    assert slugify("Klein’s Inequality") == "kleins-inequality"
    assert slugify("Padé Approximation") == "pade-approximation"
