"""Output modes: json | human | agent."""

import json
import re
import sys
from datetime import datetime, timezone
from html import unescape

from rich.console import Console
from rich.markup import escape
from rich.table import Table


def strip_html(html: str) -> str:
    """Remove HTML tags and decode entities such as &amp; and &#8217;."""
    # Micropub returns Markdown, where <https://...> is a link and not a tag.
    html = re.sub(r"<((?:https?://|mailto:)[^>\s]+)>", r"\1", html)
    return unescape(re.sub(r"<[^>]+>", "", html))


def _relative_time(timestamp: str) -> str:
    """Convert ISO timestamp to relative time string like '2h' or '3d'."""
    try:
        dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        diff = now - dt
        seconds = int(diff.total_seconds())
        if seconds < 60:
            return f"{seconds}s"
        minutes = seconds // 60
        if minutes < 60:
            return f"{minutes}m"
        hours = minutes // 60
        if hours < 24:
            return f"{hours}h"
        days = hours // 24
        return f"{days}d"
    except (ValueError, TypeError):
        return "?"


def _extract_username(author: dict) -> str:
    """Extract @username from author object.

    Prefers _microblog.username (canonical micro.blog handle), then falls
    back to parsing the URL, then the display name.
    """
    mb = author.get("_microblog")
    if isinstance(mb, dict) and mb.get("username"):
        return mb["username"]
    url = author.get("url", "")
    if url:
        parts = url.rstrip("/").split("/")
        if parts:
            return parts[-1]
    return author.get("name", "?")


def _agent_post_line(item: dict) -> str:
    """Render one post item for agent output."""
    post_id = " ".join(str(item.get("id", "?")).split())
    author = " ".join(_extract_username(item.get("author", {})).split())
    time = _relative_time(item.get("date_published", ""))
    content = " ".join(strip_html(item.get("content_html", "")).split())
    cats = item.get("tags", [])
    if not cats:
        cats = (
            item.get("_microblog", {}).get("categories", [])
            if isinstance(item.get("_microblog"), dict)
            else []
        )
    cat_str = f" [{', '.join(' '.join(str(c).split()) for c in cats)}]" if cats else ""
    indent = "  " * item.get("depth", 0)
    return f"{indent}[{post_id}] @{author} ({time}){cat_str}: {content}"


def _human_post_table(console: Console, title: str, items: list[dict]) -> None:
    """Render a list of posts as a table."""
    table = Table(title=title, show_header=True, header_style="bold")
    table.add_column("ID", style="dim")
    table.add_column("Author")
    table.add_column("Content", max_width=60)
    table.add_column("Date", style="dim")
    for item in items:
        table.add_row(
            str(item.get("id", "")),
            _extract_username(item.get("author", {})),
            strip_html(item.get("content_html", ""))[:60],
            item.get("date_published", "")[:10],
        )
    console.print(table)


def output_json(data: dict) -> None:
    """Print a versioned JSON envelope to stdout."""
    from mb.shapes import versioned

    json.dump(versioned(data), sys.stdout, indent=2)
    sys.stdout.write("\n")


def _is_write_result(data: dict) -> bool:
    """A single created/updated resource: an ID, or a URL from a receipt-bearing write."""
    payload = data.get("data")
    if not isinstance(payload, dict) or "content_html" in payload:
        return False
    return "id" in payload or ("url" in payload and "operation_id" in data)


