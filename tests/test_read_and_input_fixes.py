"""Reads that hid mentions and input that changed on its way in (2026-12-24 review)."""

import json

import httpx
import pytest
from typer.testing import CliRunner

from mb import config
from mb.api import MicroblogClient
from mb.cli import app
from mb.commands.post import _parse_file, _trim
from mb.commands.user import _normalize_username
from mb.formatters import strip_html
from tests.test_cli_write_safety import Harness


@pytest.fixture
def run(monkeypatch):
    state = {"mentions": []}

    def respond(request):
        path = request.url.path
        if path == "/account/verify":
            return httpx.Response(200, json={"username": "agent"})
        if path == "/posts/mentions":
            items = [{"id": str(i), "content_html": "m", "author": {}} for i in state["mentions"]]
            return httpx.Response(200, json={"items": items})
        if path == "/posts/check":
            return httpx.Response(200, json={"count": 0})
        return httpx.Response(200, json={"items": []})

    client = httpx.Client(base_url="https://micro.blog", transport=httpx.MockTransport(respond))
    original = MicroblogClient.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self._client = client

    monkeypatch.setattr(MicroblogClient, "__init__", init)

    def invoke(args, mentions, **checkpoints):
        state["mentions"] = mentions
        config.save_config("t", username="agent")
        for name, value in checkpoints.items():
            config.save_named_checkpoint(name, value)
        result = CliRunner().invoke(app, ["--format", "json", *args])
        return json.loads(result.output)

    return invoke


def test_inbox_shows_a_new_mention_whose_id_is_smaller(run):
    data = run(["inbox", "--advance"], [90, 100, 99], inbox=100)["data"]
    assert [entry["item"]["id"] for entry in data["items"]] == ["90"]
    assert data["anchor_missing"] is False
    assert config.get_named_checkpoint("inbox") == 90


def test_inbox_will_not_advance_past_mentions_it_never_showed(run):
    feed = list(range(140, 120, -1))
    data = run(["inbox", "--count", "50"], feed, inbox=100)["data"]
    assert data["anchor_missing"] is True and len(data["items"]) == 20
    refused = run(["inbox", "--count", "50", "--advance"], feed, inbox=100)
    assert refused["code"] == 409 and "--all --advance" in refused["error"]
    assert config.get_named_checkpoint("inbox") == 100
    assert run(["inbox", "--count", "50", "--all", "--advance"], feed, inbox=100)["ok"]
    assert config.get_named_checkpoint("inbox") == 140


def test_an_empty_mention_feed_is_not_a_gap(run):
    assert run(["inbox"], [], inbox=100)["data"]["anchor_missing"] is False


def test_heartbeat_does_not_repeat_mentions_it_already_reported(run):
    feed = [110, 120, 100]
    assert run(["heartbeat"], feed, heartbeat=100)["data"]["new_mentions_count"] == 2
    saved = config.get_named_checkpoint("heartbeat")
    assert saved == 120
    assert run(["heartbeat"], feed)["data"]["new_mentions_count"] == 0


@pytest.mark.parametrize(
    ("raw", "name"),
    [
        ("jamie@mastodon.social", "jamie@mastodon.social"),
        ("@jamie@mastodon.social", "jamie@mastodon.social"),
        ("@jamie", "jamie"),
        ("jamie", "jamie"),
        ("[12] @jamie (2h): hi", "jamie"),
        ("(@jamie)", "jamie"),
    ],
)
def test_a_handle_keeps_its_host(raw, name):
    assert _normalize_username(raw) == name


def test_text_keeps_its_first_indent_and_loses_only_blank_edges(tmp_path):
    assert _trim("\ufeff\n  \n    code\n\ntext\n\n") == "    code\n\ntext"
    assert _trim(" \n\t\n ") == ""
    path = tmp_path / "post.md"
    path.write_bytes("\ufeff# My title\n\n    code\n".encode())
    assert _parse_file(str(path)) == ("My title", "    code")


def test_an_autolink_is_text_and_a_tag_is_not():
    assert strip_html("See <https://example.com/a> and <b>this</b>") == (
        "See https://example.com/a and this"
    )


def test_text_after_a_double_dash_is_never_an_option(tmp_path):
    harness = Harness(tmp_path)
    result, _ = harness.invoke(["post", "new", "--", "--format=json is the flag"])
    assert result.exit_code == 0
    assert b"--format%3Djson" in harness.writes[0].content


@pytest.mark.parametrize("args", [["page", "get", "99999999999"], ["post", "get", "\u00b2"]])
def test_an_id_that_cannot_exist_is_an_error_not_a_traceback(run, args):
    assert run(args, [])["ok"] is False
