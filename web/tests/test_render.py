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
    assert out.split("\n")[0].endswith("/ html | div.algorithm#alg-4")
    assert "**Algorithm 4:** Wynn\n{: .algorithm-caption }" in out
    assert "**Data:** \\(s\\)" in out
    assert "**while** \\(c\\) **do**" in out
    assert "**if** \\(d\\) **then**" in out
    assert out.count("html | div.algo-block") == 2
    html = to_html(out)
    assert '<div class="algorithm" id="alg-4">' in html and html.count('<div class="algo-block">') == 2
    assert out.count("**end**") == 2


def test_labeled_items_render_inside_labeled_list():
    ctx = make_ctx()
    out = render_blocks(nodes("\\begin{enumerate}\\item[(i)] one\\item[(ii)] two\\end{enumerate}"), ctx)
    assert out.startswith("/// html | div.labeled-list")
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


# ---- review fixes -----------------------------------------------------------
import markdown  # noqa: E402

MD_EXTENSIONS = ["attr_list", "md_in_html", "tables", "pymdownx.arithmatex",
                 "pymdownx.blocks.admonition", "pymdownx.blocks.details", "pymdownx.blocks.html"]


def to_html(md: str) -> str:
    return markdown.Markdown(extensions=MD_EXTENSIONS,
                             extension_configs={"pymdownx.arithmatex": {"generic": True}}).convert(md)


def test_texttt_has_no_typographic_quotes():
    ctx = make_ctx()
    assert render_inline(nodes("\\texttt{'RK45'} and \\texttt{a--b}"), ctx) == "`'RK45'` and `a--b`"


def test_custom_tag_with_label_in_numbered_equation():
    ctx = make_ctx()
    (m,) = nodes("\\begin{equation}a=b\\tag{$\\ast$}\\label{x}\\end{equation}")
    m.tags = [(0, None, "eq-x1")]
    out = render_blocks([m], ctx)
    assert out.count("\\tag{") == 1 and "None" not in out
    assert '<div id="eq-x1" class="eq-anchor"></div>' in out


def test_figure_keeps_resized_tikz_and_panel_text():
    ctx = make_ctx()
    ctx.tikz = lambda src: "assets/figures/t.svg"
    (env,) = nodes("\\begin{figure}\\resizebox{.6\\textwidth}{!}{\\begin{tikzpicture}\\draw (0,0)--(1,1);"
                   "\\end{tikzpicture}}\\textbf{(a)} left \\foo{x}\\caption{C}\\end{figure}")
    env.number, env.anchor = "1.1", "fig-1-1"
    out = render_blocks([env], ctx)
    assert "assets/figures/t.svg" in out
    assert "**(a)** left" in out
    assert ctx.unknown["foo"] == 1


def test_resized_tikz_outside_figure_is_an_image():
    ctx = make_ctx()
    ctx.tikz = lambda src: "assets/figures/t.svg"
    out = render_blocks(nodes("\\resizebox{.5\\textwidth}{!}{\\begin{tikzpicture}\\draw (0,0);\\end{tikzpicture}}"), ctx)
    assert "assets/figures/t.svg" in out


def test_wrappers_nest_inside_list_items():
    ctx = make_ctx()
    src = ("\\begin{enumerate}\\item[(a)] Fill in the table. \\begin{center}\\begin{tabular}{cc} x & y\\\\ 1 & 2"
           "\\end{tabular}\\end{center} Then continue.\\begin{algorithm}\\caption{A}\\While{$c$}{x}\\end{algorithm}"
           "\\item[(b)] Next.\\end{enumerate}")
    tree = nodes(src)
    alg = tree[0].body[2] if False else None  # numbering is not needed for this test
    html = to_html(render_blocks(tree, ctx))
    assert "&lt;div" not in html and "<pre>" not in html and "markdown=" not in html
    assert html.count("<ul>") == 1
    assert '<div class="algorithm">' in html and "<table>" in html
    assert "Then continue." in html and "Next." in html


def test_split_rows_after_inner_environment():
    from ecm_web.render import _split_rows
    rows = _split_rows("a&=\\begin{cases}x\\\\y\\end{cases}\\\\ b&=c")
    assert [r.strip() for r in rows] == ["a&=\\begin{cases}x\\\\y\\end{cases}", "b&=c"]


def test_figure_alt_text_comes_from_caption():
    ctx = make_ctx()
    ctx.image = lambda path: "assets/figures/x.png"
    (env,) = nodes("\\begin{figure}\\includegraphics{x.png}\\caption{Runge's $f$ curve}\\end{figure}")
    env.number = "2.1"
    out = render_blocks([env], ctx)
    assert "![Runge’s f curve](" in out


def test_consecutive_lists_stay_separate():
    ctx = make_ctx()
    out = render_blocks(nodes("\\begin{itemize}\\item a\\end{itemize}\n\n\\begin{enumerate}\\item b\\end{enumerate}"), ctx)
    html = to_html(out)
    assert html.count("<ul>") == 1 and html.count("<ol>") == 1
