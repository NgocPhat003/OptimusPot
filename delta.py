"""Decide which articles to upload by comparing them with what the store holds.

Pure logic, no API calls, so it is easy to test. Store documents are plain
dicts: {name, content_hash, failed}.
"""

from dataclasses import dataclass, field

# A scrape that returns far fewer articles than the store holds is more likely
# an API problem than a mass deletion on the help center: then keep the documents.
MAX_REMOVALS_PER_RUN = 25


@dataclass
class Plan:
    added: list = field(default_factory=list)  # documents to upload, article not in store yet
    updated: list = field(default_factory=list)  # documents to upload, content changed
    skipped: list = field(default_factory=list)  # documents already in store, unchanged
    replaced: dict = field(default_factory=dict)  # article_id -> old document names, deleted after upload
    removed: list = field(default_factory=list)  # document names of articles no longer published
    removals_held_back: int = 0  # removals not done because there were too many


def plan_changes(documents, store_documents, max_removals=MAX_REMOVALS_PER_RUN):
    """Split scraped documents into added / updated / skipped.

    documents: what the scraper produced, each with article_id and content_hash.
    store_documents: article_id -> list of store documents for that article.
    """
    plan = Plan()

    for doc in documents:
        existing = store_documents.get(doc["article_id"], [])
        current = [d for d in existing if not d["failed"] and d["content_hash"] == doc["content_hash"]]

        if current:
            plan.skipped.append(doc)
            # Keep one up-to-date copy, drop duplicates or leftovers of a failed upload.
            extra = [d["name"] for d in existing if d is not current[0]]
            if extra:
                plan.replaced[doc["article_id"]] = extra
            continue

        if any(not d["failed"] for d in existing):
            plan.updated.append(doc)
        else:
            plan.added.append(doc)
        if existing:
            plan.replaced[doc["article_id"]] = [d["name"] for d in existing]

    scraped_ids = {doc["article_id"] for doc in documents}
    removed = [
        d["name"]
        for article_id, docs in store_documents.items()
        if article_id not in scraped_ids
        for d in docs
    ]
    if len(removed) <= max_removals:
        plan.removed = removed
    else:
        plan.removals_held_back = len(removed)
    return plan
