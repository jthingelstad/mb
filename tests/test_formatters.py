"""Tests for output formatters."""

import json

from mb.formatters import output_agent, output_human, output_json, strip_html


class TestStripHtml:
    def test_removes_tags(self):
        assert strip_html("<p>Hello <b>world</b></p>") == "Hello world"

    def test_no_tags(self):
        assert strip_html("plain text") == "plain text"

    def test_empty(self):
        assert strip_html("") == ""

    def test_nested_tags(self):
        assert strip_html("<div><p><a href='#'>link</a></p></div>") == "link"

    def test_entities_are_decoded(self):
        assert strip_html("<p>Tom &amp; Jerry&#8217;s &lt;b&gt; &quot;show&quot;</p>") == (
            'Tom & Jerry’s <b> "show"'
        )


class TestOutputJson:
    def test_success_output(self, capsys):
        output_json({"ok": True, "data": {"id": "123"}})
        captured = capsys.readouterr()
        parsed = json.loads(captured.out)
        assert parsed["ok"] is True
        assert parsed["data"]["id"] == "123"

    def test_error_output(self, capsys):
        output_json({"ok": False, "error": "not found", "code": 404})
        captured = capsys.readouterr()
        parsed = json.loads(captured.out)
        assert parsed["ok"] is False
        assert parsed["code"] == 404


