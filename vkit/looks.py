"""Live looks of an object, all kept in item.meta (so they are saved, copied and undone with it):

  meta["appear"]   Appearance: more fills / outlines, under or over the object's own ones
                   [{"kind": "fill"|"stroke", "color": "#rrggbb", "width": px, "opacity": 0..1, "pos": "below"|"above"}]
  meta["wprofile"] Width tool: a variable outline width  [[t 0..1, factor], ...]
  meta["brush"]    Art / scatter brush on the outline  (see BRUSHES)

and a gradient-mesh fill: fill = {"type": "mesh", "grid": [[colours of row 0], [row 1], ...], "c1": average}.

parts(it) returns what is drawn, in the item's own coordinates: [(QPainterPath, QBrush or None, QPen or None)].
The drawing, the SVG and the EPS export all use it."""
import json
import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainterPath, QPainterPathStroker, QPen, QTransform

PROFILES = {
    "Uniform": [[0, 1], [1, 1]],
    "Taper both ends": [[0, 0.08], [0.5, 1.0], [1, 0.08]],
    "Taper start": [[0, 0.05], [1, 1.0]],
    "Taper end": [[0, 1.0], [1, 0.05]],
    "Bulge": [[0, 0.35], [0.5, 1.6], [1, 0.35]],
    "Pinch": [[0, 1.4], [0.5, 0.3], [1, 1.4]],
    "Brush stroke": [[0, 0.1], [0.15, 1.1], [0.7, 0.9], [1, 0.05]],
}


def special(it):
    m = getattr(it, "meta", None) or {}
    return bool(m.get("appear") or m.get("wprofile") or m.get("brush"))


# ------------------------------------------------------------------ helpers
def _pen(color, width, join="round", cap="round", opacity=1.0):
    from .model import CAPS, JOINS
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, opacity)) * c.alphaF())
    p = QPen(c, max(0.01, width))
    p.setJoinStyle(JOINS.get(join, Qt.RoundJoin))
    p.setCapStyle(CAPS.get(cap, Qt.RoundCap))
    return p


def _solid(color, opacity=1.0):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, opacity)) * c.alphaF())
    return QBrush(c)


def subpaths(path):
    from .nodes import path_from_subs, subs_from_path
    out = []
    for sb in subs_from_path(path):
        out.append((path_from_subs([sb]), sb.closed))
    return out


def _profile_at(prof, t):
    prof = sorted(prof, key=lambda p: p[0])
    if t <= prof[0][0]:
        return prof[0][1]
    for (t0, w0), (t1, w1) in zip(prof, prof[1:]):
        if t0 <= t <= t1:
            k = (t - t0) / (t1 - t0) if t1 > t0 else 0
            k = k * k * (3 - 2 * k)                       # smooth between the points
            return w0 + (w1 - w0) * k
    return prof[-1][1]


def _samples(path, step):
    """points along one sub-path: [(point, angle in degrees, t 0..1)]"""
    L = path.length()
    if L <= 0:
        return []
    n = max(8, min(1200, int(L / max(0.25, step))))
    out = []
    for i in range(n + 1):
        t = i / n
        pc = path.percentAtLength(t * L)
        out.append((path.pointAtPercent(pc), path.angleAtPercent(pc), t))
    return out


def variable_outline(path, prof, width):
    """the Width tool's outline: a filled shape around the line, as wide as the profile says"""
    res = QPainterPath()
    res.setFillRule(Qt.WindingFill)
    for sp, closed in subpaths(path):
        pts = _samples(sp, 1.5)
        if len(pts) < 2:
            continue
        left, right = [], []
        for p, ang, t in pts:
            a = math.radians(ang)
            nx, ny = -math.sin(a), -math.cos(a)            # Qt's angle: counter-clockwise, y down
            h = width * _profile_at(prof, t) / 2
            left.append(QPointF(p.x() + nx * h, p.y() + ny * h))
            right.append(QPointF(p.x() - nx * h, p.y() - ny * h))
        if closed:
            for ring in (left, right):
                q = QPainterPath(ring[0])
                for pt in ring[1:]:
                    q.lineTo(pt)
                q.closeSubpath()
                res.addPath(q)
            res.setFillRule(Qt.OddEvenFill)
        else:
            q = QPainterPath(left[0])
            for pt in left[1:] + right[::-1]:
                q.lineTo(pt)
            q.closeSubpath()
            res.addPath(q)
    return res


