from ecm_web.builddata import mathjax_macros, parse_aux, parse_bbl


AUX = r"""
\relax
\newlabel{Lem: 3-Ric-Ext-Exp}{{3.1.1}{92}{}{theorem.3.1.1}{}}
\newlabel{FIG: EXTRAPO}{{3.1}{92}{Extrapolation with $15$ {nodes}}{figure.3.1}{}}
\bibcite{aitken1927xxv}{{1}{1927}{{Aitken}}{{}}}
\bibcite{baker1996pade}{{3}{1996}{{Baker and Graves-Morris}}{{}}}
"""


def test_parse_aux_labels_and_bibcites():
    labels, cites = parse_aux(AUX)
    assert labels["Lem: 3-Ric-Ext-Exp"].number == "3.1.1"
    assert labels["Lem: 3-Ric-Ext-Exp"].anchor == "theorem.3.1.1"
    assert labels["FIG: EXTRAPO"].title == "Extrapolation with $15$ {nodes}"
    assert cites["aitken1927xxv"].author == "Aitken" and cites["aitken1927xxv"].year == "1927"
    assert cites["baker1996pade"].author == "Baker and Graves-Morris"


BBL = r"""\begin{thebibliography}{}

\bibitem[Aitken, 1927]{aitken1927xxv}
Aitken, A.~C. (1927).
\newblock Xxv.

\bibitem[Baker and Graves-Morris, 1996]{baker1996pade}
Baker, Jr., G.~A. (1996).
\newblock {\em Pad{\'e} Approximants}.

\end{thebibliography}
"""


def test_parse_bbl_entries():
    entries = parse_bbl(BBL)
    assert [e.key for e in entries] == ["aitken1927xxv", "baker1996pade"]
    assert entries[1].latex.startswith("Baker, Jr., G.~A. (1996).")
    assert "\\newblock" not in entries[0].latex


PREAMBLE = r"""
\newcommand{\bx}{\mathbf x} \newcommand{\by}{\mathbf y}
\newcommand{\pdr}[2]
{\dfrac{\partial{#1}}{\partial{#2}}}
\newcommand{\bchi}{\mbox{\boldmath{$\chi$}}}
\DeclareMathOperator*{\argmin}{\arg\min}
\DeclareMathOperator{\var}{Var}
\newcommand{\rv}{random variable\ }
\newcommand{\fl}[1]{{\textsc{fl}}(#1)}
"""


def test_mathjax_macros():
    m = mathjax_macros(PREAMBLE)
    assert m["bx"] == r"\mathbf x" and m["by"] == r"\mathbf y"
    assert m["pdr"] == [r"\dfrac{\partial{#1}}{\partial{#2}}", 2]
    assert m["bchi"] == r"\boldsymbol{\chi}"
    assert m["argmin"] == r"\operatorname*{arg\,min}"
    assert m["var"] == r"\operatorname{Var}"
    assert "rv" not in m
    assert m["fl"] == [r"\mathrm{fl}(#1)", 1]
    assert m["sfrac"][1] == 2


def test_mathjax_macros_cover_text_mode_commands_used_in_math():
    m = mathjax_macros(PREAMBLE)
    assert m["textsc"][1] == 1
    assert m["allowbreak"] == "" and m["qedhere"] == ""


def test_parse_floats_from_aux():
    from ecm_web.builddata import parse_floats
    aux = (r"\@writefile{lof}{\addvspace {10\p@ }}" "\n"
           r"\@writefile{lof}{\contentsline {figure}{\numberline {3.1}{\ignorespaces X}}{92}{figure.3.1}}" "\n"
           r"\@writefile{loa}{\contentsline {algocf}{\numberline {21}{\ignorespaces M}}{582}{algocf.21}}" "\n")
    assert parse_floats(aux) == [("figure", "3.1"), ("algocf", "21")]
