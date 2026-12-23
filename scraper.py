"""Fetch support articles from the public Zendesk Help Center API and save them as Markdown."""

import hashlib
import logging
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ARTICLES_URL = "https://support.optisigns.com/api/v2/help_center/en-us/articles.json"
PAGE_SIZE = 100
TIMEOUT_SECONDS = 30
ARTICLES_DIR = Path("articles")

HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
# In headings and table cells markdownify replaces an image with its alt text,
# unless the direct parent of the image is listed here.
KEEP_IMAGES_IN = HEADINGS + ["td", "th", "p", "figure", "a", "strong", "li"]

log = logging.getLogger(__name__)


def make_session():
    """HTTP session that retries rate limits and temporary server errors."""
    retry = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_articles(url=ARTICLES_URL):
    """Return every published article, following `next_page` until the last page.

    Any request that still fails after the retries raises, so a partial
    scrape is never mistaken for a complete one.
    """
    session = make_session()
    articles = []
    drafts = 0
    next_url = f"{url}?per_page={PAGE_SIZE}"

    while next_url:
        response = session.get(next_url, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        page = response.json()

        for article in page["articles"]:
            if article["draft"]:
                drafts += 1
            else:
                articles.append(article)

        log.info("fetched page %s/%s", page["page"], page["page_count"])
        next_url = page["next_page"]

    log.info("fetched %d articles (%d drafts skipped)", len(articles), drafts)
    return articles


def clean_html(html):
    """Parse article HTML and rewrite the parts that do not map cleanly to Markdown."""
    # Non-breaking spaces and zero-width characters are editor leftovers.
    html = re.sub("&nbsp;|\u00a0", " ", html)
    html = re.sub("[\u200b\ufeff]", "", html)
    # Keep the space of bold tags that contain nothing else, or the words around it join up.
    html = re.sub(r"<strong>(\s*)</strong>", r"\1", html)
    # Merge bold text split over several tags: <strong>me</strong><strong>nu</strong>.
    html = re.sub(r"</strong>(\s*)<strong>", r"\1", html)
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup.find_all(["script", "style"]):
        tag.decompose()

    # Embedded players cannot be shown in Markdown, so keep them as links.
    for embed in soup.find_all(["iframe", "video"]):
        replace_embed_with_link(soup, embed)

    # Some code blocks use <br> for new lines and <span> for colors.
    for pre in soup.find_all("pre"):
        for br in pre.find_all("br"):
            br.replace_with("\n")
        pre.string = pre.get_text().strip("\n")

    for heading in soup.find_all(HEADINGS):
        clean_heading(heading)

    for table in soup.find_all("table"):
        if is_callout(table):
            table_to_blockquote(table)

    return soup


def replace_embed_with_link(soup, embed):
    url = embed.get("src")
    if not url:
        embed.decompose()
        return
    if url.startswith("//"):
        url = "https:" + url
    link = soup.new_tag("a", href=url)
    link.string = embed.get("title") or "Embedded media"
    paragraph = soup.new_tag("p")
    paragraph.append(link)
    embed.replace_with(paragraph)


def clean_heading(heading):
    """Drop empty headings, turn image-only ones into paragraphs, remove redundant bold."""
    if not heading.get_text(strip=True):
        if heading.find("img"):
            heading.name = "p"
        else:
            heading.decompose()
        return
    if heading.name == "h1":
        heading.name = "h2"  # the article title is the only H1
    for bold in heading.find_all(["strong", "b"]):
        bold.unwrap()


def is_callout(table):
    """NOTE / TIP / IMPORTANT boxes are written as tables with a single column."""
    return all(len(row.find_all(["td", "th"])) <= 1 for row in table.find_all("tr"))


def table_to_blockquote(table):
    for tag in table.find_all(["colgroup", "thead", "tbody", "tr"]):
        tag.unwrap()
    for cell in table.find_all(["td", "th"]):
        cell.name = "div"
    table.name = "blockquote"


def html_to_markdown(html):
    markdown = markdownify(
        str(clean_html(html)),
        heading_style="ATX",
        bullets="-",
        escape_underscores=False,  # keep names such as client_id searchable
        table_infer_header=True,
        keep_inline_images_in=KEEP_IMAGES_IN,
    )
    markdown = re.sub(r"[ \t]+$", "", markdown, flags=re.MULTILINE)
    return re.sub(r"\n{3,}", "\n\n", markdown).strip()


def article_to_markdown(article):
    """Full file content. The bot cites the "Article URL:" line."""
    body = html_to_markdown(article["body"] or "")
    return f"# {article['title'].strip()}\nArticle URL: {article['html_url']}\n\n{body}\n"


def article_filename(article):
    """`<id>-<slug>.md`: the last part of the article URL is already `<id>-<slug>`."""
    return article["html_url"].rsplit("/", 1)[-1] + ".md"


def article_to_document(article):
    """One article as the uploader and the delta check use it.

    content_hash covers the generated Markdown, so a change in the article
    or in our converter both count as an update.
    """
    markdown = article_to_markdown(article)
    return {
        "article_id": str(article["id"]),
        "updated_at": article["updated_at"],
        "filename": article_filename(article),
        "markdown": markdown,
        "content_hash": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
    }


def save_documents(documents, folder=ARTICLES_DIR):
    """Write one Markdown file per article, replacing the files of the previous run."""
    folder.mkdir(exist_ok=True)
    for old_file in folder.glob("*.md"):
        old_file.unlink()
    for doc in documents:
        (folder / doc["filename"]).write_text(doc["markdown"], encoding="utf-8")
    log.info("wrote %d Markdown files to %s/", len(documents), folder)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    save_documents([article_to_document(article) for article in fetch_articles()])
