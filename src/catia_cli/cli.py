from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from catia_cli import __version__
from catia_cli.api import (
    call_path,
    class_members,
    iter_api_members,
    render_value,
    resolve_path,
    runtime_members,
    set_path,
)
from catia_cli.catia import (
    CatiaCliError,
    VALID_DOCUMENT_TYPES,
    application_info,
    close_document,
    connect,
    export_document,
    list_documents,
    new_document,
    open_document,
    save_document,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="catia-cli",
        description="Command line automation helpers for CATIA V5 using pycatia.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    app_parser = subparsers.add_parser("app", help="CATIA application commands.")
    app_subparsers = app_parser.add_subparsers(dest="app_command", required=True)
    app_info = app_subparsers.add_parser("info", help="Show CATIA application status.")
    app_info.set_defaults(handler=_handle_app_info)

    api_parser = subparsers.add_parser("api", help="Generic pycatia API commands.")
    api_subparsers = api_parser.add_subparsers(dest="api_command", required=True)
    _add_api_commands(api_subparsers)

    _add_api_commands(subparsers, include_discovery=False)

    docs_parser = subparsers.add_parser("documents", aliases=["docs"], help="Document commands.")
    docs_subparsers = docs_parser.add_subparsers(dest="documents_command", required=True)

    docs_list = docs_subparsers.add_parser("list", help="List open documents.")
    docs_list.set_defaults(handler=_handle_documents_list)

    docs_new = docs_subparsers.add_parser("new", help="Create a new document.")
    docs_new.add_argument("type", choices=VALID_DOCUMENT_TYPES)
    docs_new.add_argument("--save-as", metavar="PATH", help="Save the new document to PATH.")
    docs_new.set_defaults(handler=_handle_documents_new)

    docs_open = docs_subparsers.add_parser("open", help="Open a CATIA document.")
    docs_open.add_argument("path", type=Path)
    docs_open.add_argument(
        "--save-as",
        metavar="PATH",
        help="Immediately save the opened document to a new path.",
    )
    docs_open.set_defaults(handler=_handle_documents_open)

    docs_save = docs_subparsers.add_parser("save", help="Save a document.")
    docs_save.add_argument("--name", help="Open document name. Defaults to active document.")
    docs_save.add_argument("--as", dest="save_as", metavar="PATH", help="Save to a new path.")
    docs_save.set_defaults(handler=_handle_documents_save)

    docs_close = docs_subparsers.add_parser("close", help="Close a document.")
    docs_close.add_argument("--name", help="Open document name. Defaults to active document.")
    docs_close.add_argument("--save", action="store_true", help="Save before closing.")
    docs_close.set_defaults(handler=_handle_documents_close)

    docs_export = docs_subparsers.add_parser("export", help="Export a document.")
    docs_export.add_argument("path", type=Path)
    docs_export.add_argument("--name", help="Open document name. Defaults to active document.")
    docs_export.add_argument(
        "--format",
        dest="export_format",
        help="CATIA export format. Defaults to output file extension.",
    )
    docs_export.set_defaults(handler=_handle_documents_export)

    return parser


def _add_api_commands(
    subparsers: argparse._SubParsersAction,
    *,
    include_discovery: bool = True,
) -> None:
    if include_discovery:
        api_list = subparsers.add_parser(
            "list",
            help="List functions and properties available in the installed pycatia package.",
        )
        api_list.add_argument("query", nargs="?", help="Optional case-insensitive search text.")
        api_list.add_argument("--limit", type=int, default=100, help="Maximum rows to print.")
        api_list.set_defaults(api_command="list", handler=_handle_api_list)

        api_show = subparsers.add_parser("show", help="Show members for a pycatia class.")
        api_show.add_argument(
            "class_path",
            help="Example: pycatia.in_interfaces.application.Application",
        )
        api_show.set_defaults(api_command="show", handler=_handle_api_show)

    api_inspect = subparsers.add_parser(
        "inspect",
        help="Inspect a runtime pycatia object path from the running CATIA session.",
    )
    api_inspect.add_argument("path", help="Example: app.active_document.selection")
    api_inspect.set_defaults(api_command="inspect", handler=_handle_api_inspect)

    api_get = subparsers.add_parser("get", help="Read a runtime pycatia property/path.")
    api_get.add_argument("path", help="Example: app.active_document.name")
    api_get.set_defaults(api_command="get", handler=_handle_api_get)

    api_set = subparsers.add_parser("set", help="Set a runtime pycatia property/path.")
    api_set.add_argument("path", help="Example: app.visible")
    api_set.add_argument("value", help="Python literal or string value.")
    api_set.set_defaults(api_command="set", handler=_handle_api_set)

    api_call = subparsers.add_parser("call", help="Call any runtime pycatia method/path.")
    api_call.add_argument("path", help="Example: app.start_command")
    api_call.add_argument("args", nargs="*", help="Python literal or string positional arguments.")
    api_call.add_argument(
        "--kw",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Keyword argument. May be used more than once.",
    )
    api_call.set_defaults(api_command="call", handler=_handle_api_call)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        return args.handler(args)
    except CatiaCliError as exc:
        print(f"catia-cli: error: {exc}", file=sys.stderr)
        return 2


def _handle_app_info(_args: argparse.Namespace) -> int:
    info = application_info(connect())
    print(f"Application : {info['name']}")
    print(f"Version     : {info['version']}")
    print(f"Active doc  : {info['active_document']}")
    return 0


def _handle_api_list(args: argparse.Namespace) -> int:
    members = iter_api_members(args.query, limit=args.limit)
    if not members:
        print("No pycatia API members matched.")
        return 0

    rows = [
        (member.class_path, member.name, member.kind, member.signature, member.summary)
        for member in members
    ]
    _print_table(("Class", "Member", "Kind", "Signature", "Summary"), rows)
    return 0


def _handle_api_show(args: argparse.Namespace) -> int:
    members = class_members(args.class_path)
    if not members:
        print("No public members found.")
        return 0

    rows = [
        (member.name, member.kind, member.signature, member.summary)
        for member in members
    ]
    _print_table(("Member", "Kind", "Signature", "Summary"), rows)
    return 0


def _handle_api_inspect(args: argparse.Namespace) -> int:
    value = resolve_path(connect(), args.path)
    rows = runtime_members(value)
    if not rows:
        print("No public runtime members found.")
        return 0
    _print_table(("Member", "Kind", "Summary"), rows)
    return 0


def _handle_api_get(args: argparse.Namespace) -> int:
    print(render_value(resolve_path(connect(), args.path)))
    return 0


def _handle_api_set(args: argparse.Namespace) -> int:
    value = set_path(connect(), args.path, args.value)
    print(render_value(value))
    return 0


def _handle_api_call(args: argparse.Namespace) -> int:
    print(render_value(call_path(connect(), args.path, args.args, args.kw)))
    return 0


def _handle_documents_list(_args: argparse.Namespace) -> int:
    documents = list_documents(connect())
    if not documents:
        print("No open documents.")
        return 0

    rows = [
        (str(item.index), item.name, item.document_type, item.saved, item.full_name)
        for item in documents
    ]
    _print_table(("No.", "Name", "Type", "Saved", "Path"), rows)
    return 0


def _handle_documents_new(args: argparse.Namespace) -> int:
    application = connect()
    document = new_document(application, args.type)
    if args.save_as:
        save_document(application, save_as=args.save_as)
    print(f"Created {args.type} document: {_document_name(document)}")
    return 0


def _handle_documents_open(args: argparse.Namespace) -> int:
    application = connect()
    document = open_document(application, args.path)
    if args.save_as:
        save_document(application, save_as=args.save_as)
    print(f"Opened document: {_document_name(document)}")
    return 0


def _handle_documents_save(args: argparse.Namespace) -> int:
    document = save_document(connect(), name=args.name, save_as=args.save_as)
    print(f"Saved document: {_document_name(document)}")
    return 0


def _handle_documents_close(args: argparse.Namespace) -> int:
    document = close_document(connect(), name=args.name, save=args.save)
    print(f"Closed document: {_document_name(document)}")
    return 0


def _handle_documents_export(args: argparse.Namespace) -> int:
    document = export_document(
        connect(),
        args.path,
        name=args.name,
        export_format=args.export_format,
    )
    print(f"Exported document: {_document_name(document)} -> {args.path}")
    return 0


def _document_name(document: object) -> str:
    for attr in ("name", "Name"):
        if hasattr(document, attr):
            value = getattr(document, attr)
            return str(value() if callable(value) and attr[:1].islower() else value)
    return "<unnamed>"


def _print_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    widths = [
        max(len(headers[column]), *(len(row[column]) for row in rows))
        for column in range(len(headers))
    ]
    header_line = "  ".join(
        header.ljust(widths[index]) for index, header in enumerate(headers)
    )
    separator = "  ".join("-" * width for width in widths)
    print(header_line)
    print(separator)
    for row in rows:
        print("  ".join(value.ljust(widths[index]) for index, value in enumerate(row)))
