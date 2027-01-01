"""Schematic previews for the Graph Editor template picker."""

from math import cos, exp, pi, sin, tanh

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from materials_data_studio.core.settings import create_settings
from materials_data_studio.tools.graph_templates import TEMPLATE_NAMES
from materials_data_studio.ui.localization import tr

BLUE, RED, INK = "#1669c5", "#d24a35", "#26384a"
GROUPS = {
    "General": "xy lines scatter sticks",
    "XRD": "xrd_stack xrd_parent xrd_map xrd_rietveld",
    "MPMS": "mpms_zfc_fc inverse_chi inverse_chi_raw mh",
    "PPMS / Transport": "ppms_cp rho_t cp_t mr hall arrhenius vrh carrier mobility",
    "Electronic structure": "bands phonon",
    "Spectroscopy": "nyquist raman xps tauc tauc_indirect",
}


def thumbnail(kind: str) -> QIcon:
    image = QPixmap(400, 176)
    image.setDevicePixelRatio(2)
    image.fill(Qt.GlobalColor.white)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(12, 10, 176, 68)

    def pt(x, y):
        return QPointF(12 + 176 * x, 78 - 68 * y)

    def curve(fn, color=BLUE, start: float = 0, end: float = 1):
        p.setPen(QPen(QColor(color), 1.65))
        xs = [start + (end - start) * i / 140 for i in range(141)]
        p.drawPolyline(QPolygonF([pt(x, fn(x)) for x in xs]))

    def peak(x, center, width=22):
        return exp(-(((x - center) * width) ** 2))

    if kind == "xrd_map":
        for r in range(6):
            for c in range(12):
                a = min(1, peak(c / 11, 0.35 + 0.25 * r / 5, 6) + 0.6 * peak(c / 11, 0.72, 8))
                p.fillRect(
                    QRectF(12 + c * 176 / 12, 10 + r * 68 / 6, 15, 12),
                    QColor.fromRgbF(0.1 + 0.85 * a, 0.2 + 0.55 * a, 0.55 - 0.35 * a),
                )
    elif kind == "scatter":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BLUE))
        for i, y in enumerate([0.2, 0.35, 0.44, 0.62, 0.58, 0.78, 0.85]):
            p.drawEllipse(pt(0.1 + 0.13 * i, y), 2.6, 2.6)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "mh":
        curve(lambda x: 0.5 + 0.38 * tanh(6 * x - 3))
    elif kind == "nyquist":
        curve(
            lambda x: 0.1 + 0.68 * max(0, 1 - ((x - 0.5) / 0.35) ** 2) ** 0.5, start=0.15, end=0.85
        )
    elif kind.startswith("xrd") or kind in ("sticks", "raman", "xps"):
        if kind in ("sticks", "xrd_parent"):
            p.setPen(QPen(QColor(BLUE), 1.8))
            for x, h in zip(
                [0.15, 0.28, 0.45, 0.54, 0.76, 0.88], [0.4, 0.85, 0.55, 0.7, 0.35, 0.6], strict=True
            ):
                p.drawLine(pt(x, 0), pt(x, h if kind == "sticks" else h * 0.32))
        if kind != "sticks":

            def peaks(x):
                width = 11 if kind == "xps" else 32
                return (
                    peak(x, 0.28, width) + 0.7 * peak(x, 0.54, width) + 0.45 * peak(x, 0.76, width)
                )

            if kind == "xrd_stack":
                for base, color in zip([0.08, 0.40, 0.68], [INK, BLUE, RED], strict=True):
                    curve(lambda x, b=base: b + 0.26 * peaks(x), color)
            elif kind == "xrd_rietveld":
                curve(lambda x: 0.36 + 0.54 * peaks(x), RED)
                curve(lambda x: 0.13 + 0.04 * sin(80 * x) * peaks(x))
                p.setPen(QPen(QColor(INK), 2))
                for i in range(61):
                    p.drawPoint(pt(i / 60, 0.36 + 0.54 * peaks(i / 60) + 0.02 * sin(i)))
            else:
                curve(
                    lambda x: (
                        0.32 + 0.58 * peaks(x) if kind == "xrd_parent" else 0.1 + 0.76 * peaks(x)
                    ),
                    INK,
                )
    elif kind in ("bands", "phonon"):
        for i in range(4):
            curve(
                lambda x, j=i: 0.2 + j * 0.2 + 0.15 * cos(3 * pi * x + j),
                BLUE if i < 2 else RED,
                end=0.75 if kind == "bands" else 1,
            )
        if kind == "bands":
            p.drawLine(pt(0.75, 0), pt(0.75, 1))
            p.drawPolyline(
                QPolygonF([pt(0.76 + 0.18 * sin(i * 0.14) ** 2, i / 100) for i in range(101)])
            )
    elif kind == "mpms_zfc_fc":
        curve(lambda x: 0.12 + 0.72 / (1 + exp(12 * (x - 0.42))), RED)
        curve(lambda x: 0.12 + 0.72 / (1 + exp(12 * (x - 0.42))) * min(1, 0.2 + 2.4 * x))
    elif kind == "mr":
        curve(lambda x: 0.12 + 3 * (x - 0.5) ** 2)
    elif kind in ("cp_t", "rho_t", "lines", ""):
        curve(lambda x: 0.1 + 0.64 * x**2 if kind == "rho_t" else 0.1 + 0.68 * sin(1.6 * x) ** 2)
        curve(lambda x: 0.2 + 0.66 * x, RED)
    elif kind.startswith("tauc"):
        curve(lambda x: 0.08 + 1.35 * max(0, x - 0.4))
    elif kind == "mobility":
        curve(lambda x: 0.8 / (1 + 5 * x))
    elif kind == "xy":
        curve(lambda x: 0.46 + 0.29 * sin(7 * x) + 0.13 * x)
    else:
        curve(lambda x: 0.12 + 0.76 * x)
    p.setPen(QPen(QColor(INK), 1))
    p.drawRect(box)
    p.end()
    return QIcon(image)


