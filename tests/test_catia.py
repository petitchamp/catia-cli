from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from catia_cli.catia import (
    CatiaCliError,
    application_info,
    close_document,
    export_document,
    list_documents,
    new_document,
    open_document,
    save_document,
)


@dataclass
class FakeDocument:
    name: str
    type: str = "Part"
    full_name: str = ""
    saved: bool = False
    closed: bool = False
    exported: tuple[str, str] | None = None

    def save(self) -> None:
        self.saved = True

    def save_as(self, path: str) -> None:
        self.full_name = path
        self.saved = True

    def close(self) -> None:
        self.closed = True

    def export_data(self, path: str, export_format: str) -> None:
        self.exported = (path, export_format)


class FakeDocuments:
    def __init__(self) -> None:
        self.items: list[FakeDocument] = []
        self.opened: list[str] = []

    @property
    def count(self) -> int:
        return len(self.items)

    def item(self, index: int) -> FakeDocument:
        return self.items[index - 1]

    def add(self, document_type: str) -> FakeDocument:
        document = FakeDocument(f"New {document_type}", document_type)
        self.items.append(document)
        return document

    def open(self, path: str) -> FakeDocument:
        self.opened.append(path)
        document = FakeDocument(path.rsplit("\\", 1)[-1], "Part", path)
        self.items.append(document)
        return document


@dataclass
class FakeApplication:
    documents: FakeDocuments = field(default_factory=FakeDocuments)
    name: str = "CATIA"
    version: str = "V5"

    @property
    def active_document(self) -> FakeDocument | None:
        if not self.documents.items:
            return None
        return self.documents.items[-1]


def test_application_info_reports_active_document() -> None:
    app = FakeApplication()
    app.documents.items.append(FakeDocument("sample.CATPart"))

    assert application_info(app) == {
        "name": "CATIA",
        "version": "V5",
        "active_document": "sample.CATPart",
    }


def test_list_documents_returns_summaries() -> None:
    app = FakeApplication()
    app.documents.items.extend(
        [
            FakeDocument("a.CATPart", "Part", "C:\\work\\a.CATPart", True),
            FakeDocument("b.CATProduct", "Product", "C:\\work\\b.CATProduct", False),
        ]
    )

    summaries = list_documents(app)

    assert [summary.name for summary in summaries] == ["a.CATPart", "b.CATProduct"]
    assert [summary.saved for summary in summaries] == ["yes", "no"]


def test_new_document_validates_type() -> None:
    app = FakeApplication()

    document = new_document(app, "part")

    assert document.type == "Part"
    with pytest.raises(CatiaCliError, match="Invalid document type"):
        new_document(app, "Assembly")


def test_open_and_save_document() -> None:
    app = FakeApplication()

    document = open_document(app, "C:\\work\\part.CATPart")
    save_document(app, name="part.CATPart", save_as="C:\\work\\saved.CATPart")

    assert document.full_name == "C:\\work\\saved.CATPart"
    assert document.saved is True


def test_export_uses_file_extension_as_format() -> None:
    app = FakeApplication()
    app.documents.items.append(FakeDocument("part.CATPart"))

    document = export_document(app, "C:\\work\\part.step")

    assert document.exported == ("C:\\work\\part.step", "step")


def test_close_can_save_first() -> None:
    app = FakeApplication()
    app.documents.items.append(FakeDocument("part.CATPart"))

    document = close_document(app, save=True)

    assert document.saved is True
    assert document.closed is True