class TestOutputAgent:
    def test_timeline_output(self, capsys):
        data = {
            "ok": True,
            "data": {
                "items": [
                    {
                        "id": 12345,
                        "content_html": "<p>Hello world</p>",
                        "date_published": "2026-02-28T12:00:00+00:00",
                        "author": {"name": "testuser"},
                    }
                ]
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "[12345]" in captured.out
        assert "@testuser" in captured.out
        assert "Hello world" in captured.out

    def test_error_output(self, capsys):
        output_agent({"ok": False, "error": "bad request"})
        captured = capsys.readouterr()
        assert "ERROR:" in captured.out

    def test_single_result(self, capsys):
        output_agent({"ok": True, "data": {"id": "abc", "url": "https://example.com"}})
        captured = capsys.readouterr()
        assert "OK id=abc" in captured.out

    def test_list_payload(self, capsys):
        """Agent format handles list payloads (e.g. following, muting)."""
        data = {
            "ok": True,
            "data": [
                {"username": "alice"},
                {"username": "bob"},
            ],
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "@alice" in captured.out
        assert "@bob" in captured.out

    def test_filtered_users_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "users": [
                    {
                        "username": "alice",
                        "inactive_days": 90,
                        "last_post_date": "2026-01-01T00:00:00+00:00",
                        "last_post_content_text": "Hello world",
                    },
                ],
                "errors": [],
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "@alice inactive_days=90 last_post=2026-01-01: Hello world" in captured.out

    def test_action_results_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "action": "follow",
                "results": [{"username": "alice", "ok": True}],
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "@alice ok" in captured.out

    def test_heartbeat_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "kind": "heartbeat",
                "username": "ottoai",
                "mode": "since-checkpoint",
                "checkpoint": 100,
                "latest_id": 200,
                "advanced": True,
                "new_timeline_count": 2,
                "new_mentions_count": 1,
                "timeline": [
                    {
                        "id": "200",
                        "content_html": "<p>Hello world</p>",
                        "date_published": "2026-03-12T12:00:00+00:00",
                        "author": {"name": "alice"},
                    }
                ],
                "mentions": [],
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert (
            "@ottoai heartbeat mode=since-checkpoint checkpoint=100 latest=200 saved=true"
            in captured.out
        )
        assert "new_timeline=2 new_mentions=1" in captured.out
        assert "timeline:" in captured.out

    def test_catchup_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "kind": "catchup",
                "mode": "since-checkpoint",
                "checkpoint": 100,
                "latest_id": 200,
                "advanced": True,
                "new_count": 2,
                "items": [
                    {
                        "id": "200",
                        "content_html": "<p>Hello world</p>",
                        "date_published": "2026-03-12T12:00:00+00:00",
                        "author": {"name": "alice"},
                    }
                ],
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "catchup mode=since-checkpoint checkpoint=100 latest=200 saved=true" in captured.out
        assert "new_count=2" in captured.out

    def test_inbox_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "kind": "inbox",
                "username": "ottoai",
                "mode": "bootstrap",
                "checkpoint": None,
                "latest_id": 200,
                "advanced": False,
                "new_count": 1,
                "items": [
                    {
                        "reason": "thread-reply",
                        "item": {
                            "id": "200",
                            "content_html": "<p>@ottoai Hello</p>",
                            "date_published": "2026-03-12T12:00:00+00:00",
                            "author": {"name": "alice"},
                        },
                    }
                ],
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "@ottoai inbox mode=bootstrap latest=200" in captured.out
        assert "thread-reply:" in captured.out

    def test_lookup_posts_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "kind": "lookup_posts",
                "posts": [
                    {
                        "id": "200",
                        "author_username": "alice",
                        "date_published": "2026-03-12T12:00:00+00:00",
                        "content_text": "Hello world",
                        "conversation_items": [],
                    }
                ],
                "errors": [],
            },
        }
        output_agent(data)
        captured = capsys.readouterr()
        assert "[200] @alice date=2026-03-12: Hello world" in captured.out

    def test_upload_payload(self, capsys):
        output_agent(
            {
                "ok": True,
                "data": {
                    "kind": "upload",
                    "url": "https://cdn.example/test.jpg",
                    "source": "file.jpg",
                },
            }
        )
        captured = capsys.readouterr()
        assert "https://cdn.example/test.jpg source=file.jpg" in captured.out

    def test_discover_collections_payload(self, capsys):
        output_agent(
            {
                "ok": True,
                "data": {
                    "kind": "discover_collections",
                    "collections": [
                        {
                            "slug": "books",
                            "label": "Books & Reading",
                            "kind": "topic",
                            "emoji": ":books:",
                        },
                    ],
                },
            }
        )
        captured = capsys.readouterr()
        assert 'books label="Books & Reading" kind=topic emoji=":books:"' in captured.out

    def test_checkpoints_payload(self, capsys):
        output_agent(
            {
                "ok": True,
                "data": {
                    "kind": "checkpoints",
                    "checkpoints": {
                        "heartbeat": 200,
                        "timeline": 100,
                    },
                },
            }
        )
        captured = capsys.readouterr()
        assert "heartbeat checkpoint=200" in captured.out
        assert "timeline checkpoint=100" in captured.out

    def test_empty_checkpoints_payload(self, capsys):
        output_agent({"ok": True, "data": {"kind": "checkpoints", "checkpoints": {}}})
        captured = capsys.readouterr()
        assert "checkpoints empty=true" in captured.out

    def test_checkpoint_payload(self, capsys):
        output_agent(
            {"ok": True, "data": {"kind": "checkpoint", "name": "heartbeat", "checkpoint": 200}}
        )
        captured = capsys.readouterr()
        assert "heartbeat checkpoint=200" in captured.out


class TestOutputHuman:
    def test_list_payload(self, capsys):
        """Human format handles list payloads without crashing."""
        data = {
            "ok": True,
            "data": [
                {"username": "alice"},
                {"username": "bob"},
            ],
        }
        output_human(data)
        captured = capsys.readouterr()
        assert "@alice" in captured.out
        assert "@bob" in captured.out

    def test_empty_list_payload(self, capsys):
        """Human format handles empty list payloads gracefully."""
        data = {"ok": True, "data": []}
        output_human(data)
        captured = capsys.readouterr()
        assert "No items" in captured.out

    def test_filtered_users_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "users": [
                    {
                        "username": "alice",
                        "inactive_days": 90,
                        "last_post_date": "2026-01-01T00:00:00+00:00",
                        "last_post_content_text": "Hello world",
                    },
                ],
                "errors": [],
            },
        }
        output_human(data)
        captured = capsys.readouterr()
        assert "@alice" in captured.out
        assert "90d" in captured.out
        assert "Hello world" in captured.out

    def test_action_results_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "action": "follow",
                "ok_count": 1,
                "error_count": 0,
                "results": [{"username": "alice", "ok": True}],
            },
        }
        output_human(data)
        captured = capsys.readouterr()
        assert "follow" in captured.out.lower()
        assert "@alice" in captured.out

    def test_heartbeat_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "kind": "heartbeat",
                "username": "ottoai",
                "mode": "bootstrap",
                "checkpoint": None,
                "latest_id": 200,
                "advanced": False,
                "new_timeline_count": 2,
                "new_mentions_count": 1,
                "timeline": [],
                "mentions": [],
            },
        }
        output_human(data)
        captured = capsys.readouterr()
        assert "Heartbeat for @ottoai (bootstrap) latest=200" in captured.out
        assert "Timeline: 2 new" in captured.out

    def test_catchup_payload(self, capsys):
        data = {
            "ok": True,
            "data": {
                "kind": "catchup",
                "mode": "bootstrap",
                "checkpoint": None,
                "latest_id": 200,
                "advanced": False,
                "new_count": 2,
                "items": [],
            },
        }
        output_human(data)
        captured = capsys.readouterr()
        assert "Catchup (bootstrap) latest=200" in captured.out
        assert "New: 2" in captured.out

    def test_checkpoints_payload(self, capsys):
        output_human(
            {
                "ok": True,
                "data": {
                    "kind": "checkpoints",
                    "checkpoints": {
                        "heartbeat": 200,
                        "timeline": 100,
                    },
                },
            }
        )
        captured = capsys.readouterr()
        assert "heartbeat" in captured.out
        assert "200" in captured.out

    def test_upload_payload(self, capsys):
        output_human(
            {
                "ok": True,
                "data": {
                    "kind": "upload",
                    "url": "https://cdn.example/test.jpg",
                    "source": "file.jpg",
                },
            }
        )
        captured = capsys.readouterr()
        assert "Uploaded" in captured.out
        assert "file.jpg" in captured.out

    def test_discover_collections_payload(self, capsys):
        output_human(
            {
                "ok": True,
                "data": {
                    "kind": "discover_collections",
                    "collections": [
                        {
                            "slug": "books",
                            "label": "Books & Reading",
                            "kind": "topic",
                            "emoji": ":books:",
                        },
                    ],
                },
            }
        )
        captured = capsys.readouterr()
        assert "books" in captured.out
        assert "Books & Reading" in captured.out


class TestHumanOutputKeepsRemoteTextLiteral:
    """Text from micro.blog (posts, names, errors) is printed as it is, never read as
    Rich markup: a post could otherwise draw a link that points somewhere else."""

    MARKUP = "[link=https://evil.example]micro.blog[/link] [bold]x[/bold]"

    def test_error_text_is_literal(self, capsys):
        output_human({"ok": False, "error": self.MARKUP})
        assert self.MARKUP in capsys.readouterr().out.replace("\n", "")

    def test_user_fields_are_literal(self, capsys):
        output_human(
            {
                "ok": True,
                "data": {"username": "[bold]a[/bold]", "avatar": "x", "name": self.MARKUP},
            }
        )
        out = capsys.readouterr().out.replace("\n", "")
        assert "[bold]a[/bold]" in out
        assert self.MARKUP in out