# ------------------------------------------------------------------ brushes
BUILTIN_BRUSHES = [
    {"name": "Ink taper", "kind": "art", "tint": True, "w": 100, "h": 10,
     "parts": [{"d": "M0 0 C30 -5 70 -5 100 0 C70 5 30 5 0 0 Z", "fill": "#000000"}]},
    {"name": "Arrow", "kind": "art", "tint": True, "w": 100, "h": 14,
     "parts": [{"d": "M0 -1.5 L84 -1.5 L84 -7 L100 0 L84 7 L84 1.5 L0 1.5 Z", "fill": "#000000"}]},
    {"name": "Ribbon", "kind": "art", "tint": False, "w": 100, "h": 12,
     "parts": [{"d": "M0 -6 L100 -6 L100 0 L0 0 Z", "fill": "#FFB347"}, {"d": "M0 0 L100 0 L100 6 L0 6 Z", "fill": "#E8577E"}]},
    {"name": "Dots", "kind": "scatter", "tint": True, "w": 10, "h": 10, "spacing": 160, "rotate": False,
     "parts": [{"d": "M5 0 A5 5 0 1 0 -5 0 A5 5 0 1 0 5 0 Z", "fill": "#000000"}]},
    {"name": "Stars", "kind": "scatter", "tint": True, "w": 10, "h": 10, "spacing": 150, "rotate": True,
     "parts": [{"d": "M0 -5 L1.2 -1.6 L4.8 -1.5 L1.9 0.6 L2.9 4 L0 2 L-2.9 4 L-1.9 0.6 L-4.8 -1.5 L-1.2 -1.6 Z", "fill": "#000000"}]},
    {"name": "Hearts", "kind": "scatter", "tint": True, "w": 10, "h": 10, "spacing": 170, "rotate": True,
     "parts": [{"d": "M0 4 C-6 0 -5 -5 -2.5 -5 C-1 -5 0 -4 0 -3 C0 -4 1 -5 2.5 -5 C5 -5 6 0 0 4 Z", "fill": "#000000"}]},
]


def _brush_file():
    base = os.path.join(os.path.expanduser("~"), ".config", "digonto")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "vector-brushes.json")


def load_brushes():
    try:
        with open(_brush_file(), encoding="utf-8") as f:
            own = json.load(f)
    except (OSError, ValueError):
        own = []
    return [dict(b, builtin=True) for b in BUILTIN_BRUSHES] + own


def save_own_brushes(lst):
    with open(_brush_file(), "w", encoding="utf-8") as f:
        json.dump([b for b in lst if not b.get("builtin")], f)


def _svgd_to_path(d):
    from .svgio import parse_path as parse_d
    return parse_d(d)


def brush_from_items(items, kind, name):
    """the selected artwork becomes a brush: art = laid along the line, scatter = copies along it"""
    from .model import leaves_of
    from .svgio import _closed_d as path_d
    r = QRectF()
    leaves = []
    for it in items:
        for lf in leaves_of(it):
            leaves.append(lf)
            r = r.united(lf.sceneTransform().map(lf.path()).boundingRect())
    if r.isNull():
        return None
    if kind == "art":                                  # x 0 .. w along the line, y centred on the line
        t = QTransform().translate(-r.left(), -r.center().y())
    else:
        t = QTransform().translate(-r.center().x(), -r.center().y())
    parts = []
    for lf in leaves:
        p = t.map(lf.sceneTransform().map(lf.path()))
        fill = lf.fill["c1"] if lf.fill["type"] != "none" else None
        st = lf.stroke["color"] if lf.stroke["width"] > 0 and lf.stroke["color"] not in (None, "none") else None
        parts.append({"d": path_d(p), "fill": fill, "stroke": st, "sw": lf.stroke["width"] if st else 0})
    b = {"name": name, "kind": kind, "tint": False, "w": max(1.0, r.width()), "h": max(1.0, r.height()), "parts": parts}
    if kind == "scatter":
        b.update(spacing=130, rotate=True)
    return b