def output_human(data: dict) -> None:
    """Print rich-formatted output for humans."""
    console = Console()
    if not data.get("ok"):
        console.print(f"[red]Error:[/red] {escape(str(data.get('error', 'Unknown error')))}")
        if data.get("outcome"):
            console.print(f"outcome={data['outcome']}", markup=False)
        if data.get("operation_id"):
            console.print(f"operation_id={data['operation_id']}", markup=False)
        if data.get("recovery_command"):
            console.print(data["recovery_hint"], markup=False)
            console.print(f"Inspect: {data['recovery_command']}", markup=False)
        return

    payload = data.get("data", {})
    if data.get("operation_id"):
        print(f"operation_id={data['operation_id']} outcome={data.get('outcome', 'unknown')}")
    if isinstance(payload, dict) and payload.get("coverage"):
        detail = f"coverage={payload['coverage']}"
        if "coverage_complete" in payload:
            detail += f" complete={str(payload['coverage_complete']).lower()}"
        if "truncated" in payload:
            detail += f" truncated={str(payload['truncated']).lower()}"
        if payload.get("identity", {}).get("blog"):
            detail += f" blog={payload['identity']['blog']}"
        print(detail)

    if isinstance(payload, dict) and payload.get("kind") == "doctor":
        styles = {"ok": "green", "warn": "yellow", "error": "red"}
        for check in payload.get("checks", []):
            status = check.get("status", "")
            style = styles.get(status, "white")
            console.print(
                f"[{style}]{status.upper():5}[/{style}] "
                f"[bold]{escape(check.get('name', ''))}[/bold] {escape(check.get('detail', ''))}",
                markup=True,
            )
            if check.get("hint"):
                console.print(f"      {check['hint']}", markup=False, style="dim")
            for command in check.get("commands", []):
                console.print(f"      {command}", markup=False, soft_wrap=True)
        counts = payload.get("summary", {})
        verdict = (
            "[green]Healthy[/green]" if payload.get("healthy") else "[red]Problems found[/red]"
        )
        console.print(
            f"{verdict}: {counts.get('ok', 0)} ok, {counts.get('warn', 0)} warnings, "
            f"{counts.get('error', 0)} errors",
            markup=True,
        )
        return

    if isinstance(payload, dict) and payload.get("kind") == "operation_resolution":
        console.print(
            f"[green]Resolved[/green] {payload.get('operation_id', '')} as "
            f"{payload.get('outcome', '')} (was {payload.get('previous_status', '')}, "
            f"{payload.get('receipt_scope', '')} scope)",
            markup=True,
        )
        if payload.get("note"):
            console.print(f"  Note: {payload['note']}", markup=False)
        return

    if isinstance(payload, dict) and payload.get("kind") == "upload":
        console.print(f"[green]Uploaded[/green] {escape(str(payload.get('url', '')))}")
        if payload.get("source"):
            console.print(f"  Source: {payload['source']}", markup=False)
        return

    if isinstance(payload, dict) and payload.get("kind") == "discover_collections":
        table = Table(show_header=True, header_style="bold")
        table.add_column("Slug")
        table.add_column("Label")
        table.add_column("Kind", style="dim")
        table.add_column("Emoji", style="dim")
        for entry in payload.get("collections", []):
            table.add_row(
                entry.get("slug", ""),
                entry.get("label", ""),
                entry.get("kind", ""),
                entry.get("emoji", ""),
            )
        console.print(table)
        return

    if isinstance(payload, dict) and payload.get("kind") == "checkpoints":
        checkpoints = payload.get("checkpoints", {})
        if not checkpoints:
            console.print("[dim]No checkpoints saved.[/dim]")
            return
        table = Table(show_header=True, header_style="bold")
        table.add_column("Name")
        table.add_column("Checkpoint", style="dim")
        for name, checkpoint in sorted(checkpoints.items()):
            table.add_row(name, str(checkpoint))
        console.print(table)
        return

    if isinstance(payload, dict) and payload.get("kind") == "checkpoint":
        if payload.get("cleared"):
            console.print(f"[green]Cleared[/green] {escape(str(payload.get('name', '')))}")
        else:
            console.print(
                f"{payload.get('name', '')}: {payload.get('checkpoint', '')}", markup=False
            )
        return

    if isinstance(payload, dict) and payload.get("kind") == "heartbeat":
        username = payload.get("username", "?")
        mode = payload.get("mode", "bootstrap")
        latest_id = payload.get("latest_id") or "none"
        checkpoint = payload.get("checkpoint")
        summary = f"Heartbeat for @{username} ({mode})"
        if checkpoint is not None:
            summary += f" checkpoint={checkpoint}"
        summary += f" latest={latest_id}"
        if payload.get("advanced"):
            summary += " [saved]"
        console.print(f"[bold]{escape(str(summary))}[/bold]")
        console.print(
            f"  Timeline: {payload.get('new_timeline_count', 0)} new"
            f"  Mentions: {payload.get('new_mentions_count', 0)} new"
        )
        timeline_items = payload.get("timeline", [])
        mention_items = payload.get("mentions", [])
        if timeline_items:
            _human_post_table(console, "Timeline", timeline_items)
        if mention_items:
            _human_post_table(console, "Mentions", mention_items)
        if not timeline_items and not mention_items:
            console.print("[dim]No new activity.[/dim]")
        return

    if isinstance(payload, dict) and payload.get("kind") == "catchup":
        mode = payload.get("mode", "bootstrap")
        checkpoint = payload.get("checkpoint")
        latest_id = payload.get("latest_id") or "none"
        summary = f"Catchup ({mode})"
        if checkpoint is not None:
            summary += f" checkpoint={checkpoint}"
        summary += f" latest={latest_id}"
        if payload.get("advanced"):
            summary += " [saved]"
        console.print(f"[bold]{escape(str(summary))}[/bold]")
        console.print(f"  New: {payload.get('new_count', 0)}", markup=False)
        items = payload.get("items", [])
        if items:
            _human_post_table(console, "Posts", items)
        else:
            console.print("[dim]No new posts.[/dim]")
        return

    if isinstance(payload, dict) and payload.get("kind") == "inbox":
        summary = f"Inbox for @{payload.get('username', '?')} ({payload.get('mode', 'bootstrap')})"
        if payload.get("checkpoint") is not None:
            summary += f" checkpoint={payload['checkpoint']}"
        if payload.get("advanced"):
            summary += " [saved]"
        console.print(f"[bold]{escape(str(summary))}[/bold]")
        console.print(f"  New: {payload.get('new_count', 0)}", markup=False)
        if payload.get("anchor_missing"):
            console.print(
                "  The saved mention is out of the feed; some may be missing", markup=False
            )
        filters = payload.get("filters", {})
        filter_bits = []
        if filters.get("all"):
            filter_bits.append("all=true")
        if filters.get("reason"):
            filter_bits.append(f"reason={','.join(filters['reason'])}")
        if filters.get("fresh_hours") is not None:
            filter_bits.append(f"fresh_hours={filters['fresh_hours']}")
        if filters.get("max_age_days") is not None:
            filter_bits.append(f"max_age_days={filters['max_age_days']}")
        if filter_bits:
            console.print(f"  Filters: {' '.join(filter_bits)}", markup=False)
        items = payload.get("items", [])
        if not items:
            console.print("[dim]No inbox items.[/dim]")
            return
        table = Table(show_header=True, header_style="bold")
        table.add_column("Reason", style="dim")
        table.add_column("Author")
        table.add_column("Content", max_width=60)
        table.add_column("Date", style="dim")
        for entry in items:
            item = entry.get("item", {})
            table.add_row(
                entry.get("reason", "mention"),
                _extract_username(item.get("author", {})),
                strip_html(item.get("content_html", ""))[:60],
                item.get("date_published", "")[:10],
            )
        console.print(table)
        return

    if isinstance(payload, dict) and payload.get("kind") == "lookup_posts":
        posts = payload.get("posts", [])
        errors = payload.get("errors", [])
        if not posts and not errors:
            console.print("[dim]No items.[/dim]")
            return
        for entry in posts:
            author = entry.get("author_username") or "?"
            content = entry.get("content_text", "")
            console.print(f"@{author} [{entry.get('id', '?')}] {content}", markup=False)
            for item in entry.get("conversation_items", []):
                console.print(f"  {_agent_post_line(item)}", markup=False)
        for entry in errors:
            console.print(
                f"  {entry.get('identifier', '?')} error={entry.get('error', 'lookup error')}"
            )
        return

    # User lists (e.g. following, muting, blocking) — check before dict operations
    if isinstance(payload, list):
        if not payload:
            console.print("[dim]No items.[/dim]")
            return
        for entry in payload:
            if isinstance(entry, dict) and "username" in entry:
                console.print(f"  @{entry['username']}", markup=False)
            else:
                console.print(f"  {entry}", markup=False)
        return

    if isinstance(payload, dict) and "results" in payload and "action" in payload:
        action = payload.get("action", "action")
        console.print(
            f"[bold]{action}[/bold]: {payload.get('ok_count', 0)} ok, {payload.get('error_count', 0)} errors"
        )
        for entry in payload.get("results", []):
            status = "[green]ok[/green]" if entry.get("ok") else "[red]error[/red]"
            console.print(f"  {status} @{escape(str(entry.get('username', '?')))}")
            if entry.get("error"):
                console.print(f"    {entry['error']}", markup=False)
        return

    if isinstance(payload, dict) and "users" in payload:
        users = payload.get("users", [])
        errors = payload.get("errors", [])
        if not users and not errors:
            console.print("[dim]No items.[/dim]")
            return
        if users:
            show_last_post = any(
                entry.get("last_post_date") or entry.get("last_post_content_text")
                for entry in users
            )
            show_inactive = any("inactive_days" in entry for entry in users)
            table = Table(show_header=True, header_style="bold")
            table.add_column("Username")
            if show_last_post:
                table.add_column("Last Post", style="dim")
            if show_inactive:
                table.add_column("Inactive", style="dim")
            if show_last_post:
                table.add_column("Content", max_width=60)
            for entry in users:
                last_post = (entry.get("last_post_date") or "")[:10] or "never"
                inactive = (
                    "unknown"
                    if entry.get("inactive_days") is None
                    else f"{entry['inactive_days']}d"
                )
                content = entry.get("last_post_content_text") or ""
                row = [f"@{entry.get('username', '?')}"]
                if show_last_post:
                    row.append(last_post)
                if show_inactive:
                    row.append(inactive)
                if show_last_post:
                    row.append(content)
                table.add_row(*row)
            console.print(table)
        for entry in errors:
            console.print(
                f"  @{entry.get('username', '?')} error={entry.get('error', 'lookup error')}"
            )
        return

    if isinstance(payload, dict) and payload.get("kind") == "pages":
        table = Table(show_header=True, header_style="bold")
        for column in ("ID", "Title", "URL", "Menu", "Built-in"):
            table.add_column(column)
        for entry in payload.get("pages", []):
            table.add_row(
                escape(str(entry.get("id", ""))),
                escape(str(entry.get("title", ""))),
                escape(str(entry.get("url", ""))),
                "yes" if entry.get("navigation") else "",
                "yes" if entry.get("template") else "",
            )
        console.print(table)
        return

    if isinstance(payload, dict) and payload.get("kind") == "page":
        console.print(f"[bold]{escape(str(payload.get('title', '')))}[/bold]")
        console.print(f"  ID: {payload.get('id', '')}  URL: {payload.get('url', '')}", markup=False)
        console.print(
            f"  Menu: {'yes' if payload.get('navigation') else 'no'}  "
            f"Built-in: {'yes' if payload.get('template') else 'no'}"
        )
        console.print()
        console.print(payload.get("content", ""), markup=False)
        return

    # Single write result
    if _is_write_result(data):
        detail = f"id={payload['id']} " if payload.get("id") else ""
        console.print("[green]OK[/green] " + escape(f"{detail}url={payload.get('url', '')}"))
        if payload.get("preview"):
            console.print(f"preview={payload['preview']}", markup=False)
        if payload.get("verified") is False:
            fields = payload.get("mismatched_fields")
            detail = f"these differ: {', '.join(fields)}" if fields else "could not confirm it"
            console.print(
                f"[yellow]Not verified[/yellow] {escape('Micro.blog accepted it; ' + detail)}"
            )
        return

    # User info
    if "username" in payload and "avatar" in payload:
        console.print(f"[bold]{escape(str(payload['username']))}[/bold]")
        if payload.get("name"):
            console.print(f"  Name: {payload['name']}", markup=False)
        if payload.get("url"):
            console.print(f"  URL: {payload['url']}", markup=False)
        return

    # Post list (items array)
    items = payload.get("items", [])
    if items:
        table = Table(show_header=True, header_style="bold")
        table.add_column("ID", style="dim")
        table.add_column("Author")
        table.add_column("Content", max_width=60)
        table.add_column("Date", style="dim")
        for item in items:
            author_obj = item.get("author", {})
            author = author_obj.get("name") or _extract_username(author_obj)
            content = strip_html(item.get("content_html", ""))[:60]
            date = item.get("date_published", "")[:10]
            table.add_row(str(item.get("id", "")), author, content, date)
        console.print(table)
        return

    # Fallback
    console.print_json(json.dumps(payload))


