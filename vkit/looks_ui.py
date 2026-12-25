"""Panels, tools and dialogs for the Illustrator extras: Appearance, Width tool, Brushes, Warp, 3D extrude, Gradient mesh."""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import copy
import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap, QTransform
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from . import looks
from .model import VGroup, VItem, leaves_of
from .tools import Tool, top_of


def sel_leaves(v):
    out = []
    for s in v.selected():
        out += [x for x in leaves_of(s) if isinstance(x, VItem)]
    return out


def _restyle_all(items):
    for x in items:
        x.restyle()
        x.update()


# ====================================================================== Appearance
class AppearanceDialog(QDialog):
    def __init__(self, parent, e):
        super().__init__(parent)
        self.setWindowTitle(_t("Fill") if e["kind"] == "fill" else "Outline")
        self.e = dict(e)
        f = QFormLayout(self)
        self.cb = QPushButton()
        self.cb.clicked.connect(self._pick)
        f.addRow("Colour", self.cb)
        self.w = QDoubleSpinBox(); self.w.setRange(0.1, 500); self.w.setValue(float(e.get("width", 4))); self.w.setSuffix(" px")
        if e["kind"] == "stroke":
            f.addRow("Width", self.w)
        self.op = QSpinBox(); self.op.setRange(0, 100); self.op.setSuffix(" %"); self.op.setValue(int(round(float(e.get("opacity", 1)) * 100)))
        f.addRow("Opacity", self.op)
        self.pos = QComboBox(); self.pos.addItems(["Under the object's own fill and outline", "Over them"])
        self.pos.setCurrentIndex(0 if e.get("pos", "below") == "below" else 1)
        f.addRow("Place", self.pos)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        f.addRow(bb)
        self._paint()

    def _paint(self):
        self.cb.setStyleSheet(f"/*dg-keep*/QPushButton{{background:{self.e.get('color', '#000000')}; min-width:70px; min-height:22px;"
                              " border:1px solid rgba(255,255,255,0.3); border-radius:6px;}")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.e.get("color", "#000000")), self, "Colour")
        if c.isValid():
            self.e["color"] = c.name()
            self._paint()

    def result_entry(self):
        self.e.update(width=self.w.value(), opacity=self.op.value() / 100.0, pos="below" if self.pos.currentIndex() == 0 else "above")
        return self.e