def _dense_polys(path, maxlen):
    """artwork outlines as many short straight pieces (so they bend nicely along a curve)"""
    out = []
    for poly in path.toSubpathPolygons():
        pts = [poly[i] for i in range(poly.size())]
        dense = []
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(b.x() - a.x(), b.y() - a.y()) / maxlen))
            for k in range(n):
                dense.append(QPointF(a.x() + (b.x() - a.x()) * k / n, a.y() + (b.y() - a.y()) * k / n))
        if pts:
            dense.append(pts[-1])
        out.append(dense)
    return out


def brush_parts(it, b):
    """what a brush draws along the object's outline"""
    width = max(0.5, it.stroke["width"]) if it.stroke["color"] not in (None, "none") else 1.0
    size = float(b.get("size", 100)) / 100.0
    tint = it.stroke["color"] if b.get("tint") and it.stroke["color"] not in (None, "none") else None
    H = width * 4 * size                                 # the brush is 4 × the outline width high
    sc = H / max(1e-6, float(b["h"]))
    arts = []
    for pr in b["parts"]:
        arts.append((_svgd_to_path(pr["d"]), tint or pr.get("fill"), (tint or pr.get("stroke")) if pr.get("stroke") else None, pr.get("sw", 0)))
    out = []
    for sp, closed in subpaths(it.path()):
        L = sp.length()
        if L <= 0:
            continue
        if b["kind"] == "art":
            for ap, fill, st, sw in arts:
                res = QPainterPath()
                for poly in _dense_polys(ap, max(0.5, float(b["w"]) / 80)):
                    q = None
                    for pt in poly:
                        u = max(0.0, min(1.0, pt.x() / float(b["w"])))
                        pc = sp.percentAtLength(u * L)
                        base = sp.pointAtPercent(pc)
                        a = math.radians(sp.angleAtPercent(pc))
                        nx, ny = -math.sin(a), -math.cos(a)
                        y = -pt.y() * sc
                        m = QPointF(base.x() + nx * y, base.y() + ny * y)
                        if q is None:
                            q = QPainterPath(m)
                        else:
                            q.lineTo(m)
                    if q is not None:
                        q.closeSubpath()
                        res.addPath(q)
                out.append((res, _solid(fill) if fill else None, _pen(st, sw * sc) if st else None))
        else:
            step = max(1.0, float(b["w"]) * sc * float(b.get("spacing", 130)) / 100.0)
            n = max(1, int(L / step))
            for k in range(n):
                s = (k + 0.5) * L / n
                pc = sp.percentAtLength(s)
                c = sp.pointAtPercent(pc)
                t = QTransform().translate(c.x(), c.y())
                if b.get("rotate", True):
                    t.rotate(-sp.angleAtPercent(pc))
                t.scale(sc, sc)
                for ap, fill, st, sw in arts:
                    out.append((t.map(ap), _solid(fill) if fill else None, _pen(st, sw * sc) if st else None))
    return out


