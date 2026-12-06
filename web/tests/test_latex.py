from ecm_web.latex import Cmd, Env, Group, Math, ParBreak, Text, parse, strip_comments


def test_strip_comments_keeps_escaped_percent():
    assert strip_comments("a 50\\% b % note\nc") == "a 50\\% b c"


def test_comment_line_does_not_break_paragraph():
    nodes = parse("one\n% a comment line\ntwo")
    assert not any(isinstance(n, ParBreak) for n in nodes)


def test_emph_with_inline_math():
    (cmd,) = parse("\\emph{a $x_1$}")
    assert isinstance(cmd, Cmd) and cmd.name == "emph"
    body = cmd.args[0]
    assert isinstance(body[0], Text) and body[0].s == "a "
    assert isinstance(body[1], Math) and not body[1].display and body[1].src == "x_1"


def test_theorem_with_optional_title_containing_cite():
    (env,) = [n for n in parse("\\begin{theorem}[T \\cite{k}] b \\end{theorem}") if isinstance(n, Env)]
    assert env.name == "theorem"
    cite = [n for n in env.opt if isinstance(n, Cmd)][0]
    assert cite.name == "cite" and cite.args == ["k"]
    assert any(isinstance(n, Text) and "b" in n.s for n in env.body)


def test_math_environments_stay_raw():
    (m,) = [n for n in parse("x \\begin{equation*} a_{1} \\\\ b \\end{equation*} y") if isinstance(n, Math)]
    assert m.display and m.env == "equation*" and m.src.strip() == "a_{1} \\\\ b"


def test_math_delimiters():
    kinds = [(n.display, n.src) for n in parse("$a$ \\(b\\) \\[c\\] $$d$$") if isinstance(n, Math)]
    assert kinds == [(False, "a"), (False, "b"), (True, "c"), (True, "d")]


def test_escaped_dollar_is_text():
    nodes = parse("costs \\$5 and $x$")
    assert sum(isinstance(n, Math) for n in nodes) == 1


def test_blank_line_is_parbreak():
    nodes = parse("a\n\n  \nb")
    assert [type(n) for n in nodes] == [Text, ParBreak, Text]


def test_optional_argument_with_brackets_inside_math():
    (item,) = [n for n in parse("\\item [$x\\in[0,1]$] text") if isinstance(n, Cmd)]
    assert item.name == "item"
    assert isinstance(item.opt[0], Math) and item.opt[0].src == "x\\in[0,1]"


def test_section_star_and_label_raw():
    nodes = parse("\\section*{Intro}\\label{Sec: 1-A b}")
    sec, lab = [n for n in nodes if isinstance(n, Cmd)]
    assert sec.name == "section" and sec.star
    assert lab.args == ["Sec: 1-A b"]


def test_algorithm_commands_take_block_arguments():
    (env,) = parse("\\begin{algorithm}\\While{$c$}{\\If{$d$}{x\\;}}\\end{algorithm}")
    (w,) = [n for n in env.body if isinstance(n, Cmd)]
    assert w.name == "While" and len(w.args) == 2
    assert [n.name for n in w.args[1] if isinstance(n, Cmd)] == ["If"]


def test_unknown_command_parsed_without_args_and_group_kept():
    nodes = parse("\\foo{bar}")
    assert isinstance(nodes[0], Cmd) and nodes[0].name == "foo" and nodes[0].args == []
    assert isinstance(nodes[1], Group)


def test_control_word_swallows_following_space():
    nodes = parse("\\ldots and")
    assert isinstance(nodes[1], Text) and nodes[1].s == "and"


def test_bracket_inside_braces_does_not_close_optional_argument():
    (env,) = [n for n in parse("\\begin{theorem}[Title {a]b}] x\\end{theorem}") if isinstance(n, Env)]
    assert any(isinstance(n, Group) and any(isinstance(t, Text) and t.s == "a]b" for t in n.body) for n in env.opt)