class AppearancePanel(QWidget):
    """more fills and outlines on one object (Illustrator's Appearance panel). Top of the list = drawn last."""

    def __init__(self, view):
        super().__init__()
        self.v = view
        l = QVBoxLayout(self)
        l.setContentsMargins(6, 4, 6, 4)
        self.list = QListWidget()
        self.list.setMinimumHeight(90)
        self.list.itemDoubleClicked.connect(lambda it: self.edit(self.list.row(it)))
        l.addWidget(self.list)
        g = QGridLayout()
        for k, (t, tip, fn) in enumerate((("+ Fill", "Add another fill", lambda: self.add("fill")),
                                          ("+ Outline", "Add another outline (for example a wide one under the object)", lambda: self.add("stroke")),
                                          ("Edit", "Change the chosen entry", lambda: self.edit(self.list.currentRow())),
                                          ("▲", "Draw it later (more on top)", lambda: self.move(-1)), ("▼", "Draw it earlier", lambda: self.move(1)),
                                          ("Delete", "Remove the chosen entry", self.delete))):
            b = QPushButton(t); b.setToolTip(tip); b.clicked.connect(fn); g.addWidget(b, k // 3, k % 3)
        l.addLayout(g)
        self.hint = QLabel(_t("The object's own fill and outline are in the middle (Properties)."))
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("/*dg-keep*/color:#9C8FB5; font-size:11px;")
        l.addWidget(self.hint)
        view.selectionChanged2.connect(self.refresh)
        view.docChanged.connect(lambda: QTimer.singleShot(0, self.refresh))
        self.refresh()

    def _target(self):
        lv = sel_leaves(self.v)
        return lv[0] if lv else None

    def _entries(self):
        t = self._target()
        return list((t.meta or {}).get("appear") or []) if t else []

    def refresh(self):
        self.list.clear()
        ents = self._entries()
        # shown top = drawn last: above entries (reversed), the object itself, below entries (reversed)
        self._rows = []
        for i in reversed(range(len(ents))):
            if ents[i].get("pos") == "above":
                self._rows.append(i)
        self._rows.append(None)
        for i in reversed(range(len(ents))):
            if ents[i].get("pos", "below") == "below":
                self._rows.append(i)
        for r in self._rows:
            if r is None:
                it = QListWidgetItem("— the object's own fill and outline —")
                it.setForeground(QColor("#9C8FB5"))
            else:
                e = ents[r]
                txt = (f"Fill {e.get('color')}" if e["kind"] == "fill" else f"Outline {e.get('color')}  {float(e.get('width', 1)):g} px")
                if float(e.get("opacity", 1)) < 0.999:
                    txt += f"  {int(round(float(e['opacity']) * 100))} %"
                it = QListWidgetItem(txt)
                pm = QPixmap(14, 14); pm.fill(QColor(e.get("color", "#000000")))
                it.setIcon(QIcon(pm))
            self.list.addItem(it)
        self.setEnabled(self._target() is not None)

    def _apply(self, ents, label):
        items = sel_leaves(self.v)
        for x in items:
            x.meta = dict(x.meta or {})
            if ents:
                x.meta["appear"] = copy.deepcopy(ents)
            else:
                x.meta.pop("appear", None)
        _restyle_all(items)
        self.v.commit(label)
        self.refresh()

    def add(self, kind):
        if self._target() is None:
            return
        t = self._target()
        base = t.stroke["color"] if t.stroke["color"] not in (None, "none") else "#1D1548"
        e = {"kind": kind, "color": "#FFB347" if kind == "fill" else base, "width": max(4.0, t.stroke["width"] * 3), "opacity": 1.0, "pos": "below"}
        d = AppearanceDialog(self, e)
        if d.exec():
            self._apply(self._entries() + [d.result_entry()], "Appearance")

    def edit(self, row):
        if not (0 <= row < len(getattr(self, "_rows", []))) or self._rows[row] is None:
            return
        ents = self._entries()
        i = self._rows[row]
        d = AppearanceDialog(self, ents[i])
        if d.exec():
            ents[i] = d.result_entry()
            self._apply(ents, "Appearance")

    def delete(self):
        row = self.list.currentRow()
        if not (0 <= row < len(self._rows)) or self._rows[row] is None:
            return
        ents = self._entries()
        ents.pop(self._rows[row])
        self._apply(ents, "Appearance")

    def move(self, d):
        row = self.list.currentRow()
        if not (0 <= row < len(self._rows)) or self._rows[row] is None:
            return
        ents = self._entries()
        i = self._rows[row]
        j = i - d
        if 0 <= j < len(ents) and ents[j].get("pos") == ents[i].get("pos"):
            ents[i], ents[j] = ents[j], ents[i]
            self._apply(ents, "Appearance order")
            self.list.setCurrentRow(max(0, row + d))


# ====================================================================== Width tool (Shift+W)
class WidthTool(Tool):
    """drag on an outline to make it wider or thinner just there; Alt+click removes a width point"""
    cursor = Qt.SizeHorCursor

    def __init__(self, v):
        super().__init__(v)
        self.item, self.t = None, None

    def _nearest(self, p):
        from .extra import leaves_at
        for it in leaves_at(self.v, p, 8):
            if it.kind == "text" or it.stroke["width"] <= 0 or it.stroke["color"] in (None, "none"):
                continue
            inv, _ = it.sceneTransform().inverted()
            lp = inv.map(p)
            best = None
            for sp, _c in looks.subpaths(it.path()):
                pass
            path = it.path()
            L = path.length()
            n = max(50, min(1500, int(L / 2)))
            for i in range(n + 1):
                t = i / n
                q = path.pointAtPercent(path.percentAtLength(t * L))
                d = math.hypot(q.x() - lp.x(), q.y() - lp.y())
                if best is None or d < best[0]:
                    best = (d, t, q)
            if best is not None and best[0] < max(10 / self.v.zoom_factor(), it.stroke["width"] * 2):
                return it, best[1], best[2]
        return None, None, None

    def press(self, p, e):
        if e.button() != Qt.LeftButton:
            return
        it, t, q = self._nearest(p)
        if it is None:
            self.v.message.emit("Press on an outline (a line or a shape with an outline) and drag sideways")
            return
        prof = [list(x) for x in (it.meta.get("wprofile") or [[0, 1], [1, 1]])]
        if e.modifiers() & Qt.AltModifier:              # remove the nearest width point
            inner = [x for x in prof if 0 < x[0] < 1]
            if inner:
                k = min(inner, key=lambda x: abs(x[0] - t))
                prof.remove(k)
                it.meta = dict(it.meta, wprofile=prof)
                it.restyle(); it.update()
                self.v.commit("Width point removed")
            return
        self.item, self.t, self.anchor = it, t, q
        self.prof = prof
        k = next((x for x in prof if abs(x[0] - t) < 0.02), None)
        if k is None:
            k = [round(t, 4), looks._profile_at(prof, t)]
            prof.append(k)
            prof.sort(key=lambda x: x[0])
        self.k = k
        self.dragging = True

    def move(self, p, e):
        if not self.dragging or self.item is None:
            return
        inv, _ = self.item.sceneTransform().inverted()
        lp = inv.map(p)
        d = math.hypot(lp.x() - self.anchor.x(), lp.y() - self.anchor.y())
        self.k[1] = max(0.02, min(40.0, 2 * d / max(0.1, self.item.stroke["width"])))
        self.item.meta = dict(self.item.meta, wprofile=self.prof)
        self.item.restyle()
        self.item.update()

    def release(self, p, e):
        if self.dragging and self.item is not None:
            self.v.commit("Width tool")
        self.dragging = False
        self.item = None


def set_profile(v, name):
    items = [x for x in sel_leaves(v) if x.kind != "text"]
    for x in items:
        x.meta = dict(x.meta or {})
        if name == "Uniform":
            x.meta.pop("wprofile", None)
        else:
            x.meta["wprofile"] = copy.deepcopy(looks.PROFILES[name])
    _restyle_all(items)
    if items:
        v.commit("Width profile")
    else:
        v.message.emit("Select a line or a shape with an outline first")


# ====================================================================== Brushes
class BrushesPanel(QWidget):
    """art brushes (artwork laid along the line) and scatter brushes (copies along it). Click = put on the selection."""

    def __init__(self, view):
        super().__init__()
        self.v = view
        l = QVBoxLayout(self)
        l.setContentsMargins(6, 4, 6, 4)
        self.list = QListWidget()
        self.list.setIconSize(QSize(96, 24))
        self.list.setMinimumHeight(120)
        self.list.itemClicked.connect(lambda it: self.apply(self.list.row(it)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        l.addWidget(self.list)
        row = QHBoxLayout()
        row.addWidget(QLabel(_t("Size")))
        self.size = QSpinBox(); self.size.setRange(10, 1000); self.size.setValue(100); self.size.setSuffix(" %")
        self.size.setToolTip(_t("Brush size on the selected lines (relative to the outline width)"))
        self.size.valueChanged.connect(self._size)
        row.addWidget(self.size)
        rm = QPushButton(_t("Remove")); rm.setToolTip(_t("Take the brush off the selected lines")); rm.clicked.connect(self.remove)
        row.addWidget(rm)
        l.addLayout(row)
        row = QHBoxLayout()
        a = QPushButton(_t("New art brush")); a.setToolTip(_t("The selected artwork becomes a brush laid along lines")); a.clicked.connect(lambda: self.new("art"))
        b = QPushButton(_t("New scatter brush")); b.setToolTip(_t("The selected artwork is copied along lines")); b.clicked.connect(lambda: self.new("scatter"))
        row.addWidget(a); row.addWidget(b)
        l.addLayout(row)
        self.refresh()

    def _icon(self, b):
        pm = QPixmap(192, 48)
        pm.fill(Qt.transparent)
        fake = VItem(QPainterPath(QPointF(12, 30)))
        pa = QPainterPath(QPointF(12, 30)); pa.cubicTo(60, 6, 130, 46, 180, 20)
        fake.set_path(pa)
        fake.fill = {"type": "none", "c1": "#000", "c2": "#fff"}
        fake.stroke = dict(fake.stroke, width=2.4, color="#F3EAF7")
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        for path, br, pen in looks.brush_parts(fake, b):
            p.setBrush(br if br is not None else Qt.NoBrush)
            p.setPen(pen if pen is not None else Qt.NoPen)
            p.drawPath(path)
        p.end()
        pm.setDevicePixelRatio(2)
        return QIcon(pm)

    def refresh(self):
        self.list.clear()
        self.brushes = looks.load_brushes()
        for b in self.brushes:
            self.list.addItem(QListWidgetItem(self._icon(b), b["name"] + ("" if b["kind"] == "art" else "  (scatter)")))

    def apply(self, row):
        items = [x for x in sel_leaves(self.v) if x.kind != "text"]
        if not items:
            self.v.message.emit("Select a line first, then click a brush")
            return
        b = dict(self.brushes[row])
        b.pop("builtin", None)
        b["size"] = self.size.value()
        for x in items:
            x.meta = dict(x.meta or {}, brush=b)
            if x.stroke["width"] <= 0 or x.stroke["color"] in (None, "none"):
                x.stroke = dict(x.stroke, width=1.0, color="#1D1548")
        _restyle_all(items)
        self.v.commit("Brush")

    def _size(self, val):
        items = [x for x in sel_leaves(self.v) if (x.meta or {}).get("brush")]
        for x in items:
            x.meta = dict(x.meta, brush=dict(x.meta["brush"], size=val))
        _restyle_all(items)
        if items:
            self.v.commit("Brush size")

    def remove(self):
        items = [x for x in sel_leaves(self.v) if (x.meta or {}).get("brush")]
        for x in items:
            x.meta = dict(x.meta)
            x.meta.pop("brush", None)
        _restyle_all(items)
        if items:
            self.v.commit("Remove brush")

    def new(self, kind):
        s = self.v.selected()
        if not s:
            self.v.message.emit("Select the artwork for the brush first")
            return
        name, ok = QInputDialog.getText(self, _t("New brush"), "Name:", text=("Art brush" if kind == "art" else "Scatter brush"))
        if not ok:
            return
        b = looks.brush_from_items(s, kind, name.strip() or "Brush")
        if b is None:
            return
        lst = looks.load_brushes() + [b]
        looks.save_own_brushes(lst)
        self.refresh()

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        row = self.list.row(it)
        if self.brushes[row].get("builtin"):
            return
        m = QMenu(self)
        m.addAction(_t("Delete brush"), lambda: self._delete(row))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def _delete(self, row):
        lst = looks.load_brushes()
        lst.pop(row)
        looks.save_own_brushes(lst)
        self.refresh()


def expand_appearance(v):
    """Object > Expand appearance: every part becomes a normal object (for other programs / cutting plotters)"""
    from . import ops
    items = [x for x in sel_leaves(v) if looks.special(x)]
    new = []
    for it in items:
        t = it.sceneTransform()
        for pa, pf, pst, op in looks.export_parts(it):
            fill = dict(it.fill) if pf == "base" else ({"type": "solid", "c1": pf, "c2": "#FFFFFF"} if pf else {"type": "none", "c1": "#000000", "c2": "#FFFFFF"})
            st = {"color": pst[0], "width": pst[1], "dash": "solid", "join": pst[2], "cap": pst[3]} if pst else dict(it.stroke, width=0)
            n = VItem(t.map(pa), fill, st)
            n.setOpacity(op)
            n.layer = it.layer
            n.name = it.name
            v.scene_.addItem(n)
            n.setZValue(it.zValue())
            if it.group() is not None:
                it.group().addToGroup(n)
            new.append(n)
        if it.group() is not None:
            it.group().removeFromGroup(it)
        v.scene_.removeItem(it)
    ops.normalize_z(v)
    if new:
        ops.select(v, new)
        v.commit("Expand appearance")
    else:
        v.message.emit("Nothing to expand: select objects with Appearance, a width profile or a brush")


# ====================================================================== Warp (Envelope > Make with warp)
WARPS = ["Arc", "Arc lower", "Arc upper", "Arch", "Bulge", "Shell lower", "Shell upper", "Flag", "Wave", "Fish", "Rise",
         "Fisheye", "Inflate", "Squeeze", "Twist"]


def warp_fn(style, bend, rect, vertical=False):
    b = bend / 100.0
    L, T, W, H = rect.left(), rect.top(), max(1e-6, rect.width()), max(1e-6, rect.height())
    cx, cy = rect.center().x(), rect.center().y()

    def f(x, y):
        if vertical:                                   # the same warps, turned 90°
            x, y = cx + (y - cy) * W / H, cy - (x - cx) * H / W
        u, w = (x - L) / W, (y - T) / H
        s = 2 * u - 1
        nx, ny = x, y
        if style == "Arc":                             # the middle line becomes part of a circle
            if abs(b) > 1e-3:
                R = W / (abs(b) * math.pi)
                th = s * abs(b) * math.pi / 2
                if b > 0:
                    r = R + (cy - y)
                    nx, ny = cx + r * math.sin(th), (cy + R) - r * math.cos(th)
                else:
                    r = R + (y - cy)
                    nx, ny = cx + r * math.sin(th), (cy - R) + r * math.cos(th)
        elif style == "Arc lower":
            ny = y - b * H * 0.5 * (1 - s * s) * w
        elif style == "Arc upper":
            ny = y - b * H * 0.5 * (1 - s * s) * (1 - w)
        elif style == "Arch":
            ny = y - b * H * 0.5 * (1 - s * s)
        elif style == "Bulge":
            ny = y - b * H * 0.5 * (1 - s * s) * (1 - 2 * w)
        elif style == "Shell lower":
            ny = y + b * H * 0.5 * (s * s) * w
        elif style == "Shell upper":
            ny = y - b * H * 0.5 * (s * s) * (1 - w)
        elif style == "Flag":
            ny = y + b * H * 0.25 * math.sin(2 * math.pi * u)
        elif style == "Wave":
            ny = y + b * H * 0.25 * math.sin(2 * math.pi * u) * (1 - abs(2 * w - 1) * 0.6)
        elif style == "Fish":
            ny = cy + (y - cy) * (1 + b * 0.6 * (0.5 - u) * 2 * (1 - abs(s) * 0.3))
        elif style == "Rise":
            ny = y - b * H * 0.5 * u
        elif style == "Fisheye":
            d = math.hypot(s, 2 * w - 1)
            k = 1 + b * 0.6 * max(0.0, 1 - d)
            nx, ny = cx + (x - cx) * k, cy + (y - cy) * k
        elif style == "Inflate":
            k = 1 + b * 0.35 * (1 - (2 * w - 1) ** 2)
            k2 = 1 + b * 0.35 * (1 - s * s)
            nx, ny = cx + (x - cx) * k, cy + (y - cy) * k2
        elif style == "Squeeze":
            nx = cx + (x - cx) * (1 - b * 0.5 * (1 - (2 * w - 1) ** 2))
        elif style == "Twist":
            d = min(1.0, math.hypot((x - cx) / (W / 2), (y - cy) / (H / 2)))
            a = b * math.pi * (1 - d)
            dx, dy = x - cx, y - cy
            nx, ny = cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a)
        if vertical:
            nx, ny = cx - (ny - cy) * W / H, cy + (nx - cx) * H / W
        return nx, ny
    return f


def warp_path(path, fn, step):
    """map every point through the warp; long straight pieces are cut first so they bend"""
    res = QPainterPath()
    res.setFillRule(path.fillRule())
    for poly in path.toSubpathPolygons():
        pts = [poly[i] for i in range(poly.size())]
        if not pts:
            continue
        closed = len(pts) > 2 and pts[0] == pts[-1]
        dense = []
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(b.x() - a.x(), b.y() - a.y()) / step))
            for k in range(n):
                dense.append((a.x() + (b.x() - a.x()) * k / n, a.y() + (b.y() - a.y()) * k / n))
        dense.append((pts[-1].x(), pts[-1].y()))
        m = [fn(x, y) for x, y in dense]
        q = QPainterPath(QPointF(*m[0]))
        for x, y in m[1:]:
            q.lineTo(x, y)
        if closed:
            q.closeSubpath()
        res.addPath(q)
    return res


