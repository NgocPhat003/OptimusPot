"""One sync run: scrape articles, upload only what changed, log the counts.

Exit code 0 when every change was uploaded, 1 otherwise (the next run retries).
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

import delta
import scraper
import uploader

LAST_RUN_FILE = "last_run.json"

log = logging.getLogger("main")


def run():
    client = uploader.make_client()
    store = uploader.get_or_create_store(client, os.environ.get("FILE_SEARCH_STORE_NAME"))
    log.info("syncing into %s", store)

    documents = [scraper.article_to_document(a) for a in scraper.fetch_articles()]
    scraper.save_documents(documents)

    plan = delta.plan_changes(documents, uploader.list_store_documents(client, store))
    embedded, failed = uploader.upload_documents(client, store, plan.added + plan.updated)

    # Old versions go only once the new one is indexed, so the bot never loses an article.
    failed_ids = {doc["article_id"] for doc in failed}
    for article_id, old_names in plan.replaced.items():
        if article_id not in failed_ids:
            for name in old_names:
                uploader.delete_document(client, name)
    for name in plan.removed:
        uploader.delete_document(client, name)
    if plan.removals_held_back:
        log.warning(
            "%d articles are gone from the help center; not deleting that many at once",
            plan.removals_held_back,
        )

    counts = {
        "added": sum(doc["article_id"] not in failed_ids for doc in plan.added),
        "updated": sum(doc["article_id"] not in failed_ids for doc in plan.updated),
        "skipped": len(plan.skipped),
        "removed": len(plan.removed),
        "failed": len(failed),
        "files_embedded": len(embedded),
        "chunks_embedded_estimate": sum(uploader.estimate_chunks(d["markdown"]) for d in embedded),
    }
    log.info(" ".join(f"{key}={value}" for key, value in counts.items()))

    summary = {"finished_at": datetime.now(timezone.utc).isoformat(), **counts}
    with open(LAST_RUN_FILE, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)  # one line per HTTP request
    load_dotenv()  # local runs; in Docker the variables come from `-e`
    try:
        sys.exit(run())
    except Exception:
        log.exception("run failed")
        sys.exit(1)
