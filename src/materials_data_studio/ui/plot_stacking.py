"""Display-only stacking controls shared by magnetic and transport plots."""

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.models import StackingMode
from materials_data_studio.plotting.stacking import StackingWorkflow
from materials_data_studio.ui.action_layout import sidebar_disclosure


class PlotStacking(QWidget, StackingWorkflow):
    def __init__(self, datasets, key: str, refresh) -> None:
        super().__init__()
        form = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.setProperty("mdsTranslateItems", True)
        for label, mode in (("None", StackingMode.NONE), ("Constant", StackingMode.CONSTANT),
                            ("Automatic", StackingMode.AUTOMATIC)):
            self.mode.addItem(label, mode.value)
        self.step = QDoubleSpinBox()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setContentsMargins(0, 0, 0, 0)
        self.step.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.step.setMinimumWidth(92)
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
                           sidebar_disclosure("Display and stacking", self, f"{key}-stacking"))
