"""Gemini File Search store access: upload, list and delete article documents.

Each document carries custom metadata (article_id, updated_at, content_hash)
so the next run can tell which articles changed without any local state.
"""

import io
import logging
import math
import os
import time

import tiktoken
from google import genai
from google.genai import types

STORE_DISPLAY_NAME = "optibot-articles"

# White-space chunking at the largest size Gemini allows (512 tokens), so a
# chunk holds a whole section or several steps. The overlap keeps a step that
# spans a chunk boundary readable in both chunks.
MAX_CHUNK_TOKENS = 512
CHUNK_OVERLAP_TOKENS = 100
CHUNKING_CONFIG = {
    "white_space_config": {
        "max_tokens_per_chunk": MAX_CHUNK_TOKENS,
        "max_overlap_tokens": CHUNK_OVERLAP_TOKENS,
    }
}
POLL_SECONDS = 2

log = logging.getLogger(__name__)
_encoding = tiktoken.get_encoding("cl100k_base")


def make_client():
    """Gemini client. API_KEY is accepted too, for `docker run -e API_KEY=...`.

    Rate limits (429) and temporary server errors are retried with backoff,
    which matters on the free tier. Each request times out after 2 minutes,
    so a stuck connection fails (and is retried) instead of hanging the run.
    """
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("API_KEY")
    if not api_key:
        raise RuntimeError("set GEMINI_API_KEY (or API_KEY)")
    retry = types.HttpRetryOptions(
        attempts=6, initial_delay=2, max_delay=60, http_status_codes=[429, 500, 502, 503, 504]
    )
    http_options = types.HttpOptions(timeout=120_000, retry_options=retry)
    return genai.Client(api_key=api_key, http_options=http_options)


def get_or_create_store(client, store_name=None):
    """Return the store to sync into.

    Uses FILE_SEARCH_STORE_NAME when set, else the store named
    STORE_DISPLAY_NAME, else creates that store. So repeated runs with only an
    API key keep using the same store.
    """
    if store_name:
        return client.file_search_stores.get(name=store_name).name
    for store in client.file_search_stores.list():
        if store.display_name == STORE_DISPLAY_NAME:
            return store.name
    store = client.file_search_stores.create(config={"display_name": STORE_DISPLAY_NAME})
    log.info("created store %s", store.name)
    return store.name


def estimate_chunks(markdown):
    """Chunks the window above makes from this text.

    Gemini does not report chunk counts, so this counts tokens with tiktoken
    and applies the same window: each chunk after the first adds
    MAX_CHUNK_TOKENS - CHUNK_OVERLAP_TOKENS new tokens. Approximate, because
    Gemini's tokenizer is not the same as tiktoken's.
    """
    tokens = len(_encoding.encode(markdown))
    step = MAX_CHUNK_TOKENS - CHUNK_OVERLAP_TOKENS
    return max(1, math.ceil((tokens - CHUNK_OVERLAP_TOKENS) / step))


def list_store_documents(client, store_name):
    """Map article_id -> list of {name, content_hash, failed} for the store's documents.

    A list, because a failed or interrupted run can leave more than one
    document for the same article; the delta check cleans those up.
    """
    documents = {}
    for document in client.file_search_stores.documents.list(parent=store_name):
        metadata = {item.key: item.string_value for item in document.custom_metadata or []}
        article_id = metadata.get("article_id")
        if article_id is None:
            log.warning("document %s has no article_id metadata, ignored", document.name)
            continue
        documents.setdefault(article_id, []).append(
            {
                "name": document.name,
                "content_hash": metadata.get("content_hash"),
                "failed": document.state == types.DocumentState.STATE_FAILED,
            }
        )
    return documents


def upload_documents(client, store_name, documents):
    """Upload documents to the store with their metadata and wait until indexed.

    Each document is a dict from scraper.article_to_document.
    All uploads are started first, then awaited, so indexing runs in parallel.
    Returns (embedded, failed): the documents in each outcome.
    """
    started = []
    for doc in documents:
        operation = client.file_search_stores.upload_to_file_search_store(
            file_search_store_name=store_name,
            file=io.BytesIO(doc["markdown"].encode("utf-8")),
            config={
                "display_name": doc["filename"],
                "mime_type": "text/markdown",
                "custom_metadata": [
                    {"key": "article_id", "string_value": doc["article_id"]},
                    {"key": "updated_at", "string_value": doc["updated_at"]},
                    {"key": "content_hash", "string_value": doc["content_hash"]},
                ],
                "chunking_config": CHUNKING_CONFIG,
            },
        )
        started.append((doc, operation))
    if started:
        log.info("started %d uploads, waiting for indexing", len(started))

    embedded, failed = [], []
    for doc, operation in started:
        # Check first: by the time we get here, most uploads have finished indexing.
        operation = client.operations.get(operation)
        while not operation.done:
            time.sleep(POLL_SECONDS)
            operation = client.operations.get(operation)
        if operation.error:
            log.error("%s failed: %s", doc["filename"], operation.error)
            failed.append(doc)
        else:
            embedded.append(doc)
    return embedded, failed


def delete_document(client, document_name):
    """Remove a document and its chunks from the store."""
    client.file_search_stores.documents.delete(name=document_name, config={"force": True})
