"""Page commands over Micro.blog's XML-RPC page methods, with synthetic HTTP only."""

import json
import xmlrpc.client
from contextlib import ExitStack
from unittest.mock import patch

import httpx
import pytest
from typer.testing import CliRunner

from mb.api import MicroblogClient
from mb.cli import app
from mb.services import MicroblogService

BLOG = "https://agent.micro.blog/"
SECOND = "https://second.micro.blog/"
TOKEN = "synthetic-token"


def page(id, title, url, content, nav=True, template=False):
    return {
        "id": id,
        "title": title,
        "permalink": url,
        "description": content,
        "is_navigation": nav,
        "is_template": template,
        "is_redirect": False,
        "date_created": xmlrpc.client.DateTime("20261219T14:46:20Z"),
        "date_modified": xmlrpc.client.DateTime("20261219T14:46:20Z"),
    }


class Pages:
    def __init__(self, tmp_path, site_id=10):
        self.path = tmp_path
        self.site_id = site_id
        self.calls: list[tuple[str, tuple]] = []
        self.pages = {
            1: page(1, "About", BLOG + "about/", "Built-in placeholder", nav=False, template=True),
            2: page(2, "About", BLOG + "about/", "Old about text"),
            3: page(3, "Archive", BLOG + "archive/", "Archive placeholder", template=True),
            9: page(9, "Elsewhere", SECOND + "elsewhere/", "Another blog's page"),
        }
        self.fault: tuple[int, str] | None = None

    def respond(self, request):
        if request.url.path == "/account/verify":
            return httpx.Response(200, json={"username": "agent"})
        if request.url.params.get("q") == "config":
            first = {"uid": BLOG}
            if self.site_id is not None:
                first["microblog-site-id"] = self.site_id
            return httpx.Response(200, json={"destination": [first, {"uid": SECOND}]})
        assert request.url.path == "/xmlrpc", request.url
        params, method = xmlrpc.client.loads(request.content)
        self.calls.append((method, params))
        if self.fault:
            body = xmlrpc.client.dumps(xmlrpc.client.Fault(*self.fault), methodresponse=True)
            return httpx.Response(200, content=body.encode())
        if method == "microblog.getPages":
            value = [p for p in self.pages.values() if p["permalink"].startswith(BLOG)]
        elif method == "microblog.getPage":
            value = self.pages[params[0]]
        elif method == "microblog.editPage":
            self.pages[params[0]].update(params[3])
            value = True
        elif method == "microblog.newPage":
            new = page(20, params[3]["title"], BLOG + "now/", params[3]["description"])
            new["is_navigation"] = params[3]["is_navigation"]
            self.pages[20] = new
            value = "20"
        elif method == "microblog.deletePage":
            del self.pages[params[0]]
            value = True
        else:
            raise AssertionError(method)
        return httpx.Response(
            200, content=xmlrpc.client.dumps((value,), methodresponse=True).encode()
        )

    @property
    def writes(self):
        return [c for c in self.calls if c[0] not in {"microblog.getPage", "microblog.getPages"}]

    def invoke(self, args, fmt="json", input=None):
        client = MicroblogClient(TOKEN)
        client._client.close()
        client._client = httpx.Client(
            base_url="https://micro.blog", transport=httpx.MockTransport(self.respond)
        )
        service = MicroblogService(
            client, "default", BLOG, "cli", self.path / "receipts.sqlite", local_files=True
        )
        with ExitStack() as stack:
            stack.enter_context(client)
            stack.enter_context(patch("mb.commands.page.get_service", return_value=service))
            stack.enter_context(patch("mb.commands.get_service", return_value=service))
            result = CliRunner().invoke(app, ["--format", fmt, *args], input=input)
        assert not result.exception or isinstance(result.exception, SystemExit), result.exception
        if fmt == "json":
            return result, json.loads(result.output)
        return result, result.output


def test_list_shows_ids_and_marks_pages_sharing_a_url(tmp_path):
    pages = Pages(tmp_path)
    _, out = pages.invoke(["page", "list"])
    listed = {p["id"]: p for p in out["data"]["pages"]}
    assert set(listed) == {"1", "2", "3"}
    assert listed["1"]["template"] and not listed["1"]["navigation"]
    assert listed["2"]["shares_url_with"] == ["1"]
    assert "shares_url_with" not in listed["3"]
    assert pages.calls[0] == ("microblog.getPages", (10, "agent", TOKEN, 100, 0))


def test_list_agent_output_is_one_line_per_page(tmp_path):
    _, text = Pages(tmp_path).invoke(["page", "list"], fmt="agent")
    lines = text.strip().splitlines()
    assert lines[0] == f"[1] About {BLOG}about/ [built-in shares-url-with=2]"
    assert lines[1] == f"[2] About {BLOG}about/ [menu shares-url-with=1]"


def test_get_returns_full_content(tmp_path):
    _, out = Pages(tmp_path).invoke(["page", "get", "2"])
    assert out["data"]["content"] == "Old about text"
    assert out["data"]["published"] == "20261219T14:46:20Z"


