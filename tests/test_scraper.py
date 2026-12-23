import pytest

import scraper


@pytest.mark.parametrize(
    "html, markdown",
    [
        # the article title is the only H1, and bold inside headings is redundant
        ("<h1><strong>Intro</strong></h1><p>Text</p>", "## Intro\n\nText"),
        # <br> inside <pre> becomes a real new line in a fenced block
        ("<pre>line1<br>line2</pre>", "```\nline1\nline2\n```"),
        # relative links are kept as they are
        ('<p>See <a href="/hc/en-us/articles/123">this</a></p>', "See [this](/hc/en-us/articles/123)"),
        # one-column NOTE tables are callouts, not data
        ("<table><tr><td><strong>NOTE:</strong> Be careful</td></tr></table>", "> **NOTE:** Be careful"),
        (
            "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>",
            "| A | B |\n| --- | --- |\n| 1 | 2 |",
        ),
        # embedded players become links
        ('<iframe src="//www.youtube.com/embed/abc" title="Demo"></iframe>', "[Demo](https://www.youtube.com/embed/abc)"),
        ("<p>Hi</p><script>alert(1)</script><style>p{}</style>", "Hi"),
        ("<h2> </h2><p>x</p>", "x"),
        ("<p>a&nbsp;b\u200bc</p>", "a bc"),
        ("<ul><li>one</li><li>two</li></ul>", "- one\n- two"),
    ],
)
def test_html_to_markdown(html, markdown):
    assert scraper.html_to_markdown(html) == markdown


ARTICLE = {
    "id": 360051014713,
    "title": " How to Use YouTube with OptiSigns ",
    "html_url": "https://support.optisigns.com/hc/en-us/articles/360051014713-How-to-Use-YouTube-with-OptiSigns",
    "updated_at": "2026-01-02T03:04:05Z",
    "body": "<p>Open <strong>Apps</strong>.</p>",
    "draft": False,
}


def test_article_file_starts_with_title_and_citable_url():
    assert scraper.article_to_markdown(ARTICLE) == (
        "# How to Use YouTube with OptiSigns\n"
        "Article URL: https://support.optisigns.com/hc/en-us/articles/"
        "360051014713-How-to-Use-YouTube-with-OptiSigns\n\n"
        "Open **Apps**.\n"
    )


def test_document_has_id_slug_filename_and_stable_hash():
    doc = scraper.article_to_document(ARTICLE)
    assert doc["article_id"] == "360051014713"
    assert doc["filename"] == "360051014713-How-to-Use-YouTube-with-OptiSigns.md"
    assert doc["content_hash"] == scraper.article_to_document(ARTICLE)["content_hash"]

    edited = scraper.article_to_document({**ARTICLE, "body": "<p>Open Apps now.</p>"})
    assert edited["content_hash"] != doc["content_hash"]


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    """Two pages of the Zendesk API, linked by next_page."""

    def __init__(self):
        self.pages = {
            "first": {"articles": [ARTICLE, {**ARTICLE, "id": 2, "draft": True}], "page": 1, "page_count": 2, "next_page": "second"},
            "second": {"articles": [{**ARTICLE, "id": 3}], "page": 2, "page_count": 2, "next_page": None},
        }

    def get(self, url, timeout):
        return FakeResponse(self.pages["first" if "per_page" in url else url])


def test_fetch_follows_pages_and_skips_drafts(monkeypatch):
    monkeypatch.setattr(scraper, "make_session", FakeSession)
    articles = scraper.fetch_articles("https://example.test/articles.json")
    assert [a["id"] for a in articles] == [360051014713, 3]
