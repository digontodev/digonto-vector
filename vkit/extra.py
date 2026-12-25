"""More Illustrator tools: Scissors, Knife, Eraser, live effects (shadow / glow / blur), CMYK colours, Symbols."""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import json
import math
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPainterPathStroker, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGraphicsPathItem,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from .model import VGroup, VItem, item_from_json, top_level
from .nodes import Node, Sub, path_from_subs, simplify, subs_from_path
from .tools import Tool, level_of, top_of


# ============================================================ helpers
def leaves_at(v, pos, tol_px=6):
    """the single objects (not groups) under a point, front first"""
    t = tol_px / v.zoom_factor()
    out = []
    for it in v.scene_.items(QRectF(pos.x() - t, pos.y() - t, 2 * t, 2 * t), Qt.IntersectsItemShape, Qt.DescendingOrder):
        if isinstance(it, VItem) and it.isVisible() and not top_of(it).is_locked() and level_of(v, it) is not None:
            out.append(it)
    return out


def _area(path):
    tot = 0.0
    for poly in path.toFillPolygons():
        pts = [poly[i] for i in range(poly.size())]
        tot += abs(sum(pts[i].x() * pts[(i + 1) % len(pts)].y() - pts[(i + 1) % len(pts)].x() * pts[i].y() for i in range(len(pts)))) / 2
    return tot


def split_regions(path):
    """a shape that fell apart (after a cut) -> one path per separate piece; holes stay with their piece"""
    subs = [path_from_subs([sb]) for sb in subs_from_path(path)]
    subs = [s for s in subs if _area(s) > 0.5]
    if len(subs) < 2:
        return [path] if not path.isEmpty() else []
    subs.sort(key=_area, reverse=True)
    pieces = []                     # [outer, [holes]]
    for s in subs:
        probe = s.pointAtPercent(0.0)
        home = None
        for pc in pieces:
            if pc[0].contains(probe) and not any(h.contains(probe) for h in pc[1]):
                home = pc
        if home is not None and len(home) and _area(s) < _area(home[0]):
            home[1].append(s)
        else:
            pieces.append([s, []])
    out = []
    for outer, holes in pieces:
        p = QPainterPath(outer)
        for h in holes:
            p.addPath(h)
        p.setFillRule(Qt.OddEvenFill)
        out.append(p)
    return out


def _replace(v, it, paths):
    """put the pieces where the object was (same look, layer and place in the stack)"""
    from . import ops
    z, lay = it.zValue(), it.layer
    g = it.group()
    new = []
    inv, _ok = it.sceneTransform().inverted()
    for k, pa in enumerate(paths):
        n = VItem(inv.map(pa), dict(it.fill), dict(it.stroke))
        n.layer, n.name, n.meta = lay, it.name, {}
        n.fx = dict(getattr(it, "fx", {}) or {})
        n.setOpacity(it.opacity())
        n.setZValue(z + k * 1e-3)
        n.restyle()
        v.scene_.addItem(n)
        if g is not None:
            g.addToGroup(n)
        new.append(n)
    if g is not None:
        g.removeFromGroup(it)
    v.scene_.removeItem(it)
    ops.normalize_z(v)
    return new


def _bez_split(p0, p1, p2, p3, t):
    a, b, c = p0 + (p1 - p0) * t, p1 + (p2 - p1) * t, p2 + (p3 - p2) * t
    d, e = a + (b - a) * t, b + (c - b) * t
    f = d + (e - d) * t
    return (p0, a, d, f), (f, e, c, p3)


def _bez_at(p0, p1, p2, p3, t):
    u = 1 - t
    return p0 * (u * u * u) + p1 * (3 * u * u * t) + p2 * (3 * u * t * t) + p3 * (t * t * t)


