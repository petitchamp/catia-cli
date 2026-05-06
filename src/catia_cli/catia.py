from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


VALID_DOCUMENT_TYPES = ("Part", "Product", "Drawing")


class CatiaCliError(RuntimeError):
    """Raised for expected CLI-facing CATIA automation failures."""


@dataclass(frozen=True)
class DocumentSummary:
    index: int
    name: str
    document_type: str
    full_name: str
    saved: str


def connect(factory: Callable[[], Any] | None = None) -> Any:
    """Return the pycatia CATIA application object for a running CATIA session.

    The import is intentionally lazy so CLI help and tests can run on machines
    where CATIA/pycatia are not installed.
    """

    if factory is not None:
        try:
            return factory()
        except Exception as exc:  # pragma: no cover - depends on caller factory.
            raise CatiaCliError("Could not connect to CATIA using the provided factory.") from exc

    try:
        from pycatia.in_interfaces.application import Application
        from win32com.client import GetActiveObject
    except ImportError as exc:
        raise CatiaCliError(
            "pycatia is not installed. Install this project with "
            "`python -m pip install -e .` or install pycatia manually."
        ) from exc

    try:
        return Application(GetActiveObject("CATIA.Application"))
    except Exception as exc:  # pragma: no cover - depends on local COM state.
        try:
            from pythoncom import com_error
        except ImportError:
            com_error = ()  # type: ignore[assignment]

        if com_error and isinstance(exc, com_error):
            raise CatiaCliError(
                "Could not find a running CATIA V5 session. Start CATIA first, "
                "then run the command from the same Windows user session."
            ) from exc
        raise CatiaCliError(
            "Could not connect to CATIA. Start CATIA V5 first and run the command "
            "from the same Windows user session."
        ) from exc


def application_info(application: Any) -> dict[str, str]:
    active = get_active_document(application, required=False)
    return {
        "name": str(_value(application, "name", "Name", default="CATIA")),
        "version": str(_value(application, "version", "Version", default="unknown")),
        "active_document": document_name(active) if active is not None else "none",
    }


def list_documents(application: Any) -> list[DocumentSummary]:
    documents = _documents(application)
    summaries: list[DocumentSummary] = []

    for index, document in enumerate(_iter_collection(documents), start=1):
        summaries.append(
            DocumentSummary(
                index=index,
                name=document_name(document),
                document_type=document_type(document),
                full_name=str(
                    _value(document, "full_name", "FullName", "path", "Path", default="")
                ),
                saved=_saved_state(document),
            )
        )

    return summaries


def new_document(application: Any, document_type_: str) -> Any:
    document_type_ = _normalize_document_type(document_type_)
    documents = _documents(application)
    return _call(documents, ("add", "Add"), document_type_)


def open_document(application: Any, path: str | Path) -> Any:
    documents = _documents(application)
    return _call(documents, ("open", "Open"), str(Path(path)))


def save_document(
    application: Any,
    *,
    name: str | None = None,
    save_as: str | Path | None = None,
) -> Any:
    document = get_document(application, name=name)
    if save_as is not None:
        _call(document, ("save_as", "SaveAs"), str(Path(save_as)))
    else:
        _call(document, ("save", "Save"))
    return document


def close_document(
    application: Any,
    *,
    name: str | None = None,
    save: bool = False,
) -> Any:
    document = get_document(application, name=name)
    if save:
        _call(document, ("save", "Save"))
    _call(document, ("close", "Close"))
    return document


def export_document(
    application: Any,
    path: str | Path,
    *,
    name: str | None = None,
    export_format: str | None = None,
) -> Any:
    document = get_document(application, name=name)
    target = Path(path)
    format_name = export_format or _format_from_suffix(target)
    _call(document, ("export_data", "ExportData"), str(target), format_name)
    return document


def get_document(application: Any, *, name: str | None = None) -> Any:
    if name is None:
        return get_active_document(application)

    for document in _iter_collection(_documents(application)):
        if document_name(document).casefold() == name.casefold():
            return document

    raise CatiaCliError(f"No open CATIA document named `{name}`.")


def get_active_document(application: Any, *, required: bool = True) -> Any | None:
    try:
        document = _value(application, "active_document", "ActiveDocument")
    except CatiaCliError:
        document = None

    if document is None and required:
        raise CatiaCliError("CATIA has no active document.")
    return document


def document_name(document: Any) -> str:
    if document is None:
        return "none"
    return str(_value(document, "name", "Name", default="<unnamed>"))


def document_type(document: Any) -> str:
    type_name = _value(document, "type", "Type", default=None)
    if type_name:
        return str(type_name)

    name = document.__class__.__name__
    if name and name != "object":
        return name

    return "unknown"


def _documents(application: Any) -> Any:
    return _value(application, "documents", "Documents")


def _iter_collection(collection: Any) -> Iterable[Any]:
    if isinstance(collection, (list, tuple)):
        yield from collection
        return

    count = int(_value(collection, "count", "Count", default=0))
    item = _method(collection, "item", "Item")
    for index in range(1, count + 1):
        yield item(index)


def _normalize_document_type(document_type_: str) -> str:
    for valid in VALID_DOCUMENT_TYPES:
        if valid.casefold() == document_type_.casefold():
            return valid
    valid_values = ", ".join(VALID_DOCUMENT_TYPES)
    raise CatiaCliError(f"Invalid document type `{document_type_}`. Use one of: {valid_values}.")


def _format_from_suffix(path: Path) -> str:
    suffix = path.suffix.lstrip(".")
    if not suffix:
        raise CatiaCliError("Export format is required when the output path has no extension.")
    return suffix


def _saved_state(document: Any) -> str:
    value = _value(document, "saved", "Saved", default=None)
    if value is None:
        return "unknown"
    return "yes" if bool(value) else "no"


def _value(obj: Any, *names: str, default: Any = ...) -> Any:
    for name in names:
        if hasattr(obj, name):
            value = getattr(obj, name)
            return value() if callable(value) and name[:1].islower() else value

    if default is not ...:
        return default

    display = " or ".join(names)
    raise CatiaCliError(f"CATIA object does not expose `{display}`.")


def _method(obj: Any, *names: str) -> Callable[..., Any]:
    for name in names:
        if hasattr(obj, name):
            method = getattr(obj, name)
            if callable(method):
                return method
    display = " or ".join(names)
    raise CatiaCliError(f"CATIA object does not expose method `{display}`.")


def _call(obj: Any, names: tuple[str, ...], *args: Any) -> Any:
    for name in names:
        if hasattr(obj, name):
            method = getattr(obj, name)
            if callable(method):
                return method(*args)

    display = " or ".join(names)
    raise CatiaCliError(f"CATIA object does not expose method `{display}`.")
