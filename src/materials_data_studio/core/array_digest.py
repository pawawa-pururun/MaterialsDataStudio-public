"""Hash array contents in logical C order without copying contiguous buffers."""
import hashlib
from typing import Any

import numpy as np


def array_digest(values: np.ndarray[Any, Any]) -> bytes:
    contiguous = np.ascontiguousarray(values)
    if contiguous.dtype.hasobject:
        return hashlib.sha256(values.tobytes()).digest()
    return hashlib.sha256(contiguous.view(np.uint8)).digest()
