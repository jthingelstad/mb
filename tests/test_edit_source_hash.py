"""An edit with --source-hash is refused when the text changed since it was read."""

import pytest

from tests.test_cli_write_safety import URL, Harness
from tests.test_pages import Pages


def post_with(tmp_path, content="Reviewed"):
    post = Harness(tmp_path)
    post.stored = {"content": [content], "name": [""], "category": ["tag"]}
    post.on_update = lambda stored, replace: stored.update(replace)
    return post


def read_post(post):
    return post.invoke(["post", "get", URL])[1]["data"]["source_hash"]


def test_post_edit_goes_through_when_nothing_changed(tmp_path):
    post = post_with(tmp_path)
    args = ["post", "edit", URL, "--content", "New", "--source-hash", read_post(post)]
    result, out = post.invoke([*args, "--operation-id", "one"])
    assert result.exit_code == 0 and out["data"]["verified"] is True
    assert b"source_hash" not in post.writes[0].content
    # The post now differs from the hash, but a retry is answered from the receipt.
    _, again = post.invoke([*args, "--operation-id", "one"])
    assert again["ok"] and len(post.writes) == 1


@pytest.mark.parametrize("field", [{"content": ["Jamie's edit"]}, {"category": ["other"]}])
def test_post_edit_is_refused_after_someone_elses_change(tmp_path, field):
    post = post_with(tmp_path)
    reviewed = read_post(post)
    post.stored.update(field)
    args = ["post", "edit", URL, "--content", "New", "--operation-id", "one", "--source-hash"]
    result, out = post.invoke([*args, reviewed])
    assert result.exit_code == 1 and out["code"] == 409 and out["outcome"] == "not_applied"
    assert "read it again" in out["error"] and post.writes == []
    # Nothing was claimed, so the same ID serves the edit redone on the new text.
    assert post.invoke([*args, read_post(post)])[1]["ok"]


def test_page_edit_goes_through_or_is_refused(tmp_path):
    pages = Pages(tmp_path)
    reviewed = pages.invoke(["page", "get", "2"])[1]["data"]["source_hash"]
    args = ["page", "edit", "2", "--content", "New", "--source-hash"]
    assert pages.invoke([*args, reviewed])[1]["data"]["verified"] is True
    result, out = pages.invoke([*args, reviewed])
    assert result.exit_code == 1 and out["code"] == 409 and "Page changed" in out["error"]
    assert len(pages.writes) == 1


@pytest.mark.parametrize("change", [{"title": "Me"}, {"is_navigation": False}])
def test_a_page_title_or_menu_change_counts(tmp_path, change):
    pages = Pages(tmp_path)
    reviewed = pages.invoke(["page", "get", "2"])[1]["data"]["source_hash"]
    pages.pages[2].update(change)
    _, out = pages.invoke(["page", "edit", "2", "--content", "New", "--source-hash", reviewed])
    assert out["code"] == 409 and pages.writes == []


@pytest.mark.parametrize("value", ["", "abc", "A" * 64])
def test_a_malformed_hash_is_refused_not_ignored(tmp_path, value):
    post = post_with(tmp_path)
    _, out = post.invoke(["post", "edit", URL, "--content", "New", "--source-hash", value])
    assert out["ok"] is False and "source_hash must be" in out["error"]
    pages = Pages(tmp_path)
    _, out = pages.invoke(["page", "edit", "2", "--content", "New", "--source-hash", value])
    assert out["ok"] is False and post.writes == [] and pages.writes == []


def test_page_get_prints_the_hash_for_agents(tmp_path):
    pages = Pages(tmp_path)
    reviewed = pages.invoke(["page", "get", "2"])[1]["data"]["source_hash"]
    assert f"source_hash={reviewed}" in pages.invoke(["page", "get", "2"], fmt="agent")[1]


def test_an_edit_without_the_option_matches_receipts_from_before_it(tmp_path):
    from mb.state import StateStore

    post = post_with(tmp_path)
    post.invoke(["post", "edit", URL, "--content", "New", "--operation-id", "one"])
    before = {"identifier": URL, "content": "New", "title": None, "categories": None}
    store = StateStore(tmp_path / "receipts.sqlite")
    scope = post_scope(store)
    assert store.lookup(scope, "one", store.fingerprint("post_edit", before))["ok"]


def post_scope(store):
    import sqlite3

    with sqlite3.connect(store.path) as db:
        return db.execute("SELECT scope FROM operations").fetchone()[0]
