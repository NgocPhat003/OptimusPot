"""Fetch support articles from the public Zendesk Help Center API."""

import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ARTICLES_URL = "https://support.optisigns.com/api/v2/help_center/en-us/articles.json"
PAGE_SIZE = 100
TIMEOUT_SECONDS = 30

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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    fetch_articles()
