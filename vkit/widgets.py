"""Rulers, colour palette and tool icons."""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import colorsys
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

from .model import PX_PER_MM


# ------------------------------------------------------------------ rulers
class Ruler(QWidget):
    def __init__(self, view, horizontal):
        super().__init__()
        self.v = view
        self.h = horizontal
        self.pos_px = None
        self.drag_idx = None
        if horizontal:
            self.setFixedHeight(20)
        else:
            self.setFixedWidth(20)
        self.setCursor(Qt.SplitVCursor if horizontal else Qt.SplitHCursor)
        view.horizontalScrollBar().valueChanged.connect(self.update)
        view.verticalScrollBar().valueChanged.connect(self.update)
        view.zoomChanged.connect(self.update)
        view.cursorMoved.connect(self.on_cursor)

    def on_cursor(self, p):
        self.pos_px = p.x() if self.h else p.y()
        self.update()

    def _step(self, z):
        mm_px = PX_PER_MM * z
        for st in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000):
            if st * mm_px >= 48:
                return st
        return 1000

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#ECEFEE"))
        p.setPen(QColor("#A099A5"))
        z = self.v.zoom_factor()
        step = self._step(z)
        sub = 10 if step in (1, 10, 100, 1000) else 5
        f = QFont(); f.setPixelSize(9); p.setFont(f)
        if self.h:
            a, b = self.v.mapToScene(0, 0).x(), self.v.mapToScene(self.v.viewport().width(), 0).x()
        else:
            a, b = self.v.mapToScene(0, 0).y(), self.v.mapToScene(0, self.v.viewport().height()).y()
        a_mm, b_mm = a / PX_PER_MM, b / PX_PER_MM
        k = math.floor(a_mm / step) * step
        minor = step / sub
        n = 0
        while k <= b_mm + step and n < 4000:
            for j in range(sub):
                mm = k + j * minor
                sp = mm * PX_PER_MM
                if self.h:
                    x = self.v.mapFromScene(QPointF(sp, 0)).x()
                    ln = 20 if j == 0 else (11 if j * 2 == sub else 6)
                    p.drawLine(x, 20 - ln, x, 20)
                    if j == 0:
                        p.setPen(QColor("#3A3240")); p.drawText(x + 2, 9, f"{mm:g}"); p.setPen(QColor("#A099A5"))
                else:
                    y = self.v.mapFromScene(QPointF(0, sp)).y()
                    ln = 20 if j == 0 else (11 if j * 2 == sub else 6)
                    p.drawLine(20 - ln, y, 20, y)
                    if j == 0:
                        p.save(); p.translate(9, y - 2); p.rotate(-90); p.setPen(QColor("#3A3240")); p.drawText(0, 0, f"{mm:g}"); p.restore()
            k += step
            n += 1
        if self.pos_px is not None:
            p.setPen(QPen(QColor(255, 0, 140), 1))
            if self.h:
                x = self.v.mapFromScene(QPointF(self.pos_px, 0)).x(); p.drawLine(x, 0, x, 20)
            else:
                y = self.v.mapFromScene(QPointF(0, self.pos_px)).y(); p.drawLine(0, y, 20, y)
        p.setPen(QColor("#BDB7C2"))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1) if self.h else p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

    # drag from a ruler to make a guide: top ruler -> horizontal guide, left ruler -> vertical guide
    def _scene_pt(self, ev):
        g = ev.globalPosition().toPoint()
        return self.v.mapToScene(self.v.viewport().mapFromGlobal(g)), self.v.viewport().rect().contains(self.v.viewport().mapFromGlobal(g))

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        key = "h" if self.h else "v"
        pt, _ = self._scene_pt(ev)
        self.v.guides[key].append(pt.y() if self.h else pt.x())
        self.drag_idx = len(self.v.guides[key]) - 1
        self.v.viewport().update()

    def mouseMoveEvent(self, ev):
        if self.drag_idx is None:
            return
        key = "h" if self.h else "v"
        pt, _ = self._scene_pt(ev)
        self.v.guides[key][self.drag_idx] = pt.y() if self.h else pt.x()
        self.v.viewport().update()

    def mouseReleaseEvent(self, ev):
        if self.drag_idx is None:
            return
        key = "h" if self.h else "v"
        _, inside = self._scene_pt(ev)
        if not inside:
            self.v.guides[key].pop(self.drag_idx)
        else:
            self.v.commit("Add guide")
        self.drag_idx = None
        self.v.viewport().update()


