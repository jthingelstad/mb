"""Page commands: the blog's standalone pages (About, Now, Uses...), addressed by ID.

Micro.blog's Micropub API addresses pages by URL, and two pages can share a URL: a
built-in About and a custom About both live at /about/. An update by that URL can
land on the wrong one and still report success. These commands use Micro.blog's
XML-RPC page methods, which take the page's ID.
"""

import sys

import typer

from mb.commands import cli_write, get_format, get_service, output_or_exit
from mb.commands.post import _parse_file, _trim

app = typer.Typer(no_args_is_help=True, rich_markup_mode=None)

_OPERATION_ID = typer.Option(
    None,
    "--operation-id",
    help="Optional stable retry ID; omitted IDs start a new saved operation",
)


def _content(content: str | None, file: str | None) -> tuple[str | None, str | None]:
    """Return (title from the file's first # heading, content)."""
    if content is not None and file is not None:
        raise ValueError("Provide one content source: --content or --file")
    if file is not None:
        return _parse_file(file)
    if content == "-":
        return None, _trim(sys.stdin.read())
    return None, content


def _fail(message: str, fmt: str) -> None:
    output_or_exit({"ok": False, "error": message, "code": 400}, fmt)


@app.command("list")
def list_pages(ctx: typer.Context):
    """List the blog's pages with their IDs, built-in ones included."""
    output_or_exit(get_service(ctx).pages(), get_format(ctx))


@app.command("get")
def get_page(ctx: typer.Context, page_id: str = typer.Argument(..., help="Page ID")):
    """Fetch one page, with its full content."""
    output_or_exit(get_service(ctx).page(page_id), get_format(ctx))


@app.command("new")
def new_page(
    ctx: typer.Context,
    title: str | None = typer.Option(None, "--title", "-t", help="Page title (also sets its URL)"),
    content: str = typer.Option(None, "--content", help="Page content (use '-' for stdin)"),
    file: str = typer.Option(None, "--file", help="Markdown file; a first # heading is the title"),
    nav: bool = typer.Option(True, "--nav/--no-nav", help="Show the page in the blog's menu"),
    operation_id: str | None = _OPERATION_ID,
):
    """Create a page."""
    fmt = get_format(ctx)
    try:
        file_title, body = _content(content, file)
    except (ValueError, OSError) as exc:
        _fail(str(exc), fmt)
        return
    title = title or file_title
    if not title or not body:
        _fail("A page needs a title and content", fmt)
    service = get_service(ctx)
    output_or_exit(
        cli_write(
            ctx,
            service,
            "page_create",
            operation_id,
            dict(title=title, content=body, navigation=nav),
        ),
        fmt,
    )


@app.command("edit")
def edit_page(
    ctx: typer.Context,
    page_id: str = typer.Argument(..., help="Page ID (run: mb page list)"),
    title: str | None = typer.Option(None, "--title", "-t", help="New title"),
    content: str = typer.Option(None, "--content", help="New content (use '-' for stdin)"),
    file: str = typer.Option(
        None,
        "--file",
        help="Markdown file with the new content; a first # heading replaces the title",
    ),
    nav: bool | None = typer.Option(
        None, "--nav/--no-nav", help="Show or hide the page in the blog's menu"
    ),
    source_hash: str | None = typer.Option(
        None,
        "--source-hash",
        help="source_hash from page get; refuse the edit if the page changed since",
    ),
    operation_id: str | None = _OPERATION_ID,
):
    """Edit a page. Fields left out stay as they are."""
    fmt = get_format(ctx)
    try:
        file_title, body = _content(content, file)
    except (ValueError, OSError) as exc:
        _fail(str(exc), fmt)
        return
    title = title or file_title
    if title is None and body is None and nav is None:
        _fail("Nothing to update: provide --title, --content, --file, --nav or --no-nav", fmt)
    output_or_exit(
        cli_write(
            ctx,
            get_service(ctx),
            "page_edit",
            operation_id,
            dict(
                page_id=page_id,
                title=title,
                content=body,
                navigation=nav,
                source_hash=source_hash,
            ),
        ),
        fmt,
    )


@app.command("delete")
def delete_page(
    ctx: typer.Context,
    page_id: str = typer.Argument(..., help="Page ID (run: mb page list)"),
    operation_id: str | None = _OPERATION_ID,
):
    """Delete a page. A built-in page's menu link goes with it."""
    output_or_exit(
        cli_write(ctx, get_service(ctx), "page_delete", operation_id, dict(page_id=page_id)),
        get_format(ctx),
    )
