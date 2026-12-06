from ecm_web.builddata import Bibcite
from ecm_web.latex import Env, Math, parse
from ecm_web.render import Context, Target, render_blocks, render_inline, simplify

NB = "\u00a0"


def make_ctx(page="ch03/01-a.md"):
    return Context(
        labels={
            "Thm: X": Target("ch02/03-b.md", "thm-2-3-4", "2.3.4"),
            "EQ: Y": Target("ch03/01-a.md", "eq-3-5", "3.5"),
        },
        bibcites={
            "w56": Bibcite("Wynn", "1956"), "w66": Bibcite("Wynn", "1966"),
            "a": Bibcite("Aitken", "1927"), "b": Bibcite("Baker and Graves-Morris", "1996"),
        },
        page=page,
    )


def nodes(src):
    return simplify(parse(src))


def test_cross_chapter_ref():
    ctx = make_ctx()
    out = render_inline(nodes("Theorem~\\ref{Thm: X} and \\eqref{EQ: Y}"), ctx)
    assert out == f"Theorem{NB}[2.3.4](../ch02/03-b.md#thm-2-3-4) and [(3.5)](#eq-3-5)"


def test_unresolved_ref_is_warned():
    ctx = make_ctx()
    render_inline(nodes("\\ref{nope}"), ctx)
    assert any("nope" in w for w in ctx.warnings)


def test_ref_inside_display_math_becomes_href_to_final_url():
    ctx = make_ctx()
    out = render_blocks(nodes("$$ a \\overset{\\eqref{Thm: X}}{=} b $$"), ctx)
    assert "\\href{../../ch02/03-b/#thm-2-3-4}{(2.3.4)}" in out


def test_math_survives_markdown():
    ctx = make_ctx()
    out = render_blocks(nodes("a $x*y_1$\n\\begin{equation*}\n  x*y_1\n\n  |z| < w\n\\end{equation*}\nb"), ctx)
    assert out == "a \\(x*y_1\\)\n\n$$\nx*y_1\n|z| \\lt  w\n$$\n\nb"


def test_numbered_equation_gets_tag_and_anchor():
    ctx = make_ctx()
    (m,) = [n for n in nodes("\\begin{equation}\\label{EQ: Y} a=b\\end{equation}") if isinstance(n, Math)]
    m.tags = [(0, "3.5", "eq-3-5")]
    out = render_blocks([m], ctx)
    assert out == '<div id="eq-3-5" class="eq-anchor"></div>\n\n$$\na=b \\tag{3.5}\n$$'


def test_align_rows_get_their_own_tags():
    ctx = make_ctx()
    (m,) = nodes("\\begin{eqnarray}a&=&b\\\\ c&=&d\\nonumber\\\\ e&=&f\\end{eqnarray}")
    m.tags = [(0, "3.6", "eq-3-6"), (2, "3.7", "eq-3-7")]
    out = render_blocks([m], ctx)
    assert "\\begin{eqnarray*}" in out
    assert "a&=&b \\tag{3.6}\\\\" in out and "e&=&f \\tag{3.7}" in out


def test_theorem_title_with_math_and_cite():
    ctx = make_ctx(page="ch03/references-user.md")
    (env,) = [n for n in nodes("\\begin{theorem}[Bound for $x$ \\cite{a}] Body. \\end{theorem}") if isinstance(n, Env)]
    env.number, env.anchor = "3.1.1", "thm-3-1-1"
    out = render_blocks([env], ctx)
    lines = out.split("\n")
    assert lines[0] == "/// theorem | Theorem 3.1.1 (Bound for \\(x\\) [Aitken (1927)](references.md#ref-a))"
    assert lines[1] == "    attrs: {id: thm-3-1-1}"
    assert lines[-1] == "///"
    assert "Body." in out


