import re
from html.parser import HTMLParser

from helpers import fix

from unmangle.html_report import MAX_ROWS, as_html
from unmangle.repair import State

NASTY = [
    "<script>alert(1)</script>",
    '"><img src=x onerror=alert(1)>',
    "</td></table>",
    "&lt;b&gt;",
]


class Page(HTMLParser):
    """What a browser would make of the report."""

    def __init__(self, html):
        super().__init__()
        self.tags, self.attributes, self.text, self.rows = set(), set(), "", []
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        self.tags.add(tag)
        self.attributes.update(name for name, _ in attributes)
        if tag == "tr" and attributes:
            self.rows.append(dict(attributes)["class"])

    def handle_data(self, data):
        self.text += data


def test_hostile_text_is_shown_never_interpreted():
    quoted = [value.replace('"', '""') for value in NASTY]
    original = "id,<script>h\n" + "".join(f"{i},x{i}\n" for i in range(4))
    edited = "id,<script>h\n" + "".join(f'{i},"{v}"\n' for i, v in enumerate(quoted))
    page = Page(as_html(fix(original, edited), "<b>o</b>", "<i>e</i>"))
    assert not page.tags & {"script", "img", "i"}
    assert not any(name.startswith("on") for name in page.attributes)
    for value in [*NASTY, "<script>h", "<b>o</b>", "<i>e</i>"]:
        assert value in page.text


def test_works_offline_and_forbids_scripts():
    page = as_html(fix("id\n007\n", "id\n7\n"), "a", "b")
    assert "http://" not in page
    assert "https://" not in page
    assert "url(" not in page
    assert "default-src 'none'" in page


def test_every_decision_has_a_row_with_icon_and_word():
    original = "id,n,f\n007,a,=X()\n008,b,q\n"
    result = fix(original, "id,n,f\n7,z,3\n8,b,q\n1E+11,new,w\n")
    page = Page(as_html(result, "a", "b"))
    assert page.rows == ["lost", "check", "edit", "restored", "restored"]  # urgent first
    for words in ("↺ Restored", "✎ Your edit", "? Check", "! Lost by Excel"):
        assert words in page.text
    for state in State:
        assert re.search(rf"\b{result.count(state)}\b", page.text)


def test_very_long_reports_are_cut_and_say_so():
    count = MAX_ROWS + 10
    original = "id,v\n" + "".join(f"a{i},0{i}\n" for i in range(count))
    edited = "id,v\n" + "".join(f"a{i},{i}\n" for i in range(count))
    page = Page(as_html(fix(original, edited), "a", "b"))
    assert len(page.rows) == MAX_ROWS
    assert "first 5,000 of 5,010 changes" in page.text
