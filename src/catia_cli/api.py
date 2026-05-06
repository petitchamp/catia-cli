from __future__ import annotations

import ast
import importlib
import inspect
import json
import pkgutil
import re
from dataclasses import dataclass
from typing import Any, Iterable

import pycatia

from catia_cli.catia import CatiaCliError


_SEGMENT_RE = re.compile(r"^(?P<name>[A-Za-z_]\w*)(?:\[(?P<selector>.+)\])?$")


@dataclass(frozen=True)
class ApiMember:
    class_path: str
    name: str
    kind: str
    signature: str
    summary: str


def iter_api_members(query: str | None = None, *, limit: int | None = None) -> list[ApiMember]:
    query_text = query.casefold() if query else None
    members: list[ApiMember] = []

    for module_name in _iter_pycatia_module_names():
        module = _import_module(module_name)
        if module is None:
            continue

        for class_name, class_obj in inspect.getmembers(module, inspect.isclass):
            if class_obj.__module__ != module.__name__:
                continue

            class_path = f"{class_obj.__module__}.{class_name}"
            for member_name, member_obj in inspect.getmembers(class_obj):
                if member_name.startswith("_"):
                    continue

                member = ApiMember(
                    class_path=class_path,
                    name=member_name,
                    kind=_member_kind(member_obj),
                    signature=_member_signature(member_name, member_obj),
                    summary=_summary(member_obj),
                )
                searchable = " ".join(
                    [member.class_path, member.name, member.kind, member.summary]
                ).casefold()
                if query_text and query_text not in searchable:
                    continue

                members.append(member)
                if limit is not None and len(members) >= limit:
                    return members

    return members


def get_api_class(class_path: str) -> type[Any]:
    try:
        module_name, class_name = class_path.rsplit(".", 1)
    except ValueError as exc:
        raise CatiaCliError("Class path must include a module and class name.") from exc

    module = _import_module(module_name)
    if module is None:
        raise CatiaCliError(f"Could not import pycatia module `{module_name}`.")

    class_obj = getattr(module, class_name, None)
    if class_obj is None or not inspect.isclass(class_obj):
        raise CatiaCliError(f"No pycatia class named `{class_path}`.")
    return class_obj


def class_members(class_path: str) -> list[ApiMember]:
    class_obj = get_api_class(class_path)
    members: list[ApiMember] = []
    for member_name, member_obj in inspect.getmembers(class_obj):
        if member_name.startswith("_"):
            continue
        members.append(
            ApiMember(
                class_path=class_path,
                name=member_name,
                kind=_member_kind(member_obj),
                signature=_member_signature(member_name, member_obj),
                summary=_summary(member_obj),
            )
        )
    return members


def resolve_path(application: Any, path: str) -> Any:
    segments = _split_path(path)
    if not segments:
        raise CatiaCliError("API path is required.")

    first_name, first_selector = _parse_segment(segments[0])
    if first_name.casefold() in {"app", "application", "catia"}:
        value = application
        if first_selector is not None:
            raise CatiaCliError("The application root does not accept a selector.")
        remaining = segments[1:]
    else:
        value = application
        remaining = segments

    for segment in remaining:
        name, selector = _parse_segment(segment)
        value = _get_attr(value, name)
        if selector is not None:
            value = _select_item(value, selector)
    return value


def call_path(application: Any, path: str, args: list[str], kwargs: list[str]) -> Any:
    target = resolve_path(application, path)
    if not callable(target):
        raise CatiaCliError(f"`{path}` is not callable.")

    parsed_kwargs = _parse_kwargs(kwargs)
    return target(*[_parse_value(arg) for arg in args], **parsed_kwargs)


def set_path(application: Any, path: str, value: str) -> Any:
    parent_path, name = _split_parent(path)
    parent = resolve_path(application, parent_path)
    attr_name = _resolve_attr_name(parent, name)
    parsed_value = _parse_value(value)
    setattr(parent, attr_name, parsed_value)
    return parsed_value


def render_value(value: Any) -> str:
    normalized = _normalize_value(value)
    if isinstance(normalized, (dict, list, tuple)):
        return json.dumps(normalized, indent=2, sort_keys=True)
    return str(normalized)


def runtime_members(value: Any) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for name in dir(value):
        if name.startswith("_"):
            continue
        try:
            member = getattr(type(value), name, None)
            attr = getattr(value, name)
        except Exception:
            rows.append((name, "unknown", ""))
            continue
        rows.append((name, _member_kind(member if member is not None else attr), _summary(attr)))
    return rows


def _iter_pycatia_module_names() -> Iterable[str]:
    yield pycatia.__name__
    yield from (
        module_info.name
        for module_info in pkgutil.walk_packages(pycatia.__path__, pycatia.__name__ + ".")
    )


