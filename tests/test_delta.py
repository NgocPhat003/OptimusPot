from delta import plan_changes


def doc(article_id, content_hash):
    return {"article_id": article_id, "content_hash": content_hash}


def stored(name, content_hash, failed=False):
    return {"name": name, "content_hash": content_hash, "failed": failed}


def ids(documents):
    return [d["article_id"] for d in documents]


def test_new_article_is_added():
    plan = plan_changes([doc("1", "a")], {})
    assert ids(plan.added) == ["1"]
    assert plan.updated == plan.skipped == []
    assert plan.replaced == {}


def test_unchanged_article_is_skipped():
    plan = plan_changes([doc("1", "a")], {"1": [stored("d1", "a")]})
    assert ids(plan.skipped) == ["1"]
    assert plan.added == plan.updated == []
    assert plan.replaced == {}


def test_changed_article_is_updated_and_old_version_replaced():
    plan = plan_changes([doc("1", "new")], {"1": [stored("d1", "old")]})
    assert ids(plan.updated) == ["1"]
    assert plan.replaced == {"1": ["d1"]}


def test_failed_upload_counts_as_added_and_is_cleaned_up():
    plan = plan_changes([doc("1", "a")], {"1": [stored("d1", "a", failed=True)]})
    assert ids(plan.added) == ["1"]
    assert plan.replaced == {"1": ["d1"]}


def test_duplicate_copies_are_removed_keeping_one():
    plan = plan_changes([doc("1", "a")], {"1": [stored("d1", "a"), stored("d2", "a"), stored("d3", "old")]})
    assert ids(plan.skipped) == ["1"]
    assert plan.replaced == {"1": ["d2", "d3"]}


def test_unpublished_article_is_removed():
    plan = plan_changes([doc("1", "a")], {"1": [stored("d1", "a")], "9": [stored("d9", "x")]})
    assert plan.removed == ["d9"]


def test_too_many_removals_are_held_back():
    store = {str(i): [stored(f"d{i}", "x")] for i in range(5)}
    plan = plan_changes([], store, max_removals=3)
    assert plan.removed == []
    assert plan.removals_held_back == 5