class WarpDialog(QDialog):
    """Object > Warp: bends the selection (Arc, Flag, Wave, Fish, Twist …) – you see it while you set it"""

    def __init__(self, parent, v):
        super().__init__(parent)
        self.v = v
        self.setWindowTitle(_t("Warp"))
        self.items = sel_leaves(v)
        self.orig = {id(x): (QPainterPath(x.sceneTransform().map(x.path())), x.kind, dict(x.meta or {})) for x in self.items}
        r = QRectF()
        for x in self.items:
            r = r.united(self.orig[id(x)][0].boundingRect())
        self.rect = r
        f = QFormLayout(self)
        self.style = QComboBox(); self.style.addItems(WARPS)
        self.bend = QSlider(Qt.Horizontal); self.bend.setRange(-100, 100); self.bend.setValue(50)
        self.bend_l = QLabel("50 %")
        self.vert = QCheckBox(_t("Vertical"))
        row = QHBoxLayout(); row.addWidget(self.bend, 1); row.addWidget(self.bend_l)
        f.addRow("Style", self.style)
        f.addRow("Bend", row)
        f.addRow("", self.vert)
        note = QLabel(_t("Text becomes outlines. Curves become many short lines."))
        note.setStyleSheet("/*dg-keep*/color:#9C8FB5; font-size:11px;")
        f.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.style.currentIndexChanged.connect(self._live)
        self.bend.valueChanged.connect(self._live)
        self.vert.toggled.connect(self._live)
        self._live()

    def _live(self, *_):
        self.bend_l.setText(f"{self.bend.value()} %")
        fn = warp_fn(self.style.currentText(), self.bend.value(), self.rect, self.vert.isChecked())
        step = max(0.5, max(self.rect.width(), self.rect.height()) / 150)
        for x in self.items:
            sp, _k, _m = self.orig[id(x)]
            inv, _ = x.sceneTransform().inverted()
            if x.kind == "text":
                x.kind = "path"
            x.set_path(inv.map(warp_path(sp, fn, step)))
            x.update()

    def done(self, r):
        if r != QDialog.Accepted:
            for x in self.items:
                sp, k, m = self.orig[id(x)]
                inv, _ = x.sceneTransform().inverted()
                x.kind, x.meta = k, m
                x.set_path(inv.map(sp))
                x.update()
        else:
            for x in self.items:
                if self.orig[id(x)][1] == "text":
                    x.meta = {k: val for k, val in (x.meta or {}).items() if k not in ("text", "family", "size", "bold", "italic",
                                                                                        "tracking", "leading", "align", "angle", "on_path")}
            self.v.commit("Warp")
        super().done(r)