def _import_module(module_name: str) -> Any | None:
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


def _member_kind(member_obj: Any) -> str:
    if isinstance(member_obj, property):
        return "property"
    if callable(member_obj):
        return "method"
    return type(member_obj).__name__


def _member_signature(member_name: str, member_obj: Any) -> str:
    if isinstance(member_obj, property):
        return member_name
    if not callable(member_obj):
        return member_name

    try:
        return f"{member_name}{inspect.signature(member_obj)}"
    except (TypeError, ValueError):
        return f"{member_name}(...)"


def _summary(member_obj: Any) -> str:
    doc = inspect.getdoc(member_obj) or ""
    return " ".join(doc.split())[:160]


def _split_path(path: str) -> list[str]:
    path = path.strip()
    if not path:
        return []

    parts: list[str] = []
    start = 0
    bracket_depth = 0
    for index, char in enumerate(path):
        if char == "[":
            bracket_depth += 1
        elif char == "]":
            bracket_depth -= 1
            if bracket_depth < 0:
                raise CatiaCliError(f"Invalid API path `{path}`.")
        elif char == "." and bracket_depth == 0:
            parts.append(path[start:index])
            start = index + 1

    if bracket_depth != 0:
        raise CatiaCliError(f"Invalid API path `{path}`.")
    parts.append(path[start:])
    return [part for part in parts if part]


def _parse_segment(segment: str) -> tuple[str, str | None]:
    match = _SEGMENT_RE.match(segment)
    if not match:
        raise CatiaCliError(f"Invalid API path segment `{segment}`.")
    return match.group("name"), match.group("selector")


def _split_parent(path: str) -> tuple[str, str]:
    segments = _split_path(path)
    if len(segments) < 2:
        raise CatiaCliError("Set paths must include an object path and property name.")

    name, selector = _parse_segment(segments[-1])
    if selector is not None:
        raise CatiaCliError("Set paths cannot end with a collection selector.")
    return ".".join(segments[:-1]), name


def _get_attr(value: Any, name: str) -> Any:
    attr_name = _resolve_attr_name(value, name)
    return getattr(value, attr_name)


def _resolve_attr_name(value: Any, name: str) -> str:
    if hasattr(value, name):
        return name

    pascal = name[:1].upper() + name[1:]
    if hasattr(value, pascal):
        return pascal

    lower = name[:1].lower() + name[1:]
    if hasattr(value, lower):
        return lower

    raise CatiaCliError(f"`{type(value).__name__}` has no attribute `{name}`.")


def _select_item(collection: Any, selector: str) -> Any:
    parsed_selector = _parse_selector(selector)

    if isinstance(collection, (list, tuple)):
        if not isinstance(parsed_selector, int):
            raise CatiaCliError("List selectors must be integer indexes.")
        return collection[parsed_selector]

    item = getattr(collection, "item", None) or getattr(collection, "Item", None)
    if callable(item):
        return item(parsed_selector)

    try:
        return collection[parsed_selector]
    except Exception as exc:
        raise CatiaCliError(f"`{type(collection).__name__}` does not support selection.") from exc


def _parse_selector(selector: str) -> Any:
    selector = selector.strip()
    if selector.isdecimal():
        return int(selector)
    return selector.strip("\"'")


def _parse_kwargs(items: list[str]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise CatiaCliError(f"Keyword argument `{item}` must use name=value syntax.")
        name, value = item.split("=", 1)
        if not name:
            raise CatiaCliError("Keyword argument names cannot be empty.")
        kwargs[name] = _parse_value(value)
    return kwargs


def _parse_value(value: str) -> Any:
    try:
        return ast.literal_eval(value)
    except (SyntaxError, ValueError):
        lowered = value.casefold()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        if lowered in {"none", "null"}:
            return None
        return value


def _normalize_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, (list, tuple)):
        return [_normalize_value(item) for item in value]

    if isinstance(value, dict):
        return {str(key): _normalize_value(item) for key, item in value.items()}

    if callable(value):
        try:
            signature = str(inspect.signature(value))
        except (TypeError, ValueError):
            signature = "(...)"
        return {
            "callable": getattr(value, "__name__", type(value).__name__),
            "signature": signature,
        }

    result = {
        "type": f"{type(value).__module__}.{type(value).__name__}",
    }
    for attr in ("name", "Name", "full_name", "FullName", "count", "Count"):
        try:
            if hasattr(value, attr):
                attr_value = getattr(value, attr)
                if callable(attr_value):
                    continue
                result[attr] = _normalize_value(attr_value)
        except Exception:
            continue
    return result
