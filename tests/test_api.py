from __future__ import annotations

from dataclasses import dataclass, field

from catia_cli.api import call_path, iter_api_members, render_value, resolve_path, set_path


@dataclass
class FakeCollection:
    values: list[object] = field(default_factory=list)

    def item(self, index: int | str) -> object:
        if isinstance(index, str):
            for value in self.values:
                if getattr(value, "name", None) == index:
                    return value
            raise KeyError(index)
        return self.values[index - 1]


@dataclass
class FakeDocument:
    name: str = "part.CATPart"
    saved_as: str | None = None

    def save_as(self, path: str) -> str:
        self.saved_as = path
        return path


@dataclass
class FakeApplication:
    visible: bool = True
    active_document: FakeDocument = field(default_factory=FakeDocument)
    documents: FakeCollection = field(default_factory=FakeCollection)

    def __post_init__(self) -> None:
        self.documents.values.append(self.active_document)


def test_resolve_path_reads_nested_property() -> None:
    app = FakeApplication()

    assert resolve_path(app, "app.active_document.name") == "part.CATPart"


def test_resolve_path_selects_collection_item() -> None:
    app = FakeApplication()

    assert resolve_path(app, "documents[1].name") == "part.CATPart"
    assert resolve_path(app, "documents[part.CATPart].name") == "part.CATPart"


def test_call_path_invokes_method_with_literal_args() -> None:
    app = FakeApplication()

    result = call_path(app, "active_document.save_as", ['"C:\\\\work\\\\part.CATPart"'], [])

    assert result == "C:\\work\\part.CATPart"
    assert app.active_document.saved_as == "C:\\work\\part.CATPart"


def test_set_path_sets_property_with_literal_value() -> None:
    app = FakeApplication()

    value = set_path(app, "app.visible", "False")

    assert value is False
    assert app.visible is False


def test_render_value_describes_object() -> None:
    rendered = render_value(FakeDocument())

    assert "FakeDocument" in rendered
    assert "part.CATPart" in rendered


def test_iter_api_members_finds_application_start_command() -> None:
    members = iter_api_members("start_command", limit=5)

    assert any(member.name == "start_command" for member in members)