# ====================================================================== 3D extrude
class ExtrudeDialog(QDialog):
    """Effect > 3D extrude: a side wall behind each selected shape, in a darker shade (the result is normal shapes)"""

    def __init__(self, parent, v):
        super().__init__(parent)
        self.v = v
        self.setWindowTitle(_t("3D extrude"))
        self.items = [x for x in sel_leaves(v)]
        self.made = []
        f = QFormLayout(self)
        self.depth = QDoubleSpinBox(); self.depth.setRange(1, 2000); self.depth.setValue(30); self.depth.setSuffix(" px")
        self.angle = QSpinBox(); self.angle.setRange(0, 359); self.angle.setValue(45); self.angle.setSuffix(" °"); self.angle.setWrapping(True)
        self.dark = QSpinBox(); self.dark.setRange(0, 90); self.dark.setValue(35); self.dark.setSuffix(" %")
        self.shade = QCheckBox(_t("Shade the side (light to dark)")); self.shade.setChecked(True)
        f.addRow("Depth", self.depth)
        f.addRow("Direction", self.angle)
        f.addRow("Side darker by", self.dark)
        f.addRow("", self.shade)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        f.addRow(bb)
        for w in (self.depth, self.angle, self.dark):
            w.valueChanged.connect(self._live)
        self.shade.toggled.connect(self._live)
        self._live()

    def _clear(self):
        for m in self.made:
            if m.scene() is not None:
                self.v.scene_.removeItem(m)
        self.made = []

    def _live(self, *_):
        self._clear()
        a = math.radians(self.angle.value())
        dx, dy = math.cos(a), math.sin(a)
        depth = self.depth.value()
        n = int(min(240, max(4, depth / 1.0)))
        for x in self.items:
            base = x.sceneTransform().map(x.path())
            if x.fill["type"] == "none" and x.stroke["width"] > 0:
                from PySide6.QtGui import QPainterPathStroker
                k = QPainterPathStroker(); k.setWidth(x.stroke["width"])
                base = k.createStroke(base)
            acc = QPainterPath()
            acc.setFillRule(Qt.WindingFill)
            for i in range(n + 1):
                acc.addPath(base.translated(dx * depth * i / n, dy * depth * i / n))
            side = acc.simplified()
            c = QColor(x.fill["c1"] if x.fill["type"] != "none" else x.stroke["color"])
            d1 = c.darker(100 + self.dark.value() * 2)
            d2 = c.darker(100 + self.dark.value() * 4)
            if self.shade.isChecked():
                fill = {"type": "linear", "c1": d1.name(), "c2": d2.name(), "angle": self.angle.value()}
            else:
                fill = {"type": "solid", "c1": d1.name(), "c2": "#FFFFFF"}
            it = VItem(side, fill, dict(x.stroke, width=0))
            it.layer = x.layer
            it.name = (x.name or "Shape") + " 3D side"
            it.setZValue(top_of(x).zValue() - 0.5)
            self.v.scene_.addItem(it)
            self.made.append(it)

    def done(self, r):
        if r != QDialog.Accepted:
            self._clear()
        else:
            from . import ops
            ops.normalize_z(self.v)
            self.v.commit("3D extrude")
        super().done(r)