# ------------------------------------------------------------------ colour palette
def build_palette():
    cols = ["#000000", "#222222", "#444444", "#666666", "#888888", "#AAAAAA", "#CCCCCC", "#E6E6E6", "#FFFFFF"]
    light = [(1.0, 0.45), (0.95, 0.75), (0.85, 0.95), (0.6, 1.0), (0.35, 1.0)]    # (saturation, value) variants dark -> light
    for h in range(0, 360, 20):
        for s, vv in ((1.0, 0.55), (1.0, 0.85), (1.0, 1.0), (0.6, 1.0), (0.3, 1.0)):
            r, g, b = colorsys.hsv_to_rgb(h / 360.0, s, vv)
            cols.append("#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255)))
    cols[9:9] = ["#C2395C", "#FF6F8E", "#4A1F6E"]
    return cols


class Palette(QWidget):
    pickFill = Signal(object)         # color string or None for "no colour"
    pickStroke = Signal(object)
    ROWS = 5
    SZ = 16

    def __init__(self):
        super().__init__()
        self.colors = build_palette()
        self.fillc = "#C2395C"
        self.strokec = "#1B1040"
        self.setFixedHeight(self.ROWS * self.SZ + 6)
        self.setMinimumWidth(300)
        self.setToolTip(_t("Left click: fill colour. Right click: outline colour."))

    def set_current(self, fill, stroke):
        self.fillc, self.strokec = fill, stroke
        self.update()

    def cell(self, i):
        col, row = divmod(i, self.ROWS)
        return QRectF(70 + col * self.SZ, 3 + row * self.SZ, self.SZ - 1, self.SZ - 1)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#ECEFEE"))
        # current fill / outline indicator
        p.setPen(QPen(QColor("#555"), 1))
        p.setBrush(QColor(self.strokec) if self.strokec not in (None, "none") else Qt.NoBrush)
        p.drawRect(QRectF(26, 26, 32, 32))
        p.setBrush(QColor("#ECEFEE")); p.drawRect(QRectF(34, 34, 16, 16))
        p.setBrush(QColor(self.fillc) if self.fillc not in (None, "none") else Qt.NoBrush)
        p.drawRect(QRectF(6, 6, 34, 34))
        if self.fillc in (None, "none"):
            p.setPen(QPen(QColor("red"), 1)); p.drawLine(6, 40, 40, 6)
        # "no colour" cell, then swatches
        p.setPen(QPen(QColor("#888"), 1)); p.setBrush(QColor("white"))
        p.drawRect(QRectF(50, 3, self.SZ - 1, self.SZ - 1))
        p.setPen(QPen(QColor("red"), 1)); p.drawLine(50, 3 + self.SZ - 1, 50 + self.SZ - 1, 3)
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        for i, c in enumerate(self.colors):
            p.setBrush(QColor(c))
            p.drawRect(self.cell(i))

    def hit(self, pos):
        if QRectF(50, 3, self.SZ - 1, self.SZ - 1).contains(pos):
            return None, True
        for i, c in enumerate(self.colors):
            if self.cell(i).contains(pos):
                return c, True
        return None, False

    def mousePressEvent(self, ev):
        c, ok = self.hit(ev.position())
        if not ok:
            return
        if ev.button() == Qt.LeftButton:
            self.pickFill.emit(c)
        elif ev.button() == Qt.RightButton:
            self.pickStroke.emit(c)


# ------------------------------------------------------------------ tool icons (drawn, so no image files are needed)
_D = 'stroke-dasharray="3 3"'
TOOL_SVG = {
    "select": '<path d="M5 3l14 8-6 2-2 6z"/>',
    "node": '<path d="M12 2l3 3-3 3-3-3z"/><path d="M5 21c1-7 5-11 7-13M19 21c-1-7-5-11-7-13"/><circle cx="12" cy="5" r="1"/>',
    "pen": '<path d="M12 19l7-7 3 3-7 7zM18 13l-1.5-7.5L2 2l3.5 14.5L13 18zM2 2l7.6 7.6"/><circle cx="11" cy="11" r="2"/>',
    "rect": '<rect x="4" y="5" width="16" height="14" rx="1"/>',
    "ellipse": '<circle cx="12" cy="12" r="8"/>',
    "polygon": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/>',
    "star": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    "line": '<path d="M5 19L19 5"/>',
    "pencil": '<path d="M4 20l1-5L16 4l4 4L9 19z"/><path d="M14 6l4 4"/>',
    "eraser": '<path d="M4 16l9-9 7 7-6 6H8z"/><path d="M8.5 11.5l5 5"/>',
    "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12"/>',
    "knife": '<path d="M3 21L15 9l4-6 2 2-6 4L3 21z"/><path d="M13 11l2 2"/>',
    "text": '<path d="M5 5h14M12 5v14"/>',
    "eyedropper": '<path d="M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z"/>',
    "shapebuilder": '<circle cx="9" cy="12" r="6"/><circle cx="15" cy="12" r="6"/><path d="M12 7v10" stroke-opacity="0.6"/>',
    "artboard": '<path d="M6 2v14h16M2 6h14v16"/>',
    "zoom": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4M11 8v6M8 11h6"/>',
    "hand": '<path d="M18 11V6a2 2 0 0 0-4 0v5M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8"/>'
            '<path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.9-6-2.4l-3.6-3.6a2 2 0 0 1 2.8-2.8L7 15"/>',
}


def _svg_pm(body, color, size=18):
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
           f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    r.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def tool_icon(name):
    """thin line icons like the prototype: light, the active tool amber"""
    from PySide6.QtGui import QIcon
    body = TOOL_SVG.get(name, TOOL_SVG["select"])
    ic = QIcon()
    ic.addPixmap(_svg_pm(body, "#F3EAF7"), QIcon.Normal, QIcon.Off)
    ic.addPixmap(_svg_pm(body, "#FFD08A"), QIcon.Normal, QIcon.On)
    ic.addPixmap(_svg_pm(body, "#7E6F98"), QIcon.Disabled, QIcon.Off)
    return ic

