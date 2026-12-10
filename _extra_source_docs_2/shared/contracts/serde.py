"""Minimal stdlib-only (de)serialization for contract dataclasses.

Handles nested dataclasses, Enum, Optional[...], List[...], Dict[...] and
primitives. No third-party deps so each service can vendor `shared/contracts`
verbatim. Targets Python 3.9+.

`None`-valued fields are omitted on encode to keep 1-Hz heartbeats compact; the
corresponding dataclass fields therefore must default to None.
"""
import dataclasses
import types as _types
import typing
from enum import Enum


def to_jsonable(obj):
    """Recursively convert a dataclass / enum / container tree to JSON types."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        out = {}
        for f in dataclasses.fields(obj):
            val = getattr(obj, f.name)
            if val is None:
                continue  # omit optionals to keep payloads small
            out[f.name] = to_jsonable(val)
        return out
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    return obj


def _is_union(origin):
    if origin is typing.Union:
        return True
    union_type = getattr(_types, "UnionType", None)  # PEP 604 `X | Y`, 3.10+
    return union_type is not None and origin is union_type


def from_jsonable(tp, data):
    """Reconstruct an instance of type `tp` from JSON-decoded `data`."""
    origin = typing.get_origin(tp)

    if _is_union(origin):  # Optional[X] / X | None
        if data is None:
            return None
        non_none = [a for a in typing.get_args(tp) if a is not type(None)]
        return from_jsonable(non_none[0], data)

    if origin is list:
        args = typing.get_args(tp)
        elem_tp = args[0] if args else typing.Any
        return [from_jsonable(elem_tp, x) for x in data]

    if origin is dict:
        return dict(data)

    if isinstance(tp, type) and issubclass(tp, Enum):
        return tp(data)

    if dataclasses.is_dataclass(tp):
        hints = typing.get_type_hints(tp)
        kwargs = {f.name: from_jsonable(hints[f.name], data[f.name])
                  for f in dataclasses.fields(tp) if f.name in data}
        return tp(**kwargs)

    return data  # primitive / Any