# ------------------------------------------------------------------ gradient mesh fill
def mesh_image(grid, w=96, h=96):
    rows, cols = len(grid), len(grid[0])
    small = QImage(cols, rows, QImage.Format_ARGB32)
    for r in range(rows):
        for c in range(cols):
            small.setPixelColor(c, r, QColor(grid[r][c]))
    # bilinear between the colour points (each point = a corner of the mesh), done by hand for clean edges
    img = QImage(w, h, QImage.Format_ARGB32)
    for y in range(h):
        fy = y / (h - 1) * (rows - 1)
        r0 = min(int(fy), rows - 2) if rows > 1 else 0
        ky = fy - r0 if rows > 1 else 0
        for x in range(w):
            fx = x / (w - 1) * (cols - 1)
            c0 = min(int(fx), cols - 2) if cols > 1 else 0
            kx = fx - c0 if cols > 1 else 0
            a = small.pixelColor(c0, r0)
            b = small.pixelColor(min(c0 + 1, cols - 1), r0)
            cc = small.pixelColor(c0, min(r0 + 1, rows - 1))
            d = small.pixelColor(min(c0 + 1, cols - 1), min(r0 + 1, rows - 1))
            mix = [(a.redF(), b.redF(), cc.redF(), d.redF()), (a.greenF(), b.greenF(), cc.greenF(), d.greenF()),
                   (a.blueF(), b.blueF(), cc.blueF(), d.blueF())]
            v = [(p * (1 - kx) + q * kx) * (1 - ky) + (s * (1 - kx) + t * kx) * ky for p, q, s, t in mix]
            img.setPixelColor(x, y, QColor.fromRgbF(*v))
    return img


def mesh_brush(fill, rect):
    img = mesh_image(fill["grid"])
    br = QBrush(img)
    if rect.width() > 0 and rect.height() > 0:
        br.setTransform(QTransform().translate(rect.left(), rect.top()).scale(rect.width() / img.width(), rect.height() / img.height()))
    return br


def mesh_average(grid):
    cs = [QColor(c) for row in grid for c in row]
    n = len(cs) or 1
    return QColor.fromRgbF(sum(c.redF() for c in cs) / n, sum(c.greenF() for c in cs) / n, sum(c.blueF() for c in cs) / n).name()


# ------------------------------------------------------------------ everything an object draws
def parts(it):
    m = it.meta or {}
    path = it.path()
    out = []
    ap = m.get("appear") or []

    def extra(e):
        if e.get("kind") == "fill":
            out.append((path, _solid(e.get("color", "#000000"), e.get("opacity", 1.0)), None))
        else:
            out.append((path, None, _pen(e.get("color", "#000000"), float(e.get("width", 2)), "round", "round", e.get("opacity", 1.0))))
    for e in ap:
        if e.get("pos", "below") == "below":
            extra(e)
    if it.brush().style() != Qt.NoBrush:
        out.append((path, it.brush(), None))
    s = it.stroke
    has_stroke = s["width"] > 0 and s["color"] not in (None, "none")
    if m.get("brush"):
        out += brush_parts(it, m["brush"])
    elif m.get("wprofile") and has_stroke:
        out.append((variable_outline(path, m["wprofile"], s["width"]), QBrush(QColor(s["color"])), None))
    elif has_stroke:
        out.append((path, None, it.pen()))
    for e in ap:
        if e.get("pos", "below") == "above":
            extra(e)
    return out


def bounds(it):
    return parts_bounds(parts(it))


def parts_bounds(pc):
    r = QRectF()
    for p, _b, pen in pc:
        br = p.boundingRect()
        if pen is not None:
            w = pen.widthF() / 2 + 1
            br = br.adjusted(-w, -w, w, w)
        r = r.united(br)
    return r


def export_parts(it):
    """for SVG / EPS: [(path in item coordinates, fill colour or None, (stroke colour, width, join, cap) or None, opacity)]
    the object's own fill (with gradients) is marked 'base'"""
    out = []
    for p, br, pen in parts(it):
        fill = None
        if br is not None:
            fill = "base" if br is it.brush() or (br.style() not in (Qt.SolidPattern,) and br.style() != Qt.NoBrush) else br.color().name()
            if fill != "base" and p is it.path():
                fill = br.color().name()
        st = None
        op = 1.0
        if br is not None and br.style() == Qt.SolidPattern:
            op = br.color().alphaF()
        if pen is not None and pen.style() != Qt.NoPen:
            st = (pen.color().name(), pen.widthF(), {Qt.RoundJoin: "round", Qt.BevelJoin: "bevel"}.get(pen.joinStyle(), "miter"),
                  {Qt.RoundCap: "round", Qt.SquareCap: "square"}.get(pen.capStyle(), "flat"))
            op = pen.color().alphaF()
        out.append((p, fill, st, op))
    return out