# ============================================================ scissors (C)
class ScissorsTool(Tool):
    """click on the outline of an object: it is cut there (a closed shape opens, an open line becomes two)"""
    cursor = Qt.CrossCursor

    def press(self, p, e):
        if e.button() != Qt.LeftButton:
            return
        for it in leaves_at(self.v, p, 6):
            if it.kind == "text":
                continue
            if self.cut(it, p):
                return
        self.v.message.emit("Click exactly on a line or the edge of a shape")

    def cut(self, it, p):
        tr = it.sceneTransform()
        inv, _ = tr.inverted()
        lp = inv.map(p)
        subs = subs_from_path(it.path())
        best = None
        tol = 7 / self.v.zoom_factor()
        for si, sb in enumerate(subs):
            ns = sb.nodes
            count = len(ns) + (1 if sb.closed else 0) - 1
            for k in range(count):
                a, b = ns[k], ns[(k + 1) % len(ns)]
                c1 = a.hout if a.hout is not None else a.p
                c2 = b.hin if b.hin is not None else b.p
                for j in range(41):
                    t = j / 40
                    q = _bez_at(a.p, c1, c2, b.p, t)
                    d = math.hypot(q.x() - lp.x(), q.y() - lp.y())
                    if best is None or d < best[0]:
                        best = (d, si, k, t)
        if best is None or best[0] > tol:
            return False
        _d, si, k, t = best
        sb = subs[si]
        ns = sb.nodes
        a, b = ns[k], ns[(k + 1) % len(ns)]
        curve = a.hout is not None or b.hin is not None
        if t <= 0.02:
            t_node = k
        elif t >= 0.98:
            t_node = (k + 1) % len(ns)
        else:
            if curve:
                L, R = _bez_split(a.p, a.hout or a.p, b.hin or b.p, b.p, t)
                a.hout = QPointF(L[1])
                mid = Node(L[3], hin=L[2], hout=R[1])
                b.hin = QPointF(R[2])
            else:
                mid = Node(a.p + (b.p - a.p) * t)
            ns.insert(k + 1, mid)
            t_node = k + 1
        if sb.closed:                                   # open the shape at that point
            order = ns[t_node:] + ns[:t_node]
            first = order[0]
            end = Node(first.p, hin=first.hin)
            first.hin = None
            new = Sub([n for n in order] + [end], False)
            subs[si] = new
            it.set_path(path_from_subs(subs, it.path().fillRule()))
            self.v.commit("Scissors")
            return True
        if t_node in (0, len(ns) - 1):
            return False                                 # already an end
        left = [n.copy() for n in ns[:t_node + 1]]
        right = [n.copy() for n in ns[t_node:]]
        left[-1].hout = None
        right[0].hin = None
        others = [s for i, s in enumerate(subs) if i != si]
        pa = path_from_subs(others + [Sub(left, False)])
        pb = path_from_subs([Sub(right, False)])
        _replace(self.v, it, [tr.map(pa), tr.map(pb)])
        self.v.commit("Scissors")
        return True


