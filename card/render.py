"""Renderer for the personal stats card (ported from the approved mockup)."""
import math
from xml.sax.saxutils import escape

from card.stats import peak_start

BG, MOON, TEXT, MUTED, DIM, LAV = "#161B3A", "#FFD27A", "#ECEAF6", "#9AA0C8", "#3A4276", "#C9C3F0"
M1, M2, M3 = "#1C2349", "#21294F", "#262E58"   # mountain fills: back, middle, front
W, H = 900, 674                   # 674: two-line project rows, footnote under the year labels
X, BW, GAP = 410, 50, 16          # right column grid: 7 columns
FULL = 7 * BW + 6 * GAP
CX, CY = 190, 320                 # wide dial centre
NCX, NCY = 235, 345               # narrow dial centre


def pct(part, whole):
    return round(100 * part / whole)


def num(n):
    return f"{n:,}"


def hour12(h):
    return str(h % 12 or 12), "AM" if h < 12 else "PM"


def tw(s, size):
    """Estimated text width: 0.68 em per capital, digit or wide sign, 0.55 em per other glyph."""
    return sum(.68 if c.isupper() or c.isdigit() or c in "%&\u2013\u2014" else .55 for c in s) * size


def smooth(pts):
    """Catmull-Rom through pts -> cubic Bezier path data."""
    p = [pts[0]] + pts + [pts[-1]]
    out = [f"M{p[1][0]:.1f} {p[1][1]:.1f}"]
    for i in range(1, len(p) - 2):
        x0, y0 = p[i - 1]; x1, y1 = p[i]; x2, y2 = p[i + 1]; x3, y3 = p[i + 2]
        out.append(f"C{x1 + (x2 - x0) / 6:.1f} {y1 + (y2 - y0) / 6:.1f} "
                   f"{x2 - (x3 - x1) / 6:.1f} {y2 - (y3 - y1) / 6:.1f} {x2:.1f} {y2:.1f}")
    return "".join(out)


def data_ridge(values, base, amp, floor=6, slope=1.25, sample=5):
    """Mountain range where every month is one peak: height = value (sqrt scale), equal slopes,
    neighbouring peaks overlap (max). Left = oldest."""
    vmax = max(values) or 1
    n = len(values)
    step = (W - 48) / (n - 1)
    peaks = [(24 + i * step, floor + amp * math.sqrt(v / vmax)) for i, v in enumerate(values)]
    pts = []
    x = -30.0
    while x <= W + 30:
        h = max(max(ph - slope * abs(x - px), 0) for px, ph in peaks)
        pts.append((x, base - max(h, floor)))
        x += sample
    # put exact summits in so peaks stay sharp
    for px, ph in peaks:  # only summits that are not hidden behind a taller neighbour
        if -30 <= px <= W + 30 and ph >= max(qh - slope * abs(px - qx) for qx, qh in peaks):
            pts.append((px, base - ph))
    return sorted(pts)


def ground(pts, x):
    """Ridge height at x (linear between ridge points)."""
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        if xa <= x <= xb:
            return ya + (yb - ya) * (x - xa) / ((xb - xa) or 1)
    return pts[-1][1]


def trees(pts, x0, x1, heights):
    """Small pines spread evenly over x0..x1, standing on the ridge pts."""
    slot = (x1 - x0) / len(heights)
    out = []
    for i, h in enumerate(heights):
        x = x0 + slot * (i + .5)
        g = ground(pts, x) + 3
        out.append(f'<path d="M{x:.1f} {g - h:.1f}L{x - .32 * h:.1f} {g - .35 * h:.1f}L{x - .14 * h:.1f} {g - .38 * h:.1f}'
                   f'L{x - .4 * h:.1f} {g:.1f}L{x + .4 * h:.1f} {g:.1f}L{x + .14 * h:.1f} {g - .38 * h:.1f}'
                   f'L{x + .32 * h:.1f} {g - .35 * h:.1f}Z"/>')
    return (f'<g fill="{M3}" stroke="{LAV}" stroke-opacity=".3" stroke-width="1.3" stroke-linejoin="round">'
            + "".join(out) + '</g>')


