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


def test_nested_caption_is_numbered_and_floats_are_checked():
    from ecm_web.book import Numberer
    from ecm_web.builddata import Label
    from ecm_web.latex import parse
    from ecm_web.render import simplify
    tree = simplify(parse("\\chapter{A}\\section{S}\\begin{figure}\\begin{center}X\\caption{C}\\label{F1}"
                          "\\end{center}\\end{figure}\\begin{figure}\\caption{D}\\label{F2}\\end{figure}"))
    n = Numberer({"F1": Label("1.1", "figure.1.1", ""), "F2": Label("1.2", "figure.1.2", "")})
    n.page = "p.md"
    n.walk(tree)
    figs = [x for x in tree if getattr(x, "name", None) == "figure"]
    assert [f.number for f in figs] == ["1.1", "1.2"]
    assert n.mismatches == []
    assert n.floats == [("figure", "1.1"), ("figure", "1.2")]


def test_float_count_mismatch_with_aux_is_reported(tmp_path):
    src = make_src(tmp_path)
    (src / "chA.tex").write_text(CHA.replace("\\section{Exercises}",
                                             "\\begin{figure}\\caption{Un}\\end{figure}\n\\section{Exercises}"))
    (src / "chA.aux").write_text(AUX_A + r"\@writefile{lof}{\contentsline {figure}{\numberline {0.2}{\ignorespaces Un}}{1}{figure.0.2}}" "\n")
    report = build_book(src, src, tmp_path / "out", tmp_path / "base.toml")
    assert any("figure" in m and "0.2" in m for m in report.mismatches)


def test_chapter_index_lists_numbered_sections(tmp_path):
    src = make_src(tmp_path)
    build_book(src, src, tmp_path / "out", tmp_path / "base.toml")
    index = (tmp_path / "out" / "docs" / "ch00" / "index.md").read_text()
    assert "- [0.1 One](01-one.md)" in index


def test_unknown_commands_in_preface_and_bibliography_are_reported(tmp_path):
    src = make_src(tmp_path)
    (src / "preface.tex").write_text("\\chapter*{Preface}\nHello \\prefacefoo{x}.\n")
    (src / "chB.bbl").write_text(BBL_B.replace("{\\em Things}", "{\\em Things} \\bibfoo{y}"))
    report = build_book(src, src, tmp_path / "out", tmp_path / "base.toml")
    assert "prefacefoo" in report.unknown and "bibfoo" in report.unknown


def test_chapter_index_keeps_intro_list_and_section_list_apart(tmp_path):
    import markdown
    src = make_src(tmp_path)
    (src / "chA.tex").write_text(CHA.replace("Intro text.", "Intro text.\n\\begin{enumerate}\\item first\\item second\\end{enumerate}"))
    build_book(src, src, tmp_path / "out", tmp_path / "base.toml")
    index = (tmp_path / "out" / "docs" / "ch00" / "index.md").read_text()
    html = markdown.Markdown(extensions=["attr_list", "md_in_html"]).convert(index)
    assert "<h2>Contents</h2>" in html or '<h2 id="contents">Contents</h2>' in html
    intro_list = html[html.index("<ol>"):html.index("</ol>")]
    assert "0.1 One" not in intro_list
    assert html.index("</ol>") < html.index("Contents") < html.index("0.1 One")


def test_home_page_has_no_cover_image(tmp_path):
    src = make_src(tmp_path)
    (src / "Figures").mkdir()
    (src / "Figures" / "mountain.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (src / "main.tex").write_text(MAIN.replace("\\author{A. Author\\\\\\vspace{1cm}}",
                                               "\\author{A. Author\\\\\\vspace{1cm}\n\\includegraphics[scale=0.6]{Figures/mountain.png}}"))
    build_book(src, src, tmp_path / "out", tmp_path / "base.toml")
    home = (tmp_path / "out" / "docs" / "index.md").read_text()
    assert "A. Author" in home
    assert "mountain" not in home and "![" not in home
