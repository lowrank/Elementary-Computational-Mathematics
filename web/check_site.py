#!/usr/bin/env python3
"""Check the built website: every internal link and #anchor resolves, and no LaTeX or
Markdown syntax leaked into the visible text (outside math).

    python web/check_site.py web/build/site
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.links: list[str] = []
        self.text: list[str] = []
        self._article = 0
        self._skip = 0          # inside math, script, style or code

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "article":
            self._article += 1
        cls = a.get("class") or ""
        if self._article and (tag in ("script", "style", "code") or "arithmatex" in cls.split()):
            self._skip += 1
        elif self._skip:
            self._skip += 1 if tag not in VOID else 0
        if self._article and tag == "a" and "href" in a:
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "article":
            self._article -= 1
        if self._skip and tag not in VOID:
            self._skip -= 1

    def handle_data(self, data):
        if self._article and not self._skip:
            self.text.append(data)


VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "col", "area", "base"}
RAW_LEAK = re.compile(r'&lt;/?(div|figure|figcaption|p|table)\b|\smarkdown="')
LEAK = re.compile(r"\\[A-Za-z]{2,}|\$\$|\\\(|\\\[|^/{3,}|\{:|\{#|\?\?|\]\(|&#\d+;")


def main(site: str) -> int:
    root = Path(site)
    pages = {}
    for f in root.rglob("index.html"):
        if f.parent.name == "404":
            continue
        html = f.read_text(encoding="utf-8")
        p = Page()
        p.feed(html)
        art = html[html.find("<article"):html.find("</article>")]
        p.raw_leaks = [m.group(0) for m in RAW_LEAK.finditer(art)]
        pages[f] = p
    problems = []
    for f, p in pages.items():
        url = "/" + str(f.parent.relative_to(root)).replace(".", "").strip("/") + "/"
        url = url.replace("//", "/")
        for href in p.links:
            if re.match(r"^[a-z]+:", href):
                continue
            target = urlparse(urljoin("http://x" + url, href))
            path = root / unquote(target.path).lstrip("/")
            if target.path.endswith("/") or path.is_dir():
                path = path / "index.html"
            if not path.is_file():
                problems.append(f"{url}: broken link {href}")
                continue
            if target.fragment:
                tp = pages.get(path)
                if tp is None:
                    continue
                if unquote(target.fragment) not in tp.ids:
                    problems.append(f"{url}: missing anchor {href}")
        for leak in p.raw_leaks:
            problems.append(f"{url}: leaked markup {leak!r} in the HTML")
        for line in "".join(p.text).splitlines():
            m = LEAK.search(line.strip())
            if m:
                problems.append(f"{url}: leaked markup {m.group(0)!r} in {line.strip()[:80]!r}")
    for msg in problems:
        print(msg)
    n_links = sum(len(p.links) for p in pages.values())
    print(f"{len(pages)} pages, {n_links} links checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "web/build/site"))
