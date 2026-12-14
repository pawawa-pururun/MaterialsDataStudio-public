"""Display-only transformations for stacked plots."""

from dataclasses import replace
from typing import Any

import numpy as np

from materials_data_studio.core.models import StackingMode
from materials_data_studio.plotting.plot_spec import CurveSpec


class StackingWorkflow:
    def serialize(self: Any) -> dict:
        return {"mode": self.mode.currentData(), "offset": self.step.value()}

    def restore(self: Any, state: dict) -> None:
        self.step.setValue(float(state.get("offset", 1.0)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(state.get("mode"))))

    def apply(self: Any, curves: list[CurveSpec], *, logarithmic: bool = False) -> list[CurveSpec]:
        mode = self.mode.currentData()
        if mode == StackingMode.NONE or len(curves) < 2:
            return curves
        step = self.step.value()
        groups: dict[str | int, list[CurveSpec]] = {}
        for index, curve in enumerate(curves):
            groups.setdefault(curve.stack_group or index, []).append(curve)
        transform: dict[str | int, tuple[float, float]] = {}
        offset, previous_top = 0., None
        for index, (key, group) in enumerate(groups.items()):
            factor = 1.
            if mode == StackingMode.CONSTANT:
                offset = index * step
                if logarithmic:
                    factor, offset = float(10 ** min(offset, 280)), 0.
            else:
                limits = []
                for curve in group:
                    valid = np.isfinite(curve.y)
                    if logarithmic:
                        valid &= curve.y > 0
                    if valid.any():
                        limits.append((float(np.min(curve.y[valid])), float(np.max(curve.y[valid]))))
                if limits:
                    low = min(pair[0] for pair in limits)
                    high = max(pair[1] for pair in limits)
                    if logarithmic:
                        if previous_top is not None:
                            factor = float(10 ** np.clip(np.log10(previous_top) + step - np.log10(low), -280, 280))
                        previous_top = high * factor
                    else:
                        offset = 0. if previous_top is None else previous_top + step - low
                        previous_top = high + offset
            transform[key] = factor, offset
        result = []
        for index, curve in enumerate(curves):
            factor, offset = transform[curve.stack_group or index]
            if factor == 1. and offset == 0.:
                result.append(curve)
                continue
            errors = curve.error_y
            result.append(replace(curve, y=curve.y * factor + offset,
                                  error_y=errors * factor if errors is not None and factor != 1. else errors))
        return result
