"""Guards found by the 2026-12-24 review: the wrong blog, a killed writer, a lost token."""

import signal
import sqlite3
import subprocess
import sys
import threading
import tomllib

import httpx
import pytest

from mb import config
from mb.api import MicroblogClient
from mb.state import StateStore
from tests.test_cli_write_safety import Harness


@pytest.mark.parametrize("args", [["post", "new", "Hello"], ["mcp"]])
@pytest.mark.parametrize("blank", ["", "  "])
def test_an_empty_blog_option_is_refused_before_any_request(tmp_path, args, blank):
    harness = Harness(tmp_path)
    result, data = harness.invoke(["--blog", blank, *args])
    assert result.exit_code == 1
    assert data["code"] == 400 and "--blog is empty" in data["error"]
    assert harness.requests == []


def leave_hot_journal(path):
    """Kill a writer inside a transaction that has already spilled to the file."""
    code = f"""
import os, signal, sqlite3
db = sqlite3.connect({str(path)!r}, isolation_level=None)
db.execute("PRAGMA cache_size=1")
db.execute("BEGIN IMMEDIATE")
for i in range(400):
    db.execute("INSERT INTO operations VALUES (?,?,?,'pending',?)", (f"x{{i}}", "i", "f", "z" * 2000))
os.kill(os.getpid(), signal.SIGKILL)
"""
    done = subprocess.run([sys.executable, "-c", code])
    assert done.returncode == -signal.SIGKILL
    assert path.with_name(path.name + "-journal").exists()
    with pytest.raises(sqlite3.OperationalError):
        sqlite3.connect(path.as_uri() + "?mode=ro", uri=True).execute("SELECT 1 FROM operations")


@pytest.mark.parametrize(
    "read",
    [
        lambda s: s.lookup("scope", "old", "f"),
        lambda s: s.operation("scope", "old"),
        lambda s: s.latest_operation("scope"),
        lambda s: s.summary(),
        lambda s: s.cursor_record("scope"),
    ],
)
def test_reads_recover_from_a_writer_killed_mid_commit(tmp_path, read):
    store = StateStore(tmp_path / "state.sqlite3")
    store.claim("scope", "old", "f")
    store.finish("scope", "old", {"ok": True, "outcome": "applied"})
    before = read(store)
    leave_hot_journal(store.path)
    assert read(store) == before
    assert store.summary()["operations"] == []


MIXED = 'token = "tok-A"\nusername = "agent"\n\n[work]\ntoken = "tok-W"\n'


@pytest.mark.parametrize(
    "change",
    [
        lambda: config.save_named_checkpoint("inbox", 5, profile="work"),
        lambda: config.save_named_checkpoint("inbox", 5),
        lambda: config.save_config("tok-W2", profile="work"),
        lambda: (
            config.save_named_checkpoint("inbox", 5, profile="work"),
            config.clear_all_named_checkpoints(profile="work"),
        ),
    ],
)
def test_a_flat_token_beside_a_section_survives_a_save(change):
    config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    config.CONFIG_FILE.write_text(MIXED)
    change()
    assert config.get_token() == "tok-A"
    assert config.get_username() == "agent"
    assert config.get_token("work").startswith("tok-W")
    assert {p["name"] for p in config.list_profiles()} == {"default", "work"}


def test_top_level_keys_ignored_before_a_save_stay_ignored_after_it():
    config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    config.CONFIG_FILE.write_text(
        'token = "old"\nblog = "https://old.example/"\n\n[default]\ntoken = "tok-A"\n'
    )
    config.save_named_checkpoint("inbox", 5)
    assert config.get_token() == "tok-A"
    assert config.get_blog() is None
    assert tomllib.loads(config.CONFIG_FILE.read_text())["token"] == "old"


def test_emoji_and_control_characters_read_back():
    name = 'My blog \U0001f600 \x7f "q" \\ \n'
    config.save_config("tok-A", username="agent", blog=name)
    assert config.get_blog() == name


def test_two_writers_keep_each_others_changes():
    config.save_config("tok-A", username="agent")

    def save(prefix):
        for i in range(40):
            config.save_named_checkpoint(f"{prefix}{i}", 1)

    threads = [threading.Thread(target=save, args=(p,)) for p in "ab"]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(config.list_named_checkpoints()) == 80


def lost_answer(request):
    raise httpx.ReadTimeout("lost", request=request)


def test_only_a_lost_write_is_reported_as_unknown():
    client = MicroblogClient("t")
    client._client = httpx.Client(
        base_url="https://micro.blog", transport=httpx.MockTransport(lost_answer)
    )
    assert client.verify_token()["outcome"] == "not_applied"
    assert client.page_get(1, "agent")["outcome"] == "not_applied"
    assert client.pages_list(1, "agent", 10, 0)["outcome"] == "not_applied"
    assert client.page_edit(1, "agent", {})["outcome"] == "unknown"
    assert client.follow("someone")["outcome"] == "unknown"