class TemplateGallery(QDialog):
    def __init__(self, parent, saved, current):
        super().__init__(parent)
        self.setWindowTitle(tr("Template gallery"))
        self.resize(790, 580)
        self.settings = create_settings()
        favorites = self.settings.value("gallery/favorites", [], type=list)
        self.favorites = favorites if isinstance(favorites, list) else []
        recent = self.settings.value("gallery/recent", [], type=list)
        self.recent = recent if isinstance(recent, list) else []
        self.choice = current
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search templates…"))
        row.addWidget(self.search, 1)
        self.collection = QComboBox()
        for label in (
            "All",
            "Recently used",
            "Favorites",
            "My figures",
            "Saved inputs",
            "Standard templates",
        ):
            self.collection.addItem(tr(label))
        row.addWidget(self.collection)
        self.category = QComboBox()
        self.category.addItems([tr("All categories"), *map(tr, GROUPS)])
        row.addWidget(self.category)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setIconSize(QSize(200, 88))
        self.grid.setGridSize(QSize(242, 154))
        self.grid.setWordWrap(True)
        self.grid.setSpacing(4)
        self.grid.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        layout.addWidget(self.grid)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.star = QPushButton()
        self.star.setAutoDefault(False)
        footer.addWidget(self.star)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        footer.addWidget(buttons)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setDefault(True)
        self.entries = {k: (tr(title), k, 5) for k, title in TEMPLATE_NAMES.items()}
        for name, recipe in sorted(saved.items()):
            if isinstance(recipe, dict):
                self.entries["saved/" + name] = (
                    name,
                    str(recipe.get("kind", "")),
                    3 if "figure" in recipe else 4,
                )
        self.icons = {}
        self.search.textChanged.connect(self.refresh)
        self.category.currentIndexChanged.connect(self.refresh)
        self.collection.currentIndexChanged.connect(self.refresh)
        self.grid.currentItemChanged.connect(self.highlight)
        self.grid.itemActivated.connect(self.accept)
        self.star.clicked.connect(self.favorite)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.refresh()

    def refresh(self):
        previous = self.choice
        self.grid.clear()
        group = self.category.currentIndex()
        section = self.collection.currentIndex()
        query = self.search.text().casefold().strip()
        selected = None
        for key in self.recent if section == 1 else self.entries:
            if key not in self.entries:
                continue
            name, kind, source = self.entries[key]
            if (section == 2 and key not in self.favorites) or (section >= 3 and section != source):
                continue
            if group and kind not in list(GROUPS.values())[group - 1].split():
                continue
            terms = [name, kind]
            if kind in TEMPLATE_NAMES:
                terms.append(TEMPLATE_NAMES[kind])
            if query not in " ".join(terms).casefold():
                continue
            if kind not in self.icons:
                self.icons[kind] = thumbnail(kind)
            item = QListWidgetItem(self.icons[kind], ("★ " if key in self.favorites else "") + name)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(name)
            self.grid.addItem(item)
            if key == previous:
                selected = item
        self.grid.setCurrentItem(selected or self.grid.item(0))
        self.highlight()

    def highlight(self):
        item = self.grid.currentItem()
        self.ok.setEnabled(item is not None)
        self.star.setEnabled(item is not None)
        if item is None:
            self.caption.setText(tr("No matching templates"))
            return
        self.choice = item.data(Qt.ItemDataRole.UserRole)
        name, kind, source = self.entries[self.choice]
        label = self.collection.itemText(source)
        self.caption.setText(
            f"{label}  ·  {name}"
            + ("  ·  " + tr(TEMPLATE_NAMES[kind]) if source == 4 and kind in TEMPLATE_NAMES else "")
        )
        self.star.setText(
            tr("★ Remove favorite") if self.choice in self.favorites else tr("☆ Add favorite")
        )

    def favorite(self):
        if self.choice in self.favorites:
            self.favorites.remove(self.choice)
        else:
            self.favorites.append(self.choice)
        self.settings.setValue("gallery/favorites", self.favorites)
        self.refresh()

    def accept(self):
        if self.grid.currentItem() is not None:
            self.settings.setValue(
                "gallery/recent", [self.choice, *[k for k in self.recent if k != self.choice][:11]]
            )
            super().accept()