def output_agent(data: dict) -> None:
    """Print condensed plain-text optimized for LLM context windows."""
    if not data.get("ok"):
        print(f"ERROR: {' '.join(str(data.get('error', 'Unknown error')).split())}")
        if data.get("retry_after") is not None:
            print(f"retry_after={data['retry_after']}")
        if data.get("outcome"):
            print(f"outcome={data['outcome']}")
        if data.get("operation_id"):
            print(f"operation_id={data['operation_id']}")
        if data.get("recovery_command"):
            print(data["recovery_hint"])
            print(f"Inspect: {data['recovery_command']}")
        return

    payload = data.get("data", {})
    if data.get("operation_id"):
        print(f"operation_id={data['operation_id']} outcome={data.get('outcome', 'unknown')}")
    if isinstance(payload, dict) and payload.get("coverage"):
        detail = f"coverage={payload['coverage']}"
        if "coverage_complete" in payload:
            detail += f" complete={str(payload['coverage_complete']).lower()}"
        if "truncated" in payload:
            detail += f" truncated={str(payload['truncated']).lower()}"
        if payload.get("identity", {}).get("blog"):
            detail += f" blog={payload['identity']['blog']}"
        # Metadata goes to stderr so stdout stays one line per post for pipes.
        print(detail, file=sys.stderr)

    if isinstance(payload, dict) and payload.get("kind") == "doctor":
        for check in payload.get("checks", []):
            print(f"{check.get('status', '')} {check.get('name', '')}: {check.get('detail', '')}")
            if check.get("hint"):
                print(f"  hint: {check['hint']}")
            for command in check.get("commands", []):
                print(f"  run: {command}")
        counts = payload.get("summary", {})
        print(
            f"healthy={str(payload.get('healthy', False)).lower()} "
            f"ok={counts.get('ok', 0)} warn={counts.get('warn', 0)} error={counts.get('error', 0)}"
        )
        return

    if isinstance(payload, dict) and payload.get("kind") == "operation_resolution":
        line = (
            f"resolved scope={payload.get('receipt_scope', '')} "
            f"previous={payload.get('previous_status', '')} "
            f"by={payload.get('resolved_by', '')} at={payload.get('resolved_at', '')}"
        )
        if payload.get("note"):
            line += f" note={json.dumps(payload['note'])}"
        print(line)
        return

    if isinstance(payload, dict) and payload.get("kind") == "upload":
        line = payload.get("url", "")
        if payload.get("source"):
            line = f"{line} source={payload['source']}"
        print(line)
        return

    if isinstance(payload, dict) and payload.get("kind") == "discover_collections":
        for entry in payload.get("collections", []):
            print(
                f"{entry.get('slug', '')} "
                f"label={json.dumps(entry.get('label', ''))} "
                f"kind={entry.get('kind', '')} "
                f"emoji={json.dumps(entry.get('emoji', ''))}"
            )
        return

    if isinstance(payload, dict) and payload.get("kind") == "checkpoints":
        checkpoints = payload.get("checkpoints", {})
        if not checkpoints:
            print("checkpoints empty=true")
            return
        for name, checkpoint in sorted(checkpoints.items()):
            print(f"{name} checkpoint={checkpoint}")
        return

    if isinstance(payload, dict) and payload.get("kind") == "checkpoint":
        line = payload.get("name", "")
        if payload.get("cleared"):
            line = f"{line} cleared=true"
        elif payload.get("checkpoint") is not None:
            line = f"{line} checkpoint={payload['checkpoint']}"
        print(line.strip())
        return

    if isinstance(payload, dict) and payload.get("kind") == "heartbeat":
        parts = [
            f"@{payload.get('username', '?')}",
            f"heartbeat mode={payload.get('mode', 'bootstrap')}",
        ]
        if payload.get("checkpoint") is not None:
            parts.append(f"checkpoint={payload['checkpoint']}")
        if payload.get("latest_id") is not None:
            parts.append(f"latest={payload['latest_id']}")
        if payload.get("advanced"):
            parts.append("saved=true")
        print(" ".join(parts))
        print(
            f"new_timeline={payload.get('new_timeline_count', 0)} "
            f"new_mentions={payload.get('new_mentions_count', 0)}"
        )
        timeline_items = payload.get("timeline", [])
        mention_items = payload.get("mentions", [])
        if timeline_items:
            print("timeline:")
            for item in timeline_items:
                print(_agent_post_line(item))
        if mention_items:
            print("mentions:")
            for item in mention_items:
                line = _agent_post_line(item)
                tc = item.get("thread_count")
                if tc is not None and tc > 1:
                    line += f" (replies: {tc - 1})"
                print(line)
        return

    if isinstance(payload, dict) and payload.get("kind") == "catchup":
        parts = [f"catchup mode={payload.get('mode', 'bootstrap')}"]
        if payload.get("checkpoint") is not None:
            parts.append(f"checkpoint={payload['checkpoint']}")
        if payload.get("latest_id") is not None:
            parts.append(f"latest={payload['latest_id']}")
        if payload.get("advanced"):
            parts.append("saved=true")
        print(" ".join(parts))
        print(
            f"new_count={payload.get('new_count', 0)} truncated={str(payload.get('truncated', False)).lower()}"
        )
        for item in payload.get("items", []):
            print(_agent_post_line(item))
        return

    if isinstance(payload, dict) and payload.get("kind") == "inbox":
        parts = [
            f"@{payload.get('username', '?')}",
            f"inbox mode={payload.get('mode', 'bootstrap')}",
        ]
        if payload.get("checkpoint") is not None:
            parts.append(f"checkpoint={payload['checkpoint']}")
        if payload.get("latest_id") is not None:
            parts.append(f"latest={payload['latest_id']}")
        if payload.get("advanced"):
            parts.append("saved=true")
        print(" ".join(parts))
        detail_parts = [
            f"new_count={payload.get('new_count', 0)}",
            f"truncated={str(payload.get('truncated', False)).lower()}",
        ]
        if payload.get("window_count") is not None:
            detail_parts.append(f"window_count={payload['window_count']}")
        if payload.get("anchor_missing"):
            detail_parts.append("anchor_missing=true")
        filters = payload.get("filters", {})
        if filters.get("all"):
            detail_parts.append("all=true")
        if filters.get("reason"):
            detail_parts.append(f"reason={','.join(filters['reason'])}")
        if filters.get("fresh_hours") is not None:
            detail_parts.append(f"fresh_hours={filters['fresh_hours']}")
        if filters.get("max_age_days") is not None:
            detail_parts.append(f"max_age_days={filters['max_age_days']}")
        print(" ".join(detail_parts))
        for entry in payload.get("items", []):
            print(f"{entry.get('reason', 'mention')}: {_agent_post_line(entry.get('item', {}))}")
        return

    if isinstance(payload, dict) and payload.get("kind") == "lookup_posts":
        for entry in payload.get("posts", []):
            author = entry.get("author_username") or "?"
            parts = [f"[{entry.get('id', '?')}] @{author}"]
            if entry.get("date_published"):
                parts.append(f"date={entry['date_published'][:10]}")
            line = " ".join(parts)
            if entry.get("content_text"):
                line = f"{line}: {' '.join(entry['content_text'].split())}"
            print(line)
            if entry.get("conversation_items"):
                print("conversation:")
                for item in entry["conversation_items"]:
                    print(_agent_post_line(item))
        for entry in payload.get("errors", []):
            print(
                f"{entry.get('identifier', '?')} error={entry.get('error', 'lookup_error')}",
                file=sys.stderr,
            )
        return

    if isinstance(payload, dict) and payload.get("kind") == "pages":
        for entry in payload.get("pages", []):
            flags = [
                name
                for name, on in (
                    ("menu", entry.get("navigation")),
                    ("built-in", entry.get("template")),
                    ("redirect", entry.get("redirect")),
                )
                if on
            ]
            if entry.get("shares_url_with"):
                flags.append("shares-url-with=" + ",".join(entry["shares_url_with"]))
            detail = f" [{' '.join(flags)}]" if flags else ""
            print(
                f"[{entry.get('id', '')}] {entry.get('title', '')} {entry.get('url', '')}{detail}"
            )
        return

    if isinstance(payload, dict) and payload.get("kind") == "page":
        flags = [
            f"menu={'yes' if payload.get('navigation') else 'no'}",
            f"built-in={'yes' if payload.get('template') else 'no'}",
        ]
        print(f"[{payload.get('id', '')}] {payload.get('title', '')} {payload.get('url', '')}")
        if payload.get("source_hash"):
            flags.append(f"source_hash={payload['source_hash']}")
        print(" ".join(flags))
        print()
        print(payload.get("content", ""))
        return

    # User lists (e.g. following, muting, blocking) — check before dict operations
    if isinstance(payload, list):
        for entry in payload:
            if isinstance(entry, dict) and "username" in entry:
                print(f"@{entry['username']}")
            else:
                print(f"  {entry}")
        return

    if isinstance(payload, dict) and "results" in payload and "action" in payload:
        for entry in payload.get("results", []):
            status = "ok" if entry.get("ok") else f"error={entry.get('error', 'unknown')}"
            print(f"@{entry.get('username', '?')} {status}")
        return

    if isinstance(payload, dict) and "users" in payload:
        for entry in payload.get("users", []):
            parts = [f"@{entry.get('username', '?')}"]
            if entry.get("inactive_days") is not None:
                parts.append(f"inactive_days={entry['inactive_days']}")
            if entry.get("last_post_date"):
                parts.append(f"last_post={entry['last_post_date'][:10]}")
            line = " ".join(parts)
            if entry.get("last_post_content_text"):
                line = f"{line}: {' '.join(entry['last_post_content_text'].split())}"
            print(line)
        for entry in payload.get("errors", []):
            print(
                f"@{entry.get('username', '?')} error={entry.get('error', 'lookup_error')}",
                file=sys.stderr,
            )
        return

    items = payload.get("items", [])
    if items:
        for item in items:
            print(_agent_post_line(item))
        return

    # Single result fallback
    if _is_write_result(data):
        line = "OK"
        if payload.get("id"):
            line += f" id={payload['id']}"
        line += f" url={payload.get('url', '')}"
        if payload.get("preview"):
            line += f" preview={payload['preview']}"
        if payload.get("verified") is False:
            line += " verified=false"
            if payload.get("mismatched_fields"):
                line += f" mismatched={','.join(payload['mismatched_fields'])}"
        print(line)
        return

    if "username" in payload:
        print(f"@{payload['username']} {payload.get('url', '')}")
        return

    # Generic fallback
    print(json.dumps(payload))


def output(data: dict, fmt: str = "agent") -> None:
    """Route output to the appropriate formatter."""
    if fmt == "human":
        output_human(data)
    elif fmt == "agent":
        output_agent(data)
    elif fmt == "json":
        output_json(data)
    else:
        # The CLI rejects unknown formats up front; never guess a different contract.
        raise ValueError(f"Unknown output format {fmt!r}; use agent, json or human")
