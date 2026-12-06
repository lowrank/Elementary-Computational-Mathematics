import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("check_site", Path(__file__).parent.parent / "check_site.py")
check_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_site)

PAGE = """<html><body><nav><a href="../nowhere/">nav links are not checked</a></nav>
<article class="md-content__inner md-typeset">
<h1 id="top">T</h1>
<p>Good <a href="../b/#thm-1">1</a>, same page <a href="#top">t</a>,
math <span class="arithmatex">\\(\\alpha \\lt 1\\)</span>.</p>
{extra}
</article></body></html>"""


def make_site(tmp: Path, extra: str) -> Path:
    (tmp / "a").mkdir(parents=True)
    (tmp / "b").mkdir()
    (tmp / "a" / "index.html").write_text(PAGE.replace("{extra}", extra))
    (tmp / "b" / "index.html").write_text('<article><div id="thm-1"></div></article>')
    return tmp


def test_clean_site_passes(tmp_path, capsys):
    assert check_site.main(str(make_site(tmp_path, ""))) == 0


def test_broken_anchor_and_leaked_tex_fail(tmp_path, capsys):
    site = make_site(tmp_path, '<p><a href="../b/#thm-2">x</a> \\emph{oops} ///</p>')
    assert check_site.main(str(site)) == 1
    out = capsys.readouterr().out
    assert "missing anchor ../b/#thm-2" in out
    assert "leaked markup '\\\\emph'" in out


def test_escaped_html_in_code_blocks_is_flagged(tmp_path, capsys):
    site = make_site(tmp_path, '<pre><code>&lt;div class="algorithm" markdown&gt;</code></pre>')
    assert check_site.main(str(site)) == 1
    assert "leaked markup" in capsys.readouterr().out
