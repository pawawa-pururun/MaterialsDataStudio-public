"""Run with uv run python -m scripts.component_gallery (isolated settings)."""
import argparse
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.ui.action_layout import button_role, set_feedback, sidebar_disclosure
from materials_data_studio.ui.controls import input_error, range_chip, segments, split_action
from materials_data_studio.ui.icons import interface_icon
from materials_data_studio.ui.localization import set_language, tr
from materials_data_studio.ui.theme import apply_application_theme


def combo(*values):
    box = QComboBox()
    box.addItems(values)
    return box


class Gallery(QWidget):
    def __init__(self, app, theme="light", density="standard", language="en"):
        super().__init__()
        self.setWindowTitle("MDS · Component Gallery")
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        layout.addLayout(header)
        header.addWidget(QLabel("<b>MDS</b>　/　Component Gallery"))
        header.addStretch()
        self.theme = combo("light", "dark")
        self.density = combo("standard", "compact", "comfortable")
        self.language = combo("en", "ja")

        def refresh():
            app.setProperty("materialsDensity", self.density.currentText())
            apply_application_theme(app, self.theme.currentText())
            set_language(self.language.currentText())
            self.populate()

        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QScrollArea.Shape.NoFrame)
        layout.addWidget(self.scroller)
        for picker, value, label in ((self.theme, theme, "Theme"), (self.density, density, "Density"),
                                     (self.language, language, "Language")):
            picker.setCurrentText(value)
            picker.setAccessibleName(label)
            header.addWidget(picker)
            picker.currentIndexChanged.connect(refresh)
        refresh()
        self.resize(1120, 820)

    def populate(self):
        ja = self.language.currentText() == "ja"
        def t(en, jp):
            return jp if ja else en

        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(1, 1, 1, 1)
        grid.setSpacing(1)
        grid.setRowStretch(9, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        def section(number, name, *widgets):
            box = QWidget()
            box.setProperty("sidebarPanel" if number == 18 else "panelSurface", True)
            box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            col = QVBoxLayout(box)
            col.setContentsMargins(16, 10, 16, 12)
            col.addWidget(QLabel(f"<b>{number:02}　{name}</b>"))
            row = QHBoxLayout()
            col.addLayout(row)
            for w in widgets:
                row.addWidget(w)
            grid.addWidget(box, (number - 1) // 2, (number - 1) % 2)

        checks = [QCheckBox(title) for title in (tr("Lattice"), tr("Background"), t("Select all", "全選択"), t("Disabled", "無効"))]
        checks[0].setChecked(True)
        checks[2].setCheckState(Qt.CheckState.PartiallyChecked)
        checks[3].setEnabled(False)
        def update_parent():
            count = sum(child.isChecked() for child in checks[:2])
            checks[2].setCheckState([Qt.CheckState.Unchecked, Qt.CheckState.PartiallyChecked, Qt.CheckState.Checked][count])
        def set_children():
            checked = checks[2].checkState() != Qt.CheckState.Unchecked
            for child in checks[:2]:
                child.setChecked(checked)
            update_parent()
        for child in checks[:2]:
            child.toggled.connect(update_parent)
        checks[2].clicked.connect(set_children)
        section(1, t("Check boxes", "チェックボックス"), *checks)
        radios = [QRadioButton(title) for title in ("MDS", "GSAS-II", "FullProf")]
        radios[0].setChecked(True)
        section(2, t("Radio buttons", "ラジオボタン"), *radios)
        progress = QProgressBar()
        progress.setValue(40)
        status = QLabel()
        set_feedback(status, tr("Ready"), "success")
        timer = QTimer(page)
        def stop():
            timer.stop()
            set_feedback(status, tr("Stopped"), "warning")

        def start():
            progress.setValue(0)
            set_feedback(status, tr("Running"), "information")
            timer.start(55)

        def step():
            progress.setValue(progress.value() + 1)
            if progress.value() == 100:
                timer.stop()
                set_feedback(status, tr("Completed"), "success")
        timer.timeout.connect(step)
        def action(text, role, callback, kind=""):
            btn = QPushButton(t("Reset", "リセット") if text == "Reset" else tr(text))
            button_role(btn, role, action=kind)
            btn.clicked.connect(callback)
            return btn

        chip = range_chip("23.5 – 24.1°")
        chip.clicked.connect(chip.hide)
        def confirm():
            if QMessageBox.question(self, tr("Delete"), t("Remove this sample range?", "例の範囲を削除しますか？"),
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                chip.hide()
        section(3, t("Actions", "ボタン"), action("Reset", "secondary", chip.show),
                action("Apply", "primary", chip.show, "apply"), action("Run Fit", "primary", start, "run"),
                action("Stop", "stop", stop), action("Delete", "delete", confirm))
        disabled = combo("Custom")
        disabled.setEnabled(False)
        section(4, t("Choices", "選択肢"), combo("Cu Kα1/2", "Cu Kα1", "Mo Kα1"), disabled)
        menu = QPushButton(tr("Export"))
        choices = QMenu(menu)
        for fmt in ("CSV", "ITX"):
            choices.addAction(fmt, lambda checked=False, fmt=fmt: set_feedback(status, fmt))
        menu.setMenu(choices)
        section(5, t("Menu", "メニュー"), menu)
        section(6, t("Split action", "分割ボタン"), split_action(tr("Run selected"), start, [(tr("Stop"), stop)], icon="run"))
        tabs = QTabWidget()
        tabs.setMaximumHeight(70)
        for label in ("Data", "Style", "Analysis"):
            tabs.addTab(QLabel(tr(label)), tr(label))
        section(7, t("Tabs", "タブ"), tabs)
        group, buttons = segments(("Pattern", "Trends", "Results"), tabs.setCurrentIndex)
        buttons[0].setChecked(True)
        tabs.currentChanged.connect(lambda i: buttons[i].setChecked(True))
        section(8, t("Mode", "モード"), group)
        stepper = QDoubleSpinBox()
        stepper.setDecimals(6)
        stepper.setValue(1.540598)
        stepper.setSuffix(" Å")
        stepper.setSingleStep(.001)
        section(9, t("Wavelength", "波長"), stepper)
        search = QLineEdit()
        from materials_data_studio.ui.controls import search_field
        search_field(search)
        search.setPlaceholderText(t("Search", "検索"))
        search.textChanged.connect(lambda text: set_feedback(status, text or tr("Ready")))
        section(10, t("Search", "検索"), search)
        tools = QToolBar()
        for name in ("add", "save", "undo", "search"):
            item = tools.addAction(interface_icon(name), name)
            item.setCheckable(True)
        section(11, t("Toolbar", "ツールバー"), tools)
        section(12, t("Disclosure", "開閉"), sidebar_disclosure(t("Advanced", "詳細設定"), QCheckBox(tr("Show legend")), "gallery"))
        section(13, t("Progress", "進捗"), progress, status)
        field = QLineEdit("-1")
        warning = QLabel()
        def validate(value):
            message = "" if value.isdecimal() and int(value[:9]) > 0 else t("Positive integer required (e.g. 3)", "正の整数を入力（例 3）")
            input_error(field, message)
            set_feedback(warning, message or "OK", "error" if message else "success")
        field.textChanged.connect(validate)
        validate(field.text())
        validation = QWidget()
        stack = QVBoxLayout(validation)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(1)
        stack.addWidget(field)
        stack.addWidget(warning)
        section(14, t("Validation", "入力チェック"), validation)
        section(15, t("Excluded ranges", "除外範囲"), chip, action("Delete", "delete", confirm))
        note = QLabel()
        set_feedback(note, t("Tab · Space · Enter · Esc   /   Preview only", "Tab · Space · Enter · Esc   /   プレビュー専用"), "warning")
        section(16, t("Keyboard and hover states", "キー操作とホバー"), note)
        for number, label in ((17, t("Surface", "通常面")), (18, t("Sidebar", "サイドカラム"))):
            section(number, label, combo("Cu Kα1", "Cu Kα2"), QDoubleSpinBox(),
                    action("Reset", "secondary", chip.show), action("Run Fit", "primary", start, "run"),
                    action("Stop", "stop", stop))
        self.scroller.setWidget(page)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--theme", choices=["light", "dark"], default="light")
    parser.add_argument("--density", choices=["standard", "compact"], default="standard")
    parser.add_argument("--language", choices=["en", "ja"], default="en")
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        os.environ["MDS_SETTINGS_DIRECTORY"] = folder
        app = QApplication([])
        if args.capture:
            from scripts.manual_fonts import configure_capture_fonts
            configure_capture_fonts(app)
        gallery = Gallery(app, args.theme, args.density, args.language)
        if args.capture:
            gallery.resize(1160, 880)
        gallery.show()
        if args.capture:
            app.processEvents()
            if not gallery.grab().save(str(args.capture)):
                raise OSError("Could not save gallery")
        else:
            app.exec()


if __name__ == "__main__":
    main()