# ============================================================ knife and eraser (freehand)
class _Freehand(Tool):
    cursor = Qt.CrossCursor
    width_px = 0.0

    def __init__(self, v):
        super().__init__(v)
        self.pts, self.preview = [], None

    def press(self, p, e):
        if e.button() != Qt.LeftButton:
            return
        self.pts = [QPointF(p)]
        self.dragging = True
        self.preview = QGraphicsPathItem()
        z = self.v.zoom_factor()
        w = self.width_px if self.width_px > 0 else 1.5 / z
        pen = QPen(QColor(255, 122, 89, 200) if self.width_px <= 0 else QColor(255, 179, 71, 90), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        self.preview.setPen(pen)
        self.preview.setZValue(1e12)
        self.v.scene_.addItem(self.preview)

    def move(self, p, e):
        if not self.dragging:
            return
        if math.hypot(p.x() - self.pts[-1].x(), p.y() - self.pts[-1].y()) * self.v.zoom_factor() < 2:
            return
        self.pts.append(QPointF(p))
        pa = QPainterPath(self.pts[0])
        for q in self.pts[1:]:
            pa.lineTo(q)
        self.preview.setPath(pa)

    def release(self, p, e):
        if not self.dragging:
            return
        self.dragging = False
        if self.preview is not None:
            self.v.scene_.removeItem(self.preview)
            self.preview = None
        pts = simplify(self.pts, 1.0 / self.v.zoom_factor())
        if len(pts) >= 2:
            line = QPainterPath(pts[0])
            for q in pts[1:]:
                line.lineTo(q)
            self.apply(line)

    def targets(self, area):
        """the selected objects - or, with nothing selected, every unlocked filled object the stroke touches"""
        sel = [x for s in self.v.selected() for x in (s.leaves() if isinstance(s, VGroup) else [s])]
        pool = sel if sel else [x for t in top_level(self.v.scene_) for x in (t.leaves() if isinstance(t, VGroup) else [t])]
        out = []
        for it in pool:
            if not isinstance(it, VItem) or not it.isVisible() or top_of(it).is_locked() or it.fill["type"] == "none":
                continue
            if it.sceneTransform().map(it.path()).intersects(area):
                out.append(it)
        return out


class KnifeTool(_Freehand):
    """drag a line through filled shapes: they are cut into separate pieces along it (Illustrator's Knife)"""

    def apply(self, line):
        k = QPainterPathStroker()
        k.setWidth(0.02)
        k.setCapStyle(Qt.FlatCap)
        cut = k.createStroke(line)
        done = 0
        new = []
        for it in self.targets(cut):
            whole = it.sceneTransform().map(it.path())
            pieces = split_regions(whole.subtracted(cut).simplified())
            if len(pieces) < 2:
                continue
            new += _replace(self.v, it, pieces)
            done += 1
        if done:
            from . import ops
            ops.select(self.v, new)
            self.v.commit("Knife")
        else:
            self.v.message.emit("Drag the knife right across a filled shape")


class EraserTool(_Freehand):
    """paint over filled shapes to erase parts of them (Illustrator's Eraser; Shift+E). Size in the option bar."""
    size_mm = 4.0

    @property
    def width_px(self):
        from .model import PX_PER_MM
        return self.size_mm * PX_PER_MM

    def apply(self, line):
        k = QPainterPathStroker()
        k.setWidth(self.width_px)
        k.setCapStyle(Qt.RoundCap)
        k.setJoinStyle(Qt.RoundJoin)
        rub = k.createStroke(line).simplified()
        done = 0
        for it in self.targets(rub):
            whole = it.sceneTransform().map(it.path())
            rest = whole.subtracted(rub).simplified()
            if rest.isEmpty():
                if it.group() is not None:
                    it.group().removeFromGroup(it)
                self.v.scene_.removeItem(it)
            else:
                _replace(self.v, it, split_regions(rest))
            done += 1
        if done:
            self.v.commit("Eraser")


# ============================================================ live effects
class FxDialog(QDialog):
    """drop shadow / outer glow / blur for the selected objects; the picture changes while you set it"""

    def __init__(self, parent, v, kind):
        super().__init__(parent)
        self.v, self.kind = v, kind
        self.setWindowTitle({"shadow": "Drop shadow", "glow": "Outer glow", "blur": "Gaussian blur"}[kind])
        self.items = [x for s in v.selected() for x in (s.leaves() if isinstance(s, VGroup) else [s]) if isinstance(x, VItem)]
        self.old = {id(x): dict(getattr(x, "fx", {}) or {}) for x in self.items}
        cur = next((dict(x.fx) for x in self.items if getattr(x, "fx", {}).get("type") == kind), {})
        f = QFormLayout(self)
        self.color = QColor(cur.get("color", "#000000" if kind == "shadow" else "#FFB347"))
        self.cbtn = QPushButton()
        self.cbtn.clicked.connect(self._pick)
        self.op = QSpinBox(); self.op.setRange(0, 100); self.op.setSuffix(" %"); self.op.setValue(int(round(float(cur.get("opacity", 0.5 if kind == "shadow" else 0.8)) * 100)))
        self.blur = QDoubleSpinBox(); self.blur.setRange(0, 200); self.blur.setValue(float(cur.get("blur", 10 if kind != "blur" else 6)))
        self.dx = QDoubleSpinBox(); self.dx.setRange(-500, 500); self.dx.setValue(float(cur.get("dx", 6)))
        self.dy = QDoubleSpinBox(); self.dy.setRange(-500, 500); self.dy.setValue(float(cur.get("dy", 6)))
        if kind != "blur":
            f.addRow("Colour", self.cbtn)
            f.addRow("Opacity", self.op)
        f.addRow("Blur" if kind != "blur" else "Radius", self.blur)
        if kind == "shadow":
            f.addRow("Across (px)", self.dx)
            f.addRow("Down (px)", self.dy)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        for w in (self.op, self.blur, self.dx, self.dy):
            w.valueChanged.connect(self._live)
        self._paint_btn()
        self._live()

    def _paint_btn(self):
        self.cbtn.setStyleSheet(f"/*dg-keep*/QPushButton{{background:{self.color.name()}; min-width:60px; min-height:22px;"
                                " border:1px solid rgba(255,255,255,0.3); border-radius:6px;}")

    def _pick(self):
        c = QColorDialog.getColor(self.color, self, "Colour")
        if c.isValid():
            self.color = c
            self._paint_btn()
            self._live()

    def values(self):
        d = {"type": self.kind, "blur": self.blur.value()}
        if self.kind != "blur":
            d.update(color=self.color.name(), opacity=self.op.value() / 100.0)
        if self.kind == "shadow":
            d.update(dx=self.dx.value(), dy=self.dy.value())
        return d

    def _live(self, *_):
        from .model import apply_fx
        for x in self.items:
            x.fx = self.values()
            apply_fx(x)

    def done(self, r):
        from .model import apply_fx
        if r != QDialog.Accepted:
            for x in self.items:
                x.fx = self.old.get(id(x), {})
                apply_fx(x)
        else:
            self.v.commit(self.windowTitle())
        super().done(r)


def remove_fx(v):
    from .model import apply_fx
    items = [x for s in v.selected() for x in (s.leaves() if isinstance(s, VGroup) else [s]) if isinstance(x, VItem)]
    for x in items:
        x.fx = {}
        apply_fx(x)
    if items:
        v.commit("Remove effects")


# ============================================================ CMYK colours
class CmykDialog(QDialog):
    """type a colour as C M Y K (print). The drawing shows it in RGB; EPS export (CMYK) writes these exact values."""

    def __init__(self, parent, color="#000000", cmyk=None):
        super().__init__(parent)
        from .epsai import rgb_to_cmyk
        self.setWindowTitle(_t("CMYK colour"))
        c = cmyk or rgb_to_cmyk(color)
        v = QVBoxLayout(self)
        self.sw = QLabel()
        self.sw.setFixedHeight(36)
        v.addWidget(self.sw)
        f = QFormLayout()
        self.sp = []
        for name, val in zip(("C", "M", "Y", "K"), c):
            s = QSpinBox()
            s.setRange(0, 100)
            s.setSuffix(" %")
            s.setValue(int(round(val * 100)))
            s.valueChanged.connect(self._show)
            f.addRow(name, s)
            self.sp.append(s)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._show()

    def cmyk(self):
        return tuple(s.value() / 100.0 for s in self.sp)

    def rgb(self):
        c, m, y, k = self.cmyk()
        return QColor.fromRgbF((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)).name()

    def _show(self, *_):
        self.sw.setStyleSheet(f"/*dg-keep*/background:{self.rgb()}; border-radius:6px; border:1px solid rgba(255,255,255,0.3);")


# ============================================================ symbols (a library of reusable pieces)
def _sym_file():
    base = os.path.join(os.path.expanduser("~"), ".config", "digonto")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "vector-symbols.json")


