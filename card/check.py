"""Overlap check of a rendered card (ported from the approved mockup): well-formed XML, no tree bbox
touches text (12 vb clearance) or chart marks, no two text bboxes overlap within a layout, every text
bbox lies inside the card, and the dial centre text keeps 10 vb from the visible ray starts."""
import re
import xml.etree.ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
SIZE = {"h1": 26, "tag": 16, "q": 15, "h2": 17, "lg": 15, "s": 14, "dc": 15, "big": 28, "sup": 14, "mid": 22,
        "nh1": 40, "nbig": 40, "nsup": 24, "nmid": 36, "nh2": 30, "nlg": 28, "ns": 28}


def size_of(el, default=None):
    return next((SIZE[c] for c in (el.get("class") or "").split() if c in SIZE), default)


def tw(s, size):
    """Same estimate as the renderer: 0.68 em per capital, digit or wide sign, 0.55 em otherwise."""
    return sum(.68 if c.isupper() or c.isdigit() or c in "%&\u2013\u2014" else .55 for c in s) * size


def text_box(t):
    """Box of a text element; each tspan adds its own width (own size, dx) and moves the baseline by dy."""
    size = size_of(t)
    segs = [(t.text or "", size, 0, 0)]
    for sp in t.findall(NS + "tspan"):
        segs.append((sp.text or "", size_of(sp, size), float(sp.get("dx", 0)), float(sp.get("dy", 0))))
        segs.append((sp.tail or "", size, 0, 0))
    w, dy, top, bot = 0, 0, 0, 0
    for s, sz, ddx, ddy in segs:
        dy += ddy
        w += ddx + tw(s, sz)
        if s:
            top, bot = min(top, dy - sz * 0.8), max(bot, dy + sz * 0.25)
    s = "".join(t.itertext())
    x, y = float(t.get("x")), float(t.get("y"))
    x0 = {"middle": x - w / 2, "end": x - w}.get(t.get("text-anchor"), x)
    if t.get("dominant-baseline") == "middle":
        y += size * 0.35
    return (x0, y + top, x0 + w, y + bot), s


def nums(d):
    v = [float(n) for n in re.findall(r"-?\d+\.?\d*", d)]
    return v[0::2], v[1::2]


def gap(a, b):
    """Distance between boxes (0 if they intersect)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0)
    dy = max(b[1] - a[3], a[1] - b[3], 0)
    return (dx * dx + dy * dy) ** .5


def check(svg):
    """Returns the problems as (message, texts involved); empty list = OK. Raises ParseError on bad XML."""
    root = ET.fromstring(svg)
    CW, CH = float(root.get("width")), float(root.get("height"))
    fail = []
    for g in root.findall(NS + "g"):
        cls = g.get("class")
        if cls not in ("wide", "narrow") or g.get("mask"):
            continue
        treeboxes, texts, marks, rays, centred = [], [], [], [], []
        for el in g.iter():
            tag = el.tag[len(NS):]
            if tag == "g" and el.get("stroke-width") == "1.3":
                for p in el.findall(NS + "path"):
                    xs, ys = nums(p.get("d"))
                    treeboxes.append((min(xs), min(ys), max(xs), max(ys)))
            elif tag == "text":
                texts.append(text_box(el))
                if el.get("text-anchor") == "middle" and not el.get("dominant-baseline"):
                    centred.append((float(el.get("x")), texts[-1]))
            elif tag == "rect" and el.get("fill") != None and el.get("height"):
                x, y = float(el.get("x", 0)), float(el.get("y", 0))
                marks.append((x, y, x + float(el.get("width")), y + float(el.get("height"))))
            elif tag == "line":
                sw = float(el.get("stroke-width", 1)) / 2
                x1, y1, x2, y2 = (float(el.get(k)) for k in ("x1", "y1", "x2", "y2"))
                marks.append((min(x1, x2) - sw, min(y1, y2) - sw, max(x1, x2) + sw, max(y1, y2) + sw))
                if el.get("class") == "ray":
                    rays.append((x1, y1, sw))
        for tb in treeboxes:
            for bx, s in texts:
                if gap(tb, bx) < 12:
                    fail.append((f"{cls}: tree within 12 vb of text '{s}'", [s]))
            for m in marks:
                if gap(tb, m) <= 0:
                    fail.append((f"{cls}: tree overlaps mark {tuple(round(v) for v in m)}", []))
        for i, (bx, s) in enumerate(texts):
            if bx[0] < 0 or bx[1] < 0 or bx[2] > CW or bx[3] > CH:
                fail.append((f"{cls}: text '{s}' outside the card {CW:g}x{CH:g}", [s]))
            for bx2, s2 in texts[i + 1:]:
                if min(bx[2], bx2[2]) > max(bx[0], bx2[0]) and min(bx[3], bx2[3]) > max(bx[1], bx2[1]):
                    fail.append((f"{cls}: text '{s}' overlaps text '{s2}'", [s, s2]))
        # dial centre: rays are drawn hour 0..23, hour 0 points up, hour 12 down; round caps start r0 - width/2
        (cx, top, sw), (_, bottom, _) = rays[0], rays[12]
        cy, r_vis = (top + bottom) / 2, (bottom - top) / 2 - sw
        clear = min(r_vis - ((bx[0 if abs(bx[0] - cx) > abs(bx[2] - cx) else 2] - cx) ** 2 +
                             (max(abs(bx[1] - cy), abs(bx[3] - cy))) ** 2) ** .5
                    for x, (bx, _) in centred if abs(x - cx) < .5)
        if clear < 10:
            fail.append((f"{cls}: dial centre text only {clear:.1f} vb from the ray starts (need 10)", []))
    return fail