def test_nested_blocks_fences():
    ctx = make_ctx()
    src = ("\\begin{theorem} A. \\end{theorem}\\begin{proof} P \\begin{enumerate}\\item one"
           "\\begin{proof} inner \\end{proof}\\end{enumerate}\\end{proof}")
    th, pr = [n for n in nodes(src) if isinstance(n, Env)]
    th.number, th.anchor = "1.1.1", "thm-1-1-1"
    out = render_blocks([pr], ctx)
    first = out.split("\n")[0]
    assert first == "//// details | Proof"
    assert "\n    /// details | Proof\n" in out  # inner proof indented inside the list item
    assert out.rstrip().endswith("////")


def test_unknown_command_reported():
    ctx = make_ctx()
    out = render_inline(nodes("\\foo{bar} baz"), ctx)
    assert ctx.unknown["foo"] == 1
    assert "bar" in out


def test_cite_forms():
    ctx = make_ctx(page="ch03/01-a.md")
    assert render_inline(nodes("\\cite{w56,w66}"), ctx) == \
        "Wynn ([1956](references.md#ref-w56), [1966](references.md#ref-w66))"
    assert render_inline(nodes("\\cite{a,b}"), ctx) == \
        "[Aitken (1927)](references.md#ref-a); [Baker and Graves-Morris (1996)](references.md#ref-b)"
    assert render_inline(nodes("\\cite[Chapter~4]{a}"), ctx) == \
        f"[Aitken (1927, Chapter{NB}4)](references.md#ref-a)"


def test_text_conventions_and_escaping():
    ctx = make_ctx()
    out = render_inline(nodes("``a'' -- b --- c, Pad\\'e, Szeg\\H{o}, 5\\% *x* [y] <z> \\$1"), ctx)
    assert out == "“a” – b — c, Padé, Szegő, 5% \\*x\\* &#91;y&#93; &lt;z&gt; &#36;1"


def test_emph_and_texttt():
    ctx = make_ctx()
    assert render_inline(nodes("\\emph{very } \\texttt{True}"), ctx) == "*very* `True`"


def test_algorithm_while_if():
    ctx = make_ctx()
    (env,) = nodes("\\begin{algorithm}\\caption{Wynn}\\KwData{$s$}\\While{$c$}{$x\\gets 1$\n\n\\If{$d$}{return}}\\end{algorithm}")
    env.number, env.anchor = "4", "alg-4"
    out = render_blocks([env], ctx)
    assert out.startswith('<div class="algorithm" id="alg-4" markdown>')
    assert '<p class="algorithm-caption" markdown="span">**Algorithm 4:** Wynn</p>' in out
    assert "**Data:** \\(s\\)" in out
    assert "**while** \\(c\\) **do**" in out
    assert "**if** \\(d\\) **then**" in out
    assert out.count('<div class="algo-block" markdown>') == 2
    assert out.count("**end**") == 2


def test_labeled_items_render_inside_labeled_list():
    ctx = make_ctx()
    out = render_blocks(nodes("\\begin{enumerate}\\item[(i)] one\\item[(ii)] two\\end{enumerate}"), ctx)
    assert out.startswith('<div class="labeled-list" markdown>')
    assert "- **(i)** one" in out and "- **(ii)** two" in out


def test_enumerate_with_display_in_item():
    ctx = make_ctx()
    out = render_blocks(nodes("\\begin{enumerate}\\item first $$a$$ after \\item second\\end{enumerate}"), ctx)
    assert out == "1. first\n\n    $$\n    a\n    $$\n\n    after\n\n2. second"


def test_corr_and_corrblock_are_transparent():
    ctx = make_ctx()
    out = render_blocks(nodes("a \\corr{b} \\begin{corrblock}c\\end{corrblock} \\texorpdfstring{d}{e}"), ctx)
    assert out == "a b c d"


def test_angle_brackets_in_math_are_html_safe():
    ctx = make_ctx()
    out = render_inline(nodes("$|x|<a$ and $b>c$"), ctx)
    assert out == "\\(|x|\\lt a\\) and \\(b\\gt c\\)"
    out = render_blocks(nodes("$$ x<a $$"), ctx)
    assert "x\\lt a" in out and "<a" not in out