def load_symbols():
    try:
        with open(_sym_file(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save_symbols(lst):
    with open(_sym_file(), "w", encoding="utf-8") as f:
        json.dump(lst, f)


class SymbolsPanel(QWidget):
    """save a selection as a symbol and place it again in any drawing (double-click or the Place button)"""

    def __init__(self, view):
        super().__init__()
        self.v = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(56, 56))
        self.list.setGridSize(QSize(72, 84))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMinimumHeight(110)
        self.list.itemDoubleClicked.connect(lambda it: self.place(self.list.row(it)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        a = QPushButton(_t("Add selection"))
        a.setToolTip(_t("Keep the selected objects as a symbol (in every drawing)"))
        a.clicked.connect(self.add)
        b = QPushButton(_t("Place"))
        b.clicked.connect(lambda: self.place(self.list.currentRow()))
        row.addWidget(a)
        row.addWidget(b)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for s in load_symbols():
            it = QListWidgetItem(self._icon(s["items"]), s.get("name", "Symbol"))
            self.list.addItem(it)

    def _icon(self, items):
        objs = [item_from_json(d) for d in items]
        r = QRectF()
        for o in objs:
            r = r.united(o.sceneBoundingRect())
        pm = QPixmap(112, 112)
        pm.fill(Qt.transparent)
        if r.isValid() and r.width() > 0 and r.height() > 0:
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            sc = min(100 / r.width(), 100 / r.height())
            p.translate(56, 56)
            p.scale(sc, sc)
            p.translate(-r.center())
            from PySide6.QtWidgets import QStyleOptionGraphicsItem
            opt = QStyleOptionGraphicsItem()

            def draw(o):
                if isinstance(o, VGroup):
                    for c in o.childItems():
                        draw(c)
                else:
                    p.setPen(o.pen())
                    p.setBrush(o.brush())
                    p.drawPath(o.path())
            for o in objs:
                draw(o)
            p.end()
        pm.setDevicePixelRatio(2)
        return QIcon(pm)

    def add(self):
        from PySide6.QtWidgets import QInputDialog
        sel = self.v.selected()
        if not sel:
            self.v.message.emit("Select the objects for the symbol first")
            return
        name, ok = QInputDialog.getText(self, _t("New symbol"), "Name:", text=f"Symbol {self.list.count() + 1}")
        if not ok:
            return
        lst = load_symbols()
        lst.append({"name": name.strip() or "Symbol", "items": [s.to_json() for s in sel]})
        save_symbols(lst)
        self.refresh()

    def place(self, row):
        from . import ops
        lst = load_symbols()
        if not (0 <= row < len(lst)):
            return
        objs = [item_from_json(d) for d in lst[row]["items"]]
        r = QRectF()
        for o in objs:
            r = r.united(o.sceneBoundingRect())
        c = self.v.mapToScene(self.v.viewport().rect().center())
        t = QTransform().translate(c.x() - r.center().x(), c.y() - r.center().y())
        lay = self.v.cur_layer
        for o in objs:
            o.bake(t)
            o.layer = lay
            for lf in (o.leaves() if isinstance(o, VGroup) else [o]):
                lf.layer = lay
            o.setZValue(1e9)
            self.v.scene_.addItem(o)
        ops.normalize_z(self.v)
        ops.select(self.v, objs)
        self.v.commit("Place symbol")

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        row = self.list.row(it)
        m = QMenu(self)
        m.addAction(_t("Place"), lambda: self.place(row))
        m.addAction(_t("Rename…"), lambda: self._rename(row))
        m.addAction(_t("Delete"), lambda: self._delete(row))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def _rename(self, row):
        from PySide6.QtWidgets import QInputDialog
        lst = load_symbols()
        n, ok = QInputDialog.getText(self, _t("Rename symbol"), "Name:", text=lst[row].get("name", ""))
        if ok and n.strip():
            lst[row]["name"] = n.strip()
            save_symbols(lst)
            self.refresh()

    def _delete(self, row):
        lst = load_symbols()
        del lst[row]
        save_symbols(lst)
        self.refresh()
