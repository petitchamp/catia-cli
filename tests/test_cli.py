from __future__ import annotations

import pytest

from catia_cli.cli import build_parser, main


def test_parser_accepts_document_alias() -> None:
    parser = build_parser()

    args = parser.parse_args(["docs", "list"])

    assert args.command == "docs"
    assert args.documents_command == "list"


def test_parser_accepts_api_call() -> None:
    parser = build_parser()

    args = parser.parse_args(["api", "call", "app.start_command", "Pad", "--kw", "foo=1"])

    assert args.command == "api"
    assert args.api_command == "call"
    assert args.path == "app.start_command"
    assert args.args == ["Pad"]
    assert args.kw == ["foo=1"]


def test_parser_accepts_top_level_api_aliases() -> None:
    parser = build_parser()

    get_args = parser.parse_args(["get", "app.name"])
    set_args = parser.parse_args(["set", "app.visible", "True"])
    call_args = parser.parse_args(["call", "app.start_command", "Pad"])
    inspect_args = parser.parse_args(["inspect", "app.active_document"])

    assert get_args.command == "get"
    assert get_args.api_command == "get"
    assert get_args.path == "app.name"
    assert set_args.command == "set"
    assert set_args.api_command == "set"
    assert set_args.path == "app.visible"
    assert set_args.value == "True"
    assert call_args.command == "call"
    assert call_args.api_command == "call"
    assert call_args.path == "app.start_command"
    assert call_args.args == ["Pad"]
    assert inspect_args.command == "inspect"
    assert inspect_args.api_command == "inspect"
    assert inspect_args.path == "app.active_document"


def test_version_flag(capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])

    assert exc_info.value.code == 0
    assert "catia-cli" in capsys.readouterr().out