# ====================================================================== Gradient mesh fill
class MeshDialog(QDialog):
    """Object > Gradient mesh: a grid of colour points blended across the shape"""

    def __init__(self, parent, v):
        super().__init__(parent)
        self.v = v
        self.setWindowTitle(_t("Gradient mesh"))
        self.items = [x for x in sel_leaves(v) if x.kind != "text"]
        self.old = {id(x): dict(x.fill) for x in self.items}
        cur = next((x.fill for x in self.items if x.fill.get("type") == "mesh"), None)
        if cur:
            self.grid = [list(r) for r in cur["grid"]]
        else:
            c = QColor(self.items[0].fill.get("c1", "#FFB347")) if self.items else QColor("#FFB347")
            self.grid = [["#FFE2B8", c.name(), "#E8577E"], [c.name(), "#FF7A59", "#4A1F6E"], ["#E8577E", "#4A1F6E", "#1D1548"]]
        v_ = QVBoxLayout(self)
        f = QFormLayout()
        self.rows = QSpinBox(); self.rows.setRange(2, 6); self.rows.setValue(len(self.grid))
        self.cols = QSpinBox(); self.cols.setRange(2, 6); self.cols.setValue(len(self.grid[0]))
        f.addRow("Rows", self.rows)
        f.addRow("Columns", self.cols)
        v_.addLayout(f)
        self.gw = QWidget()
        self.gl = QGridLayout(self.gw)
        self.gl.setSpacing(6)
        v_.addWidget(self.gw)
        note = QLabel(_t("Click a point to choose its colour. The colours blend smoothly between the points."))
        note.setWordWrap(True)
        note.setStyleSheet("/*dg-keep*/color:#9C8FB5; font-size:11px;")
        v_.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v_.addWidget(bb)
        self.rows.valueChanged.connect(self._resize)
        self.cols.valueChanged.connect(self._resize)
        self._build()
        self._live()

    def _resize(self, *_):
        r, c = self.rows.value(), self.cols.value()
        old = self.grid

        def at(i, j):
            oi = round(i * (len(old) - 1) / max(1, r - 1))
            oj = round(j * (len(old[0]) - 1) / max(1, c - 1))
            return old[oi][oj]
        self.grid = [[at(i, j) for j in range(c)] for i in range(r)]
        self._build()
        self._live()

    def _build(self):
        while self.gl.count():
            w = self.gl.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, row in enumerate(self.grid):
            for j, col in enumerate(row):
                b = QPushButton()
                b.setFixedSize(34, 34)
                b.setStyleSheet(f"/*dg-keep*/QPushButton{{background:{col}; border:1px solid rgba(255,255,255,0.4); border-radius:17px;}}")
                b.clicked.connect(lambda _=False, i=i, j=j: self._pick(i, j))
                self.gl.addWidget(b, i, j)

    def _pick(self, i, j):
        c = QColorDialog.getColor(QColor(self.grid[i][j]), self, "Mesh point colour")
        if c.isValid():
            self.grid[i][j] = c.name()
            self._build()
            self._live()

    def _live(self):
        avg = looks.mesh_average(self.grid)
        for x in self.items:
            x.fill = {"type": "mesh", "grid": [list(r) for r in self.grid], "c1": avg, "c2": "#FFFFFF", "angle": 0}
            x.restyle()
            x.update()

    def done(self, r):
        if r != QDialog.Accepted:
            for x in self.items:
                x.fill = self.old[id(x)]
                x.restyle()
                x.update()
        else:
            self.v.commit("Gradient mesh")
        super().done(r)