def test_edit_targets_the_id_and_keeps_unchanged_fields(tmp_path):
    pages = Pages(tmp_path)
    _, out = pages.invoke(["page", "edit", "2", "--content", "New about text"])
    assert out["ok"] and out["outcome"] == "applied"
    assert out["data"]["verified"] is True
    assert out["data"]["url"] == BLOG + "about/"
    assert pages.writes == [
        (
            "microblog.editPage",
            (
                2,
                "agent",
                TOKEN,
                {"title": "About", "description": "New about text", "is_navigation": True},
            ),
        )
    ]
    # The built-in page at the same URL is untouched.
    assert pages.pages[1]["description"] == "Built-in placeholder"


def test_edit_from_file_and_stdin(tmp_path):
    pages = Pages(tmp_path)
    source = tmp_path / "about.md"
    source.write_text("# About Otto\n\nFrom a file.\n")
    pages.invoke(["page", "edit", "2", "--file", str(source)])
    assert pages.pages[2]["title"] == "About Otto"
    assert pages.pages[2]["description"] == "From a file."
    pages.invoke(["page", "edit", "2", "--content", "-"], input="From stdin\n")
    assert pages.pages[2]["description"] == "From stdin"


def test_builtin_page_menu_toggles_but_its_text_is_refused(tmp_path):
    pages = Pages(tmp_path)
    _, out = pages.invoke(["page", "edit", "3", "--no-nav"])
    assert out["ok"] and pages.pages[3]["is_navigation"] is False
    assert pages.pages[3]["description"] == "Archive placeholder"
    before = len(pages.writes)
    result, out = pages.invoke(["page", "edit", "1", "--content", "Replace it"])
    assert result.exit_code == 1 and out["code"] == 409 and out["outcome"] == "not_applied"
    assert len(pages.writes) == before


def test_page_of_another_blog_is_refused_before_any_write(tmp_path):
    pages = Pages(tmp_path)
    for args in (["page", "edit", "9", "--content", "x"], ["page", "delete", "9"]):
        result, out = pages.invoke(args)
        assert result.exit_code == 1 and out["code"] == 403
    _, out = pages.invoke(["page", "get", "9"])
    assert out["code"] == 403
    assert pages.writes == []


@pytest.mark.parametrize(
    "args",
    [
        ["page", "edit", "2"],
        ["page", "edit", "2", "--content", " "],
        ["page", "edit", "about", "--content", "x"],
        ["page", "delete", "0"],
        ["page", "new", "--title", "Now"],
        ["page", "new", "--content", "Body"],
    ],
)
def test_invalid_page_writes_send_nothing(tmp_path, args):
    pages = Pages(tmp_path)
    result, out = pages.invoke(args)
    assert result.exit_code == 1 and not out["ok"]
    assert pages.writes == []


def test_new_page_reads_back_what_was_created(tmp_path):
    pages = Pages(tmp_path)
    _, out = pages.invoke(["page", "new", "--title", "Now", "--content", "Doing", "--no-nav"])
    assert out["ok"] and out["data"]["id"] == "20" and out["data"]["url"] == BLOG + "now/"
    assert out["data"]["verified"] is True and out["data"]["navigation"] is False
    method, params = pages.writes[0]
    assert method == "microblog.newPage" and params[0] == 10


def test_repeated_operation_id_is_not_resent(tmp_path):
    pages = Pages(tmp_path)
    args = ["page", "new", "--title", "Now", "--content", "Doing", "--operation-id", "now-1"]
    pages.invoke(args)
    _, out = pages.invoke(args)
    assert out["ok"] and len(pages.writes) == 1


def test_unverified_write_stays_unverified_on_retry(tmp_path):
    pages = Pages(tmp_path)
    original = pages.respond

    def stale_read_back(request):
        response = original(request)
        if request.url.path == "/xmlrpc" and pages.calls[-1][0] == "microblog.editPage":
            pages.pages[2]["description"] = "Old about text"  # The edit did not stick.
        return response

    pages.respond = stale_read_back
    args = ["page", "edit", "2", "--content", "New", "--operation-id", "about-1"]
    _, first = pages.invoke(args)
    assert first["ok"] and first["data"]["verified"] is False
    _, again = pages.invoke(args)
    assert again["data"]["verified"] is False and len(pages.writes) == 1
    _, text = pages.invoke(args, fmt="agent")
    assert "verified=false" in text


def test_delete_sends_the_id(tmp_path):
    pages = Pages(tmp_path)
    _, out = pages.invoke(["page", "delete", "2"])
    assert out["ok"] and out["data"]["deleted"] is True
    assert pages.writes == [("microblog.deletePage", (2, "agent", TOKEN))]
    assert 1 in pages.pages


def test_fault_is_reported_with_the_token_redacted(tmp_path):
    pages = Pages(tmp_path)
    pages.fault = (500, f"Page title can't be blank for {TOKEN}")
    result, out = pages.invoke(["page", "list"])
    assert result.exit_code == 1 and out["code"] == 500
    assert TOKEN not in out["error"] and "[redacted]" in out["error"]


def test_blog_without_site_id_refuses_page_commands(tmp_path):
    pages = Pages(tmp_path, site_id=None)
    for args in (["page", "list"], ["page", "new", "--title", "Now", "--content", "x"]):
        result, out = pages.invoke(args)
        assert result.exit_code == 1 and out["code"] == 502
    assert pages.calls == []
