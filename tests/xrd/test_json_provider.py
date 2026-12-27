"""The locked desktop runtime must not ship the native JSON extension."""
import json
import tomllib
from pathlib import Path

import numpy as np
import pytest

import orjson


def test_locked_json_provider():
    root = Path(__file__).resolve().parents[2]
    packages = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))["package"]
    assert not any(pkg["name"] == "orjson" for pkg in packages)
    assert Path(orjson.__file__).resolve() == root / "src/orjson.py"


def test_crystallography_json():
    data = {"α": [0.125, 3.141592653589793], "b": {"label": "Å"}}
    encoded = orjson.dumps(data)
    assert isinstance(encoded, bytes) and json.loads(encoded) == data
    assert orjson.loads(memoryview(encoded)) == data
    released = memoryview(encoded)
    released.release()
    with pytest.raises(ValueError):
        orjson.loads(released)
    with pytest.raises(json.JSONDecodeError):
        orjson.loads(b'{"a": NaN}')
    arrays = {"a": np.array([1.5, 2.0])}
    assert orjson.loads(orjson.dumps(arrays, option=orjson.OPT_SERIALIZE_NUMPY)) == {"a": [1.5, 2.0]}
