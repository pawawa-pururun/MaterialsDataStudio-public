"""Display-only stacking controls shared by magnetic and transport plots."""

from dataclasses import replace

import numpy as np
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QVBoxLayout, QWidget

from materials_data_studio.core.models import StackingMode
from materials_data_studio.plotting.plot_spec import CurveSpec
from materials_data_studio.ui.action_layout import sidebar_disclosure


class PlotStacking(QWidget):
    def __init__(self, datasets, key: str, refresh) -> None:
        super().__init__()
        form = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.setProperty("mdsTranslateItems", True)
        for label, mode in (("None", StackingMode.NONE), ("Constant", StackingMode.CONSTANT),
                            ("Automatic", StackingMode.AUTOMATIC)):
            self.mode.addItem(label, mode.value)
        self.step = QDoubleSpinBox()
        self.step.setDecimals(6)
        self.step.setRange(0, 1.0e12)
        self.step.setValue(1.0)
        self.step.setEnabled(False)
        form.addRow("Stacking", self.mode)
        form.addRow("Stack offset", self.step)
        self.mode.currentIndexChanged.connect(lambda: self.step.setEnabled(self.mode.currentIndex() != 0))
        self.mode.currentIndexChanged.connect(refresh)
        self.step.valueChanged.connect(refresh)
        panel = datasets.layout()
        assert isinstance(panel, QVBoxLayout)
        panel.insertWidget(panel.indexOf(datasets.palette_panel),
                           sidebar_disclosure("Display and stacking", self, f"{key}-stacking", "stacking"))

    def serialize(self) -> dict:
        return {"mode": self.mode.currentData(), "offset": self.step.value()}

    def restore(self, state: dict) -> None:
        self.step.setValue(float(state.get("offset", 1.0)))
        self.mode.setCurrentIndex(max(0, self.mode.findData(state.get("mode"))))

    def apply(self, curves: list[CurveSpec], *, logarithmic: bool = False) -> list[CurveSpec]:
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
