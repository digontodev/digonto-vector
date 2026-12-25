"""New → Logo from ideas: type a name, get many logo ideas, open the one you like as a normal Vector drawing.
Uses the idea maker of the former Digonto Logo program (package logokit, bundled with Vector)."""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import os
import re
import tempfile

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget, QApplication)

THUMB = QSize(232, 168)
try:
    from digonto_frame import AMBER as ACC
except Exception:
    ACC = "#D8456A"


def _bg(spec):
    """the background the idea was made for (white for most, dark for the night versions)"""
    try:
        return (spec.get("colors") or {}).get("bg") or "#FFFFFF"
    except Exception:
        return "#FFFFFF"


def _dark(c):
    q = QColor(c)
    return (0.299 * q.red() + 0.587 * q.green() + 0.114 * q.blue()) < 128


def _card(img, bg="#FFFFFF"):
    """the idea on its own background card"""
    pm = QPixmap(THUMB * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(1, 1, THUMB.width() - 2, THUMB.height() - 2), 12, 12)
    p.fillPath(path, QColor(bg))
    iw, ih = img.width() / 2, img.height() / 2
    box = QRectF(18, 18, THUMB.width() - 36, THUMB.height() - 36)
    s = min(box.width() / iw, box.height() / ih)
    w, h = iw * s, ih * s
    p.drawImage(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), img)
    p.end()
    return QIcon(pm)


def _alpha_count(path, rule, r, n=160):
    from PySide6.QtGui import QImage, QTransform
    img = QImage(n, n, QImage.Format_Alpha8)
    img.fill(0)
    q = QPainterPath(path)
    q.setFillRule(rule)
    p = QPainter(img)
    s = n / max(r.width(), r.height(), 1e-6)
    p.setTransform(QTransform().scale(s, s).translate(-r.x(), -r.y()))
    p.fillPath(q, QColor(0, 0, 0, 255))
    p.end()
    bits = img.constBits()
    return img, sum(1 for b in bytes(bits) if b > 127)


def close_gaps(scene):
    """script letters overlap; with the even-odd rule every overlap shows as a tiny white gap.
    Fill those gaps, but keep real cut-outs (big holes) exactly as they are."""
    for it in scene.items:
        if it.rule != Qt.OddEvenFill or it.path.isEmpty():
            continue
        r = it.path.boundingRect()
        _a, odd = _alpha_count(it.path, Qt.OddEvenFill, r)
        _b, wind = _alpha_count(it.path, Qt.WindingFill, r)
        if wind and (wind - odd) / wind < 0.03:          # only small slivers differ: they are overlap gaps
            q = QPainterPath(it.path)
            q.setFillRule(Qt.WindingFill)
            it.path = q.simplified()
            it.rule = Qt.WindingFill
    return scene