def knock_mask(mid, shapes):
    """White card with feathered black holes: circles (cx, cy, r) and rects (x0, y0, x1, y1)."""
    holes = "".join(f'<circle cx="{s[0]}" cy="{s[1]}" r="{s[2]}"/>' if len(s) == 3 else
                    f'<rect x="{s[0]:.0f}" y="{s[1]:.0f}" width="{s[2] - s[0]:.0f}" height="{s[3] - s[1]:.0f}" rx="10"/>'
                    for s in shapes)
    return (f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">'
            f'<rect width="{W}" height="{H}" fill="#fff"/><g fill="#000" filter="url(#feather)">{holes}</g></mask>')


def landscape(layers, knock_wide, knock_narrow):
    """Night landscape print: back = last month, middle = last week, front = last day.
    Fills are continuous; ridge outlines are knocked out under the content of each layout."""
    o = [f'<defs><clipPath id="card"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
         f'<filter id="feather" filterUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">'
         f'<feGaussianBlur stdDeviation="6"/></filter>'
         + knock_mask("knock", knock_wide) + knock_mask("knockn", knock_narrow) + '</defs>',
         '<g clip-path="url(#card)">']
    for pts, fill in zip(layers, (M1, M2, M3)):
        o.append(f'<path d="{smooth(pts)}L{W + 40} {H + 40}L-40 {H + 40}Z" fill="{fill}"/>')
    for cls, mid in (("wide", "knock"), ("narrow", "knockn")):
        o.append(f'<g class="{cls}" mask="url(#{mid})" fill="none" stroke="{LAV}" stroke-opacity=".3" '
                 f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">')
        o.extend(f'<path d="{smooth(pts)}"/>' for pts in layers)
        o.append('</g>')
    o.append('</g>')
    return "".join(o)


def dial(d, cx, cy, r0, rmax, rw, rn, aw, aop, start, span, window):
    """24h dial: one ray per hour, length = commits in that hour, plus the peak-window arc."""
    hmax = max(d["hours"].values())

    def polar(h, r):
        ang = math.radians(h * 15 - 90)
        return cx + r * math.cos(ang), cy + r * math.sin(ang)

    x1, y1 = polar(start - 0.4, rn); x2, y2 = polar(start + span - 0.6, rn)
    o = [f'<path d="M{x1:.1f} {y1:.1f} A{rn} {rn} 0 0 1 {x2:.1f} {y2:.1f}" fill="none" stroke="{MOON}" '
         f'stroke-opacity="{aop}" stroke-width="{aw}" stroke-linecap="round"/>']
    for h in range(24):
        v = d["hours"].get(h, 0)
        L = 5 + (rmax - r0 - 5) * v / hmax
        xa, ya = polar(h, r0); xb, yb = polar(h, r0 + L)
        if h in window:
            col, op = MOON, 1
        elif v:
            col, op = LAV, 0.55 + 0.40 * v / hmax
        else:
            col, op = DIM, 1
        o.append(f'<line class="ray" style="animation-delay:{h * 25}ms" x1="{xa:.1f}" y1="{ya:.1f}" x2="{xb:.1f}" y2="{yb:.1f}" '
                 f'stroke="{col}" stroke-opacity="{op:.2f}" stroke-width="{rw}" stroke-linecap="round"/>')
    return o, polar


def stack_bar(sides, st, x, y, width, height, cid):
    """Backend/frontend bar: rounded ends, 3 vb gap of background between the segments."""
    o = [f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{height / 2:g}"/></clipPath>'
         f'<g clip-path="url(#{cid})">']
    xx = x
    for i, (_, v, col) in enumerate(sides):
        ww = width * v["commits"] / st
        o.append(f'<rect x="{xx + 3 * i:.1f}" y="{y}" width="{ww + .5:.1f}" height="{height}" fill="{col}"/>')
        xx += ww
    o.append('</g>')
    return o


def render(d):
    o = []
    a = o.append
    total = sum(d["hours"].values())
    span = 4
    start = peak_start(d["hours"], span)
    window = {(start + i) % 24 for i in range(span)}
    end = (start + span) % 24
    in_window = sum(d["hours"].get(h, 0) for h in window)
    wk = dict(d["weekdays"])
    weekend = wk["Sa"] + wk["Su"]
    wmax = max(v for _, v in d["weekdays"])
    sides = [("Game & backend", d["stack"]["Game & backend"], "#8FB8FF"), ("Frontend", d["stack"]["Frontend"], "#FF9F5A")]
    st = sum(v["commits"] for _, v, _ in sides)
    ysum = sum(v for _, v in d["years"])
    bars = d["years"][-7:]                      # at most 7 year bars; totals cover all years
    ymax = max(v for _, v in bars) or 1         # all shown years 0: no division by zero
    layers = [data_ridge(d["last_month"], 372, 236, floor=24),
              data_ridge(d["last_week"], 480, 170, floor=18),
              data_ridge(d["last_day"], H, 70, floor=12)]
    front = layers[2]

    (n1, s1), (n2, s2) = hour12(start), hour12(end)
    peak = f"{n1}{s1}\u2013{n2}{s2}"
    share = f"{pct(in_window, total)}%"
    domain = d["domain"]
    discord = f"Discord: {d['discord']}" if d["discord"] else ""
    foot1 = f"{num(ysum)} contributions"
    note = f" since {d['years'][0][0]}, private repos included, {d['years'][-1][0]} to date"
    nfoot = f"{foot1} since {d['years'][0][0]}"
    note_x0 = W - 40 - tw(foot1 + note, 14)     # start of the footnote
    stack_desc = ", ".join(f"{n.lower()} {pct(v['commits'], st)}%" for n, v, _ in sides)
    year_x0 = X if len(bars) == 7 else X + BW + GAP  # first year bar
    year_x1 = X + 6 * (BW + GAP) + BW           # end of the last year bar
    login_end = 40 + tw(d["login"], 26) + 10 + tw(domain, 16)
    knock_wide = [(CX, CY, 156),
                  (32, 30, max(login_end, 40 + tw(d["tagline"], 16)) + 8, 98),  # header
                  (402, 124, 864, 262), (402, 276, 864, 378), (402, 378, 864, 540),  # right column
                  (year_x0 - 8, 556, year_x1 + 8, 642),                         # year bars
                  (note_x0 - 8, 640, W - 32, 666)]                              # footnote
    if discord:
        knock_wide.append((W - 48 - tw(discord, 15), 30, W - 32, 72))
    names = [name for name, _ in d["projects"]]
    knock_narrow = [(NCX, NCY, 220),
                    (32, 34, 40 + max(tw(d["login"], 40), tw(d["tagline"], 28)) + 8, 122),
                    (472, 118, 878, 262), (472, 282, 878, 400),
                    (472, 414, 480 + max(tw(n, 28) for n in names) + 8, 541),
                    (32, 570, 40 + tw(nfoot, 28) + 8, 612)]

    def clock(x, y, cls, sup, rise):
        """Peak window with AM/PM as a small raised suffix (dy, not baseline-shift: safer in <img>)."""
        return (f'<text x="{x}" y="{y}" class="{cls} n" text-anchor="middle">{n1}<tspan class="{sup}" dy="-{rise}">{s1}</tspan>'
                f'<tspan dy="{rise}">\u2013{n2}</tspan><tspan class="{sup}" dy="-{rise}">{s2}</tspan></text>')

    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d">')
    a(f'<title id="t">{escape(d["login"])}: GitHub stats</title>')
    a(f'<desc id="d">{escape(d["login"])} {escape(domain)}. Peak window {peak}: {share} of commits. '
      f'{pct(weekend, total)}% on weekends. By commits: {escape(stack_desc)}. '
      f'Projects: {escape(", ".join(names))}. {num(ysum)} contributions since {d["years"][0][0]}, '
      f'private repos included, {d["years"][-1][0]} to date.</desc>')
    a("""<style>
text{font-family:"Segoe UI Variable Text","Segoe UI",-apple-system,BlinkMacSystemFont,"Helvetica Neue",Arial,sans-serif;fill:%(t)s}
.m{fill:%(m)s}.h1{font-size:26px;font-weight:700}.tag{font-size:16px;font-weight:500}.q{font-size:15px;font-style:italic}
.h2{font-size:17px;font-weight:600}.lg{font-size:15px;font-weight:600}.s{font-size:14px}.dc{font-size:15px}
.big{font-size:28px;font-weight:700;fill:%(o)s}.sup{font-size:14px;font-weight:600}.mid{font-size:22px;font-weight:700}
.n{font-variant-numeric:tabular-nums}
.nh1{font-size:40px;font-weight:700}.nbig{font-size:40px;font-weight:700;fill:%(o)s}.nsup{font-size:24px;font-weight:600}
.nmid{font-size:36px;font-weight:700}.nh2{font-size:30px;font-weight:600}.nlg{font-size:28px;font-weight:600}.ns{font-size:28px}
.narrow{display:none}
@media (max-width:620px){.wide{display:none}.narrow{display:inline}}
.ray{transform-box:view-box;transform-origin:%(cx)spx %(cy)spx;animation:grow .9s cubic-bezier(.2,.7,.2,1) both}
.narrow .ray{transform-origin:%(ncx)spx %(ncy)spx}
@keyframes grow{from{transform:scale(.6);opacity:0}to{transform:scale(1);opacity:1}}
@media (prefers-reduced-motion:reduce){.ray{animation:none}}
</style>""" % {"t": TEXT, "m": MUTED, "o": MOON, "cx": CX, "cy": CY, "ncx": NCX, "ncy": NCY})
    a(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="{BG}" stroke="#2A3160" stroke-width="1"/>')
    a(landscape(layers, knock_wide, knock_narrow))

    # ===== wide layout =====
    a('<g class="wide">')
    a(trees(front, 40, note_x0 - 30, [22, 30, 18, 26, 16, 24]))      # free footer area left of the year bars
    a(f'<text x="40" y="60" class="h1">{escape(d["login"])}<tspan dx="10" class="tag m">{escape(domain)}</tspan></text>')
    if discord:
        a(f'<text x="{W - 40}" y="60" class="dc m" text-anchor="end">{escape(discord)}</text>')
    a(f'<text x="40" y="88" class="tag">{escape(d["tagline"])}</text>')

    rays, polar = dial(d, CX, CY, 82, 132, 9, 144, 3, .75, start, span, window)
    o.extend(rays)
    for h in (0, 12):
        tx, ty = polar(h, 82 - 15)
        a(f'<text x="{tx:.1f}" y="{ty:.1f}" class="s m n" text-anchor="middle" dominant-baseline="middle">{h}</text>')
    a(clock(CX, CY - 12, "big", "sup", 10))
    a(f'<text x="{CX}" y="{CY + 14}" class="mid n" text-anchor="middle">{share}</text>')
    a(f'<text x="{CX}" y="{CY + 34}" class="s m" text-anchor="middle">of commits</text>')

    # --- weekdays
    a(f'<text x="{X}" y="146" class="h2">{pct(weekend, total)}% of my work happens on weekends</text>')
    base, bh = 232, 66
    for i, (lab, v) in enumerate(d["weekdays"]):
        x = X + i * (BW + GAP)
        h = max(4, bh * v / wmax)
        wkend = lab in ("Sa", "Su")
        a(f'<rect x="{x}" y="{base - h:.1f}" width="{BW}" height="{h:.1f}" rx="5" fill="{MOON if wkend else LAV}" '
          f'fill-opacity="{1 if wkend else .58}"/>')
        a(f'<text x="{x + BW / 2}" y="{base + 20}" class="s m" text-anchor="middle">{lab}</text>')

    # --- game & backend vs frontend, by commits
    wy = 298
    a(f'<text x="{X}" y="{wy}" class="h2">Game &amp; backend vs frontend</text>')
    a(f'<text x="{X + FULL}" y="{wy}" class="s m" text-anchor="end">by commits</text>')
    o.extend(stack_bar(sides, st, X, wy + 14, FULL, 16, "wc"))
    for i, (name, v, col) in enumerate(sides):
        lx = X + i * (FULL / 2)
        a(f'<circle cx="{lx + 5}" cy="{wy + 47.5}" r="5" fill="{col}"/>')
        a(f'<text x="{lx + 15}" y="{wy + 52}" class="lg n">{escape(name)} {pct(v["commits"], st)}%</text>')
        a(f'<text x="{lx + 15}" y="{wy + 72}" class="s m">{escape(", ".join(v["top"]))}</text>')

    # --- shipping new things: name, then what it does (one line is too wide for the column)
    ty0 = 404
    a(f'<text x="{X}" y="{ty0}" class="h2">Always shipping something new</text>')
    for i, (name, what) in enumerate(d["projects"]):
        y = ty0 + 28 + 40 * i
        a(f'<text x="{X}" y="{y}" class="lg">{escape(name)}</text>')
        a(f'<text x="{X}" y="{y + 18}" class="s m">{escape(what)}</text>')

    # --- footer: contributions per year, same column grid as weekdays
    a(f'<line x1="40" y1="548" x2="{W - 40}" y2="548" stroke="{DIM}"/>')
    a(f'<text x="{W - 40}" y="656" class="s m n" text-anchor="end">{foot1}{note}</text>')
    base, bh = 610, 46
    for i, (yr, v) in enumerate(bars):
        x = year_x0 + i * (BW + GAP)
        h = max(6, bh * v / ymax)
        a(f'<rect x="{x}" y="{base - h:.1f}" width="{BW}" height="{h:.1f}" rx="4" fill="{LAV}" '
          f'fill-opacity="{.55 + .45 * v / ymax:.2f}"/>')
        a(f'<text x="{x + BW / 2}" y="{base + 18}" class="s m n" text-anchor="middle">{yr}</text>')
    a('</g>')

    # ===== narrow layout (image rendered at most 620 px wide) =====
    a('<g class="narrow">')
    a(trees(front, 700, 880, [24, 30, 20, 28, 18]))                       # bottom right, no year bars here
    a(f'<text x="40" y="72" class="nh1">{escape(d["login"])}</text>')
    a(f'<text x="40" y="110" class="ns m">{escape(d["tagline"])}</text>')
    rays, _ = dial(d, NCX, NCY, 120, 195, 16, 209, 5, .8, start, span, window)
    o.extend(rays)
    a(clock(NCX, NCY - 17, "nbig", "nsup", 13))
    a(f'<text x="{NCX}" y="{NCY + 22}" class="nmid n" text-anchor="middle">{share}</text>')
    a(f'<text x="{NCX}" y="{NCY + 54}" class="ns m" text-anchor="middle">of commits</text>')

    nx, nw = 480, 390
    a(f'<text x="{nx}" y="150" class="nh2">{pct(weekend, total)}% on weekends</text>')
    for i, (lab, v) in enumerate(d["weekdays"]):
        h = max(4, 80 * v / wmax)
        wkend = lab in ("Sa", "Su")
        a(f'<rect x="{nx + i * 57}" y="{250 - h:.1f}" width="44" height="{h:.1f}" rx="5" fill="{MOON if wkend else LAV}" '
          f'fill-opacity="{1 if wkend else .58}"/>')
    (bn, bv, bcol), (fn, fv, fcol) = sides
    # both labels are too wide for one line at 28 vb: frontend goes under the bar; dots tie each to its colour
    a(f'<circle cx="{nx + 8}" cy="300" r="8" fill="{bcol}"/>')
    a(f'<text x="{nx + 24}" y="310" class="nlg n">{escape(bn)} {pct(bv["commits"], st)}%</text>')
    o.extend(stack_bar(sides, st, nx, 325, nw, 22, "wcn"))
    flab = f'{fn} {pct(fv["commits"], st)}%'
    a(f'<circle cx="{nx + nw - tw(flab, 28) - 16}" cy="380" r="8" fill="{fcol}"/>')
    a(f'<text x="{nx + nw}" y="390" class="nlg n" text-anchor="end">{escape(flab)}</text>')
    for i, name in enumerate(names):
        a(f'<text x="{nx}" y="{444 + 44 * i}" class="ns">{escape(name)}</text>')
    a(f'<text x="40" y="598" class="ns m n">{nfoot}</text>')
    a('</g>')
    a('</svg>')
    return "\n".join(o)

