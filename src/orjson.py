"""Standard-library JSON bridge for pymatgen in MDS's isolated uv environment.

This is not the third-party distribution. Only implement the subset used by
the locked pymatgen modules. Do not install into a shared site-packages.
"""
import json

JSONDecodeError = json.JSONDecodeError
OPT_INDENT_2 = 1
OPT_NON_STR_KEYS = 4
OPT_SERIALIZE_NUMPY = 16


def _reject_constant(value):
    raise JSONDecodeError("Invalid JSON constant", value, 0)


def loads(data):
    if isinstance(data, memoryview):
        data = data.tobytes()
    if isinstance(data, bytes | bytearray):
        data = data.decode("utf-8")
    return json.loads(data, parse_constant=_reject_constant)


def _numpy(value):
    import numpy as np

    if isinstance(value, np.ndarray | np.generic):
        return value.tolist()
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def dumps(value, default=None, option=None):
    flags = 0 if option is None else option
    if flags & ~(OPT_INDENT_2 | OPT_NON_STR_KEYS | OPT_SERIALIZE_NUMPY):
        raise ValueError("Unsupported JSON option")
    if flags & OPT_SERIALIZE_NUMPY and default is None:
        default = _numpy
    pretty = bool(flags & OPT_INDENT_2)
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, default=default,
        separators=None if pretty else (",", ":"), indent=2 if pretty else None,
    ).encode("utf-8")