class LogoIdeasDialog(QDialog):
    def __init__(self, parent=None, name=""):
        super().__init__(parent)
        from logokit import ideas
        self.ideas = ideas
        self.setWindowTitle(_t("New logo from ideas"))
        self.resize(1080, 720)
        self.seed = 0
        self.specs = []
        self.result_svg = None
        self.result_name = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(18)

        # ---- left: the brief
        left = QWidget()
        left.setFixedWidth(270)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(8)
        t = QLabel(_t("YOUR BRAND"))
        t.setStyleSheet("font-size:11px; font-weight:700; letter-spacing:1.2px; color:#BBA6CF;")
        lv.addWidget(t)
        self.name = QLineEdit(name)
        self.name.setPlaceholderText(_t("Name, e.g. Nuvola Pizza"))
        self.tag = QLineEdit()
        self.tag.setPlaceholderText(_t("Tagline (optional)"))
        self.desc = QLineEdit()
        self.desc.setPlaceholderText(_t("What do you do? e.g. pizza restaurant"))
        for w, lab in ((self.name, "Name"), (self.tag, "Tagline"), (self.desc, "What you do")):
            l = QLabel(lab)
            l.setStyleSheet("color:#C9B6DA; font-size:12px;")
            lv.addWidget(l)
            w.setMinimumHeight(32)
            w.returnPressed.connect(self.fresh)
            lv.addWidget(w)
        lv.addSpacing(6)
        s = QLabel(_t("STYLE (optional, pick any)"))
        s.setStyleSheet("font-size:11px; font-weight:700; letter-spacing:1.2px; color:#BBA6CF;")
        lv.addWidget(s)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.style_btns = {}
        for i, (k, st) in enumerate(ideas.STYLES.items()):
            b = QPushButton(st["label"])
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(30)
            b.toggled.connect(lambda _on: self.fresh())
            self.style_btns[k] = b
            grid.addWidget(b, i // 2, i % 2)
        lv.addLayout(grid)
        lv.addSpacing(8)
        self.b_show = QPushButton(_t("Show ideas"))
        self.b_show.setObjectName("primary")
        self.b_show.setProperty("primary", True)
        self.b_show.setMinimumHeight(36)
        self.b_show.clicked.connect(self.fresh)
        self.b_more = QPushButton(_t("More ideas"))
        self.b_more.setMinimumHeight(32)
        self.b_more.clicked.connect(self.more)
        lv.addWidget(self.b_show)
        lv.addWidget(self.b_more)
        lv.addStretch(1)
        hint = QLabel("Double-click an idea to open it as a drawing. Everything stays editable: "
                      "colours, text, shapes and layers.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#9F8BB5; font-size:12px;")
        lv.addWidget(hint)
        root.addWidget(left)

        # ---- right: the ideas
        right = QVBoxLayout()
        right.setSpacing(10)
        self.head = QLabel(_t("Ideas"))
        self.head.setStyleSheet("font-size:15px; font-weight:600;")
        right.addWidget(self.head)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(THUMB)
        self.list.setGridSize(QSize(THUMB.width() + 14, THUMB.height() + 14))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSpacing(0)
        self.list.setUniformItemSizes(True)
        self.list.setStyleSheet("QListWidget{background:transparent; border:none;}"
                                "QListWidget::item{border:2px solid transparent; border-radius:14px; padding:0;}"
                                f"QListWidget::item:selected{{border:2px solid {ACC}; background:transparent;}}"
                                "QListWidget::item:hover{background:rgba(255,255,255,0.05);}")
        self.list.itemDoubleClicked.connect(lambda _it: self.use())
        self.list.currentRowChanged.connect(lambda r: (self.b_use.setEnabled(r >= 0), self.b_var.setEnabled(r >= 0)))
        right.addWidget(self.list, 1)
        bar = QHBoxLayout()
        self.b_var = QPushButton(_t("Variations of this idea"))
        self.b_var.setToolTip(_t("Same symbol, other layouts, colours and fonts"))
        self.b_var.clicked.connect(self.variations)
        bar.addWidget(self.b_var)
        bar.addStretch(1)
        cancel = QPushButton(_t("Cancel"))
        cancel.clicked.connect(self.reject)
        self.b_use = QPushButton(_t("Open as drawing"))
        self.b_use.setObjectName("primary")
        self.b_use.setProperty("primary", True)
        self.b_use.clicked.connect(self.use)
        for b in (cancel, self.b_use, self.b_var):
            b.setMinimumHeight(34)
        bar.addWidget(cancel)
        bar.addWidget(self.b_use)
        right.addLayout(bar)
        root.addLayout(right, 1)
        self.b_use.setEnabled(False)
        self.b_var.setEnabled(False)
        self.fresh()

    def brief(self):
        return {"name": self.name.text().strip() or "Your Brand", "tagline": self.tag.text().strip(),
                "desc": self.desc.text().strip(), "styles": [k for k, b in self.style_btns.items() if b.isChecked()]}

    def fresh(self):
        self.seed = 0
        self.show_specs(self.ideas.generate(self.brief(), 24, 0), "Ideas for " + self.brief()["name"])

    def more(self):
        self.seed += 1
        self.show_specs(self.ideas.generate(self.brief(), 24, self.seed), "More ideas for " + self.brief()["name"])

    def variations(self):
        r = self.list.currentRow()
        if r < 0:
            return
        base = self.specs[r]
        self.seed += 1
        self.show_specs([base] + self.ideas.variations(base, 15, self.seed), "Variations of the chosen idea")

    def show_specs(self, specs, title):
        from logokit import compose, export
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.list.clear()
            self.specs = []
            for sp in specs:
                try:
                    sc = compose.build(sp)
                    img = export.to_image(sc, 440)
                except Exception:                 # one broken idea must not stop the others
                    continue
                self.specs.append(sp)
                it = QListWidgetItem(_card(img, _bg(sp)), "")
                it.setSizeHint(QSize(THUMB.width() + 10, THUMB.height() + 10))
                self.list.addItem(it)
            self.head.setText(f"{title} · {len(self.specs)}")
        finally:
            QApplication.restoreOverrideCursor()

    def use(self):
        r = self.list.currentRow()
        if r < 0:
            return
        from logokit import compose, export
        name = self.brief()["name"]
        sp = self.specs[r]
        bg = _bg(sp)                                  # a night version keeps its dark background (one rectangle, removable)
        self.result_svg = export.to_svg(close_gaps(compose.build(sp)), bg=bg if _dark(bg) else None, title=f"{name} logo")
        self.result_name = name
        self.accept()


def ask_logo(parent, name=""):
    """show the window; returns the path of a temporary SVG to open, or None"""
    d = LogoIdeasDialog(parent, name)
    if d.exec() != QDialog.Accepted or not d.result_svg:
        return None
    safe = re.sub(r"[^\w\- ]+", "", d.result_name).strip() or "Logo"
    folder = tempfile.mkdtemp(prefix="digonto-vector-logo-")
    path = os.path.join(folder, f"{safe} logo.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write(d.result_svg)
    return path
