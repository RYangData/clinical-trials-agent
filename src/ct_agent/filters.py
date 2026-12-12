"""Dot-path + operator filter DSL for CT.gov study JSON.

Path grammar:
    dotted.keys.to.field
    parent.listField[*].child   # iterate all elements of a list
    parent.listField[0].child   # specific index

Examples:
    protocolSection.identificationModule.nctId
    protocolSection.armsInterventionsModule.armGroups[*].type
    protocolSection.designModule.phases[*]

Operators available on filter():
    equals, not_equals, contains, starts_with, ends_with,
    in (value ∈ list-arg), has (list-field contains arg),
    gt, lt, between (arg = [lo, hi]), exists
"""

from __future__ import annotations

import re
from typing import Any, Iterable

_Op = str

_PATH_SEGMENT = re.compile(r"([^.\[\]]+)|\[(\*|\d+)\]")


def _parse_path(path: str) -> list[tuple[str, str | int | None]]:
    """Parse 'a.b[*].c' -> [('key','a'),('key','b'),('idx','*'),('key','c')]."""
    tokens: list[tuple[str, str | int | None]] = []
    for m in _PATH_SEGMENT.finditer(path):
        key, idx = m.group(1), m.group(2)
        if key is not None:
            tokens.append(("key", key))
        elif idx is not None:
            tokens.append(("idx", "*" if idx == "*" else int(idx)))
    return tokens


def resolve(doc: Any, path: str) -> list[Any]:
    """Return a flat list of all values at `path`. Empty list if missing."""
    tokens = _parse_path(path)
    current: list[Any] = [doc]
    for kind, val in tokens:
        nxt: list[Any] = []
        for node in current:
            if kind == "key":
                if isinstance(node, dict) and val in node:
                    nxt.append(node[val])
            elif kind == "idx":
                if isinstance(node, list):
                    if val == "*":
                        nxt.extend(node)
                    elif isinstance(val, int) and -len(node) <= val < len(node):
                        nxt.append(node[val])
        current = nxt
    return current


def _cmp_str(a: Any, b: Any, ci: bool) -> tuple[str, str]:
    sa = "" if a is None else str(a)
    sb = "" if b is None else str(b)
    if ci:
        sa, sb = sa.lower(), sb.lower()
    return sa, sb


def _eval_op(value: Any, op: _Op, arg: Any, ci: bool) -> bool:
    if op == "exists":
        return value is not None
    if value is None:
        return False
    if op == "equals":
        a, b = _cmp_str(value, arg, ci)
        return a == b if isinstance(value, str) or isinstance(arg, str) else value == arg
    if op == "not_equals":
        a, b = _cmp_str(value, arg, ci)
        return a != b if isinstance(value, str) or isinstance(arg, str) else value != arg
    if op == "contains":
        a, b = _cmp_str(value, arg, ci)
        return b in a
    if op == "starts_with":
        a, b = _cmp_str(value, arg, ci)
        return a.startswith(b)
    if op == "ends_with":
        a, b = _cmp_str(value, arg, ci)
        return a.endswith(b)
    if op == "in":
        if not isinstance(arg, (list, tuple)):
            return False
        if ci and isinstance(value, str):
            return value.lower() in {str(x).lower() for x in arg}
        return value in arg
    if op == "has":
        if not isinstance(value, (list, tuple)):
            return False
        if ci:
            return str(arg).lower() in {str(x).lower() for x in value}
        return arg in value
    if op == "gt":
        try:
            return value > arg
        except TypeError:
            return False
    if op == "lt":
        try:
            return value < arg
        except TypeError:
            return False
    if op == "between":
        if not (isinstance(arg, (list, tuple)) and len(arg) == 2):
            return False
        lo, hi = arg
        try:
            return lo <= value <= hi
        except TypeError:
            return False
    raise ValueError(f"unknown op: {op}")


def match_doc(
    doc: dict,
    path: str,
    op: _Op,
    arg: Any = None,
    match: str = "any",
    ci: bool = False,
) -> bool:
    """True iff `doc` satisfies the predicate along `path`.

    match='any' (default): at least one resolved value passes.
    match='all': every resolved value passes (and at least one exists).
    For op='exists', we treat 'match' as semantic: any=at least one non-null value.
    """
    values = resolve(doc, path)
    if op == "exists":
        hit = any(v is not None for v in values)
        return hit if arg in (True, None) else not hit
    if not values:
        return False
    results = [_eval_op(v, op, arg, ci) for v in values]
    if match == "all":
        return all(results)
    return any(results)


def filter_studies(
    studies: Iterable[dict],
    path: str,
    op: _Op,
    value: Any = None,
    match: str = "any",
    case_insensitive: bool = False,
) -> list[str]:
    """Return NCT IDs of studies whose `path` satisfies (op, value)."""
    matched: list[str] = []
    for s in studies:
        try:
            nct = s["protocolSection"]["identificationModule"]["nctId"]
        except (KeyError, TypeError):
            continue
        if match_doc(s, path, op, value, match=match, ci=case_insensitive):
            matched.append(nct)
    return matched
