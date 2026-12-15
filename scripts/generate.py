#!/usr/bin/env python3
"""Generate every animated SVG of this profile into assets/.

Nothing here is drawn by hand: the corridor is a small raycaster, the bars are a
real push_swap run, the philosophers follow a schedule where no fork is shared.
Each simulation is run once and baked into plain SVG + CSS keyframes, because a
GitHub README cannot run scripts. Text is converted to outlines, so no font is loaded.

    pip install fonttools brotli uharfbuzz
    SYNE=Syne.woff2 MONO=JetBrainsMono-Medium.ttf INTER=InterVariable.ttf \
        python scripts/generate.py
"""
import io
import math
import os
import random
import re
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parent.parent / "assets"

THEMES = {
    "dark": dict(bg="#080808", fg="#ffffff", mute="#9a9a9a", line="#3a3a3a", dim="#1d1d1d",
                 edge="#262626", walls=((20, 20, 20), (112, 112, 112)), paint="#c9c9c9"),
    "light": dict(bg="#f6f6f6", fg="#0a0a0a", mute="#5f5f5f", line="#bdbdbd", dim="#e4e4e4",
                  edge="#d9d9d9", walls=((236, 236, 236), (158, 158, 158)), paint="#5a5a5a"),
}


# ---------------------------------------------------------------- text as outlines

class Font:
    def __init__(self, path, **axes):
        tt = TTFont(os.path.expanduser(path))
        tt.flavor = None
        buf = io.BytesIO()
        tt.save(buf)
        self.font = hb.Font(hb.Face(buf.getvalue()))
        if axes:
            self.font.set_variations(axes)
        self.upem = self.font.face.upem

    def shape(self, text):
        """List of (path data in font units, x offset), and the total advance."""
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, {"liga": False, "calt": False})
        x, out = 0, []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append((self.outline(info.codepoint, x + pos.x_offset), x))
            x += pos.x_advance
        return out, x

    def outline(self, gid, dx):
        parts = []
        r = lambda *v: " ".join(str(round(n + (dx if i % 2 == 0 else 0))) for i, n in enumerate(v))
        funcs = hb.DrawFuncs()
        funcs.set_move_to_func(lambda x, y, _: parts.append("M" + r(x, y)))
        funcs.set_line_to_func(lambda x, y, _: parts.append("L" + r(x, y)))
        funcs.set_quadratic_to_func(lambda a, b, x, y, _: parts.append("Q" + r(a, b, x, y)))
        funcs.set_cubic_to_func(lambda a, b, c, d, x, y, _: parts.append("C" + r(a, b, c, d, x, y)))
        funcs.set_close_path_func(lambda _: parts.append("Z"))
        self.font.draw_glyph(gid, funcs)
        return "".join(parts)

    def width(self, text, size):
        return self.shape(text)[1] * size / self.upem

    def text(self, text, x, y, size, attrs="", anchor="start"):
        glyphs, adv = self.shape(text)
        s = size / self.upem
        x -= {"start": 0, "middle": adv * s / 2, "end": adv * s}[anchor]
        d = "".join(g for g, _ in glyphs)
        return f'<path transform="translate({n(x)} {n(y)}) scale({s:.5f} {-s:.5f})" d="{d}" {attrs}/>'


SYNE = Font(os.environ["SYNE"], wght=800)
MONO = Font(os.environ["MONO"])
INTER = Font(os.environ["INTER"], wght=450, opsz=14)


def n(v, digits=2):
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def keyframes(name, frames):
    """frames: list of (percent, css). Equal neighbours are dropped."""
    kept = [f for i, f in enumerate(frames)
            if i in (0, len(frames) - 1) or not (frames[i - 1][1] == f[1] == frames[i + 1][1])]
    return f"@keyframes {name}{{" + "".join(f"{n(p, 3)}%{{{css}}}" for p, css in kept) + "}"


def svg(name, theme, w, h, body, css, title, radius=22):
    t = THEMES[theme]
    (OUT / f"{name}-{theme}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">'
        f"<title>{title}</title><style>{css}"
        "@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>"
        f'<clipPath id="card"><rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="{radius}"/></clipPath>'
        f'<g clip-path="url(#card)"><rect width="{w}" height="{h}" fill="{t["bg"]}"/>{body}</g>'
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="{radius}" fill="none" stroke="{t["edge"]}"/>'
        "</svg>\n")


# ---------------------------------------------------------------- raycaster

MAP = [
    "####################",
    "#.....#......#.....#",
    "#.#.#....##....#.#.#",
    "#.....#......#.....#",
    "###.#####..#####.###",
    "#...#....#....#....#",
    "#.#...##.#.##...#..#",
    "#.....#.....#......#",
    "####################",
]
ROUTE = [(1.5, 2.4), (1.7, 1.5), (3.5, 1.5), (5.3, 1.6), (5.9, 2.4), (7.4, 2.5), (8.5, 1.6), (10.5, 1.5),
         (11.6, 2.4), (13.4, 2.5), (14.5, 1.7), (16.5, 1.5), (18.2, 1.7), (18.4, 3.2), (16.8, 3.6),
         (16.5, 5), (15.4, 5.7), (14, 6.5), (13.3, 5.7), (12, 5.5), (10.7, 5.6), (10.5, 6.6), (9.5, 7.5),
         (8.5, 6.7), (8.3, 5.6), (7, 5.5), (5.6, 5.6), (4.5, 6.5), (3.6, 5.7), (3.4, 4), (2.6, 3.5)]
SECONDS, FPS, FOV = 26, 15, math.radians(70)
FRAMES = SECONDS * FPS
SIGNS = {((19, 1), 0): "42", ((9, 2), 0): "1337", ((0, 3), 0): "1337", ((9, 5), 0): "42"}


def route():
    """Constant-speed closed Catmull-Rom loop: [(x, y, heading)] per frame."""
    pts, k = [], len(ROUTE)
    for i in range(k):
        p0, p1, p2, p3 = (ROUTE[(i + j) % k] for j in (-1, 0, 1, 2))
        for s in range(60):
            u = s / 60
            pts.append(tuple(0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u
                                    + (3 * b - a - 3 * c + d) * u ** 3)
                             for a, b, c, d in zip(p0, p1, p2, p3)))
    dist = [0]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        dist.append(dist[-1] + math.dist(a, b))
    path, j = [], 0
    for f in range(FRAMES):
        goal = dist[-1] * f / FRAMES
        while dist[j + 1] < goal:
            j += 1
        u = (goal - dist[j]) / (dist[j + 1] - dist[j])
        a, b = pts[j], pts[(j + 1) % len(pts)]
        path.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    look = 9  # look a little ahead, so turns are anticipated like a person would
    heads = [math.atan2(path[(f + look) % FRAMES][1] - path[f][1],
                        path[(f + look) % FRAMES][0] - path[f][0]) for f in range(FRAMES)]
    out = []
    for f, (x, y) in enumerate(path):
        win = [heads[(f + o) % FRAMES] for o in range(-5, 6)]
        out.append((x, y, math.atan2(sum(map(math.sin, win)), sum(map(math.cos, win)))))
    start = 50  # open on a long view: this is also the still frame for reduced motion
    return out[start:] + out[:start]


def cast(x, y, dx, dy):
    """DDA: (distance along the ray, cell hit, side, position along the wall)."""
    cx, cy = int(x), int(y)
    ddx, ddy = abs(1 / dx) if dx else 1e9, abs(1 / dy) if dy else 1e9
    sx, sy = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    tx = (cx + 1 - x if dx > 0 else x - cx) * ddx
    ty = (cy + 1 - y if dy > 0 else y - cy) * ddy
    while True:
        if tx < ty:
            t, side, tx, cx = tx, 0, tx + ddx, cx + sx
        else:
            t, side, ty, cy = ty, 1, ty + ddy, cy + sy
        if MAP[cy][cx] == "#":
            return t, (cx, cy), side, (y + t * dy if side == 0 else x + t * dx)


def spans(cam, width):
    """Visible wall faces, left to right: (face, x0, x1, dist0, dist1)."""
    x, y, a = cam
    plane = math.tan(FOV / 2)
    out = []
    for c in range(width + 1):
        k = (2 * c / width - 1) * plane
        dx, dy = math.cos(a) - math.sin(a) * k, math.sin(a) + math.cos(a) * k
        t, cell, side, u = cast(x, y, dx, dy)  # t is already the perpendicular distance
        if out and out[-1][0] == (cell, side):
            out[-1][2], out[-1][4] = c, t
        else:
            out.append([(cell, side), c, c, t, t])
    return out


def clip_x(poly, lo, hi):
    for limit, sign in ((lo, 1), (hi, -1)):
        res = []
        for p, q in zip(poly, poly[1:] + poly[:1]):
            a, b = sign * (p[0] - limit) >= 0, sign * (q[0] - limit) >= 0
            if a:
                res.append(p)
            if a != b:
                k = (limit - p[0]) / (q[0] - p[0])
                res.append((limit, p[1] + (q[1] - p[1]) * k))
        poly = res
        if not poly:
            break
    return poly


def sign_polys(text):
    """Polygons of a word, on the upper part of a unit square wall tile (u, v)."""
    glyphs, adv = SYNE.shape(text)
    s = 0.78 / adv
    polys = []
    for d, _ in glyphs:
        for contour in d.split("Z")[:-1]:
            poly, cur = [], None
            for seg in _segments(contour):
                op, v = seg
                if op in "ML":
                    cur = v[-1]
                    poly.append(cur)
                else:
                    ctrl = [cur] + v
                    for i in (1, 2, 3):
                        poly.append(_bezier(ctrl, i / 3))
                    cur = v[-1]
            polys.append([(0.11 + px * s, 0.3 - (py - 350) * s) for px, py in poly])
    return polys


def _segments(d):
    for op, nums in re.findall(r"([MLQC])([^MLQC]+)", d):
        v = [float(i) for i in nums.split()]
        yield op, list(zip(v[::2], v[1::2]))


def _bezier(p, t):
    while len(p) > 1:
        p = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(p, p[1:])]
    return p[0]


def corridor(theme, cams, w, h, horizon):
    """Film strip: every frame side by side, moved one frame at a time by a single animation."""
    t = THEMES[theme]
    lo, hi = t["walls"]
    words = {s: sign_polys(s) for s in set(SIGNS.values())}
    shades, scale = 9, h * 0.92
    css = "".join(f".w{i}{{fill:rgb({','.join(str(round(a + (b - a) * (i / (shades - 1)) ** 1.25)) for a, b in zip(lo, hi))})}}"
                  for i in range(shades))
    css += (f".j{{fill:none;stroke:{t['bg']};stroke-width:1.6;stroke-opacity:.6}}.p{{fill:{t['paint']};opacity:.8}}.film{{animation:film {SECONDS}s steps({FRAMES}) infinite}}"
            f"@keyframes film{{to{{transform:translateX(-{w * FRAMES}px)}}}}")
    strip = []
    for f, cam in enumerate(cams):
        ox, layers, paint, seams = f * w, {}, [], []
        plane = math.tan(FOV / 2)
        ca, sa = math.cos(cam[2]), math.sin(cam[2])
        found = spans(cam, w)
        for i, (face, x0, x1, d0, d1) in enumerate(found):
            x1 = found[i + 1][1] if i + 1 < len(found) else w
            if x1 <= x0:
                continue
            h0, h1 = scale / max(d0, .12) / 2, scale / max(d1, .12) / 2
            mid = (d0 + d1) / 2
            light = max(0, 1 - mid / 7.5) * (1 if face[1] else .74)
            layers.setdefault(min(shades - 1, round(light * (shades - 1))), []).append(
                f"M{ox + x0} {round(horizon - h0)}L{ox + x1} {round(horizon - h1)}V{round(horizon + h1)}L{ox + x0} {round(horizon + h0)}Z")
            if x1 - x0 > 6:  # two courses per wall, plus the joint with the next tile
                seams += [f"M{ox + x0} {n(horizon + k * h0, 1)}L{ox + x1} {n(horizon + k * h1, 1)}" for k in (-.34, .34)]
                seams.append(f"M{ox + x1} {round(horizon - h1)}V{round(horizon + h1)}")
            word = SIGNS.get(face)
            if word and mid < 5.5 and x1 - x0 > 14:
                (cx, cy), side = face
                for poly in words[word]:
                    pts = []
                    for u, v in poly:
                        if side == 0:
                            flip = cam[0] > cx          # seen from the right: mirror so it reads correctly
                            px, py = (cx + 1 if flip else cx), (cy + 1 - u if flip else cy + u)
                        else:
                            flip = cam[1] < cy
                            px, py = (cx + 1 - u if not flip else cx + u), (cy if flip else cy + 1)
                        rx, ry = px - cam[0], py - cam[1]
                        depth, across = rx * ca + ry * sa, -rx * sa + ry * ca
                        if depth < .15:
                            pts = []
                            break
                        pts.append((w / 2 + across / depth / plane * w / 2,
                                    horizon + (v - .5) * scale / depth))
                    pts = clip_x(pts, x0, x1) if pts else pts
                    if pts:
                        paint.append("M" + "L".join(f"{n(ox + a, 1)} {n(b, 1)}" for a, b in pts) + "Z")
        strip.append("".join(f'<path class="w{s}" d="{"".join(p)}"/>' for s, p in sorted(layers.items())))
        strip.append(f'<path class="j" d="{"".join(seams)}"/>')
        if paint:
            strip.append(f'<path class="p" d="{"".join(paint)}"/>')
    return f'<g class="film">{"".join(strip)}</g>', css


def minimap(cams, cell):
    """Wall squares of the map merged into one path, and the player's keyframes."""
    d = "".join(f"M{n(x * cell)} {n(y * cell)}h{n(cell)}v{n(cell)}h-{n(cell)}z"
                for y, row in enumerate(MAP) for x, c in enumerate(row) if c == "#")
    frames, turn, last = [], 0, None
    for f in list(range(0, FRAMES, 5)) + [FRAMES]:
        x, y, a = cams[f % FRAMES]
        turn = a if last is None else turn + math.remainder(a - last, math.tau)
        last = a
        frames.append((100 * f / FRAMES, f"transform:translate({n(x * cell)}px,{n(y * cell)}px) rotate({n(math.degrees(turn), 1)}deg)"))
    return d, frames


def header(theme, cams):
    t = THEMES[theme]
    w, h = 846, 420
    film, css = corridor(theme, cams, w, h, 168)
    cell = 8
    walls, frames = minimap(cams, cell)
    css += f".me{{{frames[0][1]};animation:me {SECONDS}s linear infinite}}" + keyframes("me", frames)
    css += ".l{animation:up .9s cubic-bezier(.16,1,.3,1) both}@keyframes up{from{transform:translateY(130px)}}"
    css += f".sub{{animation:in 1s .9s both}}@keyframes in{{from{{opacity:0}}}}"

    size = 104
    name, delay = "", 0
    for row, (word, base) in enumerate((("Abdilah", 258), ("Chemlal", 348))):
        s = size / SYNE.upem
        letters = ""
        for d, _ in SYNE.shape(word)[0]:
            letters += f'<path class="l" style="animation-delay:{n(.15 + delay * .045)}s" d="{d}" />'
            delay += 1
        # the rise happens in font units inside a flipped group, so translate there is negative
        name += (f'<clipPath id="r{row}"><rect x="0" y="{base - 84}" width="{w}" height="90"/></clipPath>'
                 f'<g clip-path="url(#r{row})"><g transform="translate(34 {base}) scale({s:.5f} {-s:.5f})" fill="{t["fg"]}">{letters}</g></g>')
    css = css.replace("from{transform:translateY(130px)}", "from{transform:translateY(-1150px)}")

    body = (f'<defs><linearGradient id="v" x1="0" y1="0" x2="0" y2="1"><stop offset=".28" stop-color="{t["bg"]}" stop-opacity="0"/>'
            f'<stop offset=".72" stop-color="{t["bg"]}" stop-opacity=".86"/><stop offset="1" stop-color="{t["bg"]}"/></linearGradient></defs>'
            f'{film}<rect width="{w}" height="{h}" fill="url(#v)"/>{name}'
            f'<g transform="translate({w - 34 - 20 * cell} 34)"><rect x="-8" y="-8" width="{20 * cell + 16}" height="{9 * cell + 16}" rx="10" fill="{t["bg"]}" opacity=".82"/>'
            f'<path d="{walls}" fill="{t["line"]}"/><g class="me"><path d="M0 0L22 -14V14Z" fill="{t["fg"]}" opacity=".3"/><circle r="3.4" fill="{t["fg"]}"/></g></g>'
            f'<g class="sub">{MONO.text("1337 Khouribga", 38, 391, 23, f"""fill="{t["fg"]}" """)}'
            f'{MONO.text("systems / backend", w - 34, 391, 23, f"""fill="{t["mute"]}" """, "end")}</g>')
    svg("header", theme, w, h, body, css, "Abdilah Chemlal", 26)


# ---------------------------------------------------------------- project cards

CW, CH, SH = 415, 268, 184


def card(slug, theme, title, line, scene, css):
    t = THEMES[theme]
    body = (f'<g fill="none">{scene}</g><path d="M0 {SH + .5}H{CW}" stroke="{t["edge"]}"/>'
            f'{SYNE.text(title, 22, SH + 37, 24, f"""fill="{t["fg"]}" """)}'
            f'{INTER.text(line, 22, SH + 63, 15, f"""fill="{t["mute"]}" """)}'
            f'<path d="M{CW - 34} {SH + 36}l11 -11m-9 0h9v9" fill="none" stroke="{t["fg"]}" stroke-width="1.8"/>')
    assert INTER.width(line, 15) < CW - 40, (slug, INTER.width(line, 15))
    svg(slug, theme, CW, CH, body, css, f"{title}: {line}")


def webserv(theme):
    t = THEMES[theme]
    total, gap = 7.5, 1.5
    cx, cy = 212, 92
    clients = [(40, 28 + 32 * i) for i in range(5)]
    targets = [(362, 36, "static"), (362, 92, "CGI"), (362, 148, "upload")]
    out, css = "", ""
    for x, y in clients:
        out += f'<path d="M{x + 8} {y}C{x + 80} {y} {cx - 110} {cy} {cx - 44} {cy}" stroke="{t["line"]}"/><circle cx="{x}" cy="{y}" r="7" fill="{t["bg"]}" stroke="{t["mute"]}" stroke-width="1.5"/>'
    for x, y, label in targets:
        out += f'<path d="M{cx + 44} {cy}C{cx + 80} {cy} {x - 80} {y} {x - 37} {y}" stroke="{t["line"]}"/>'
    for i, (x, y) in enumerate(clients):
        tx, ty, _ = targets[(i * 2) % 3]
        c = lambda a, b, c_, d, u: _bezier([a, b, c_, d], u)
        leg1 = [c((x + 8, y), (x + 80, y), (cx - 110, cy), (cx - 44, cy), u / 8) for u in range(9)]
        leg2 = [c((cx + 44, cy), (cx + 80, cy), (tx - 80, ty), (tx - 37, ty), u / 8) for u in range(9)]
        fr = []
        # request in, wait in the loop, handler, then the same way back
        for start, pts in ((0, leg1), (.17, leg2), (.42, leg2[::-1]), (.59, leg1[::-1])):
            for j, (px, py) in enumerate(pts):
                fr.append((100 * (start + .13 * j / 8), f"transform:translate({n(px, 1)}px,{n(py, 1)}px);opacity:1"))
        fr.append((73, f"transform:translate({x + 8}px,{y}px);opacity:0"))
        fr.append((100, f"transform:translate({x + 8}px,{y}px);opacity:0"))
        css += keyframes(f"q{i}", fr) + f".q{i}{{transform:translate({n(leg1[2 + i % 4][0])}px,{n(leg1[2 + i % 4][1])}px);animation:q{i} {total}s {n(i * gap - total)}s linear infinite}}"
        out += f'<rect class="q{i}" x="-5" y="-5" width="10" height="10" rx="3" fill="{t["fg"]}"/>'
    r = 40
    out += (f'<circle cx="{cx}" cy="{cy}" r="{r + 4}" fill="{t["bg"]}"/><circle cx="{cx}" cy="{cy}" r="{r}" stroke="{t["line"]}" stroke-width="3"/>'
            f'<circle class="spin" cx="{cx}" cy="{cy}" r="{r}" stroke="{t["fg"]}" stroke-width="3" stroke-linecap="round" stroke-dasharray="62 {n(math.tau * r - 62)}"/>'
            + MONO.text("epoll", cx, cy + 5, 16, f'fill="{t["fg"]}"', "middle"))
    css += f".spin{{transform-origin:{cx}px {cy}px;animation:spin 1.5s linear infinite}}@keyframes spin{{to{{transform:rotate(360deg)}}}}"
    for x, y, label in targets:
        out += (f'<rect x="{x - 37}" y="{y - 15}" width="74" height="30" rx="9" fill="{t["bg"]}" stroke="{t["mute"]}" stroke-width="1.2"/>'
                + MONO.text(label, x, y + 5, 14, f'fill="{t["fg"]}"', "middle"))
    card("webserv", theme, "Webserv", "An HTTP server in C++98, one epoll loop", out, css)


def minishell(theme):
    t = THEMES[theme]
    T, size = 9, 17
    adv = MONO.width("m", size)
    tokens = [("<in", "redir"), ("grep 42", "cmd"), ("|", "pipe"), ("wc -l", "cmd"), (">out", "redir")]
    line = " ".join(a for a, _ in tokens)
    x0, y = (CW - (len(line) + 2) * adv) / 2, 56
    sx = x0 + 2 * adv
    out = MONO.text("$", x0, y, size, f'fill="{t["mute"]}"') + MONO.text(line, sx, y, size, f'fill="{t["fg"]}"')
    count = len(line)
    type_to = 30
    css = (f".c{{transform:translateX({n(count * adv)}px);animation:type {T}s infinite}}@keyframes type{{0%,4%{{transform:none;animation-timing-function:steps({count})}}"
           f"{type_to}%,100%{{transform:translateX({n(count * adv)}px)}}}}"
           f".b{{animation:blink 1s steps(1) infinite}}@keyframes blink{{50%{{opacity:0}}}}")
    out += (f'<g class="c"><rect x="{n(sx - 1)}" y="{y - 20}" width="{n(count * adv + 4)}" height="28" fill="{t["bg"]}"/>'
            f'<rect class="b" x="{n(sx + 1)}" y="{y - 15}" width="9" height="19" fill="{t["fg"]}"/></g>')
    nodes, pos = [], 0
    for i, (tok, kind) in enumerate(tokens):
        a, wid = sx + pos * adv, len(tok) * adv
        pos += len(tok) + 1
        at = type_to + 4 + i * 3
        css += keyframes(f"t{i}", [(0, "opacity:0"), (at, "opacity:0"), (at + 3, "opacity:1"), (95, "opacity:1"), (99, "opacity:0"), (100, "opacity:0")])
        css += f".t{i}{{animation:t{i} {T}s infinite}}"
        mid = a + wid / 2
        out += f'<path class="t{i}" d="M{n(a)} {y + 11}v5h{n(wid)}v-5" stroke="{t["mute"]}" stroke-width="1.5"/>'
        if kind != "pipe":
            nodes.append((mid, tok.split()[0].strip("<>"), kind, i))
    ny, lefts = 134, [52, 158, 264, 364]
    css += keyframes("flow", [(0, "opacity:0"), (52, "opacity:0"), (55, "opacity:1"), (95, "opacity:1"), (99, "opacity:0"), (100, "opacity:0")]) + f".flow{{animation:flow {T}s infinite}}"
    wires = "".join(f'<path d="M{a + 27} {ny}H{b - 27}" stroke="{t["line"]}" stroke-width="1.5"/>' for a, b in zip(lefts, lefts[1:]))
    dots = "".join(f'<rect class="d d{i}{k}" x="{a + 25}" y="{ny - 3}" width="6" height="6" rx="2" fill="{t["fg"]}"/>'
                   for i, a in enumerate(lefts[:-1]) for k in (0, 1))
    css += f".d{{animation:d 1.2s linear infinite}}@keyframes d{{from{{transform:none}}to{{transform:translateX(50px)}}}}" + "".join(f".d{i}1{{animation-delay:-.6s;transform:translateX(25px)}}" for i in range(3))
    out += f'<g class="flow">{wires}{dots}</g>'
    for (mid, label, kind, i), nx in zip(nodes, lefts):
        shape = (f'<rect x="{nx - 27}" y="{ny - 17}" width="54" height="34" rx="{17 if kind == "redir" else 8}" fill="{t["fg"] if kind == "cmd" else t["bg"]}" stroke="{t["fg"] if kind == "cmd" else t["mute"]}" stroke-width="1.2"/>')
        out += (f'<g class="t{i}"><path d="M{n(mid)} {y + 16}C{n(mid)} {y + 42} {nx} {y + 36} {nx} {ny - 17}" stroke="{t["line"]}" stroke-width="1.2"/>{shape}'
                + MONO.text(label, nx, ny + 5, 15, f'fill="{t["bg"] if kind == "cmd" else t["fg"]}"', "middle") + "</g>")
    card("minishell", theme, "Minishell", "A Unix shell in C: parse, expand, pipe, execute", out, css)


def cub3d(theme, cams):
    t = THEMES[theme]
    cell, mx, my = 18, (CW - 360) / 2, 11
    walls, frames = minimap(cams, cell)
    step = 2
    used = cams[::step]
    strip = []
    for f, cam in enumerate(used):
        plane, pts = math.tan(FOV / 2), [(cam[0], cam[1])]
        for s in spans(cam, 120):
            for c, d in ((s[1], s[3]), (s[2], s[4])):
                k = (2 * c / 120 - 1) * plane
                pts.append((cam[0] + d * (math.cos(cam[2]) - math.sin(cam[2]) * k), cam[1] + d * (math.sin(cam[2]) + math.cos(cam[2]) * k)))
        strip.append("M" + "L".join(f"{n(f * 400 + a * cell, 1)} {n(b * cell, 1)}" for a, b in pts) + "Z")
    # rays drawn as one path per frame block keeps the file small
    css = (f".film{{animation:film {SECONDS}s steps({len(used)}) infinite}}@keyframes film{{to{{transform:translateX(-{400 * len(used)}px)}}}}"
           f".me{{{frames[0][1]};animation:me {SECONDS}s linear infinite}}" + keyframes("me", frames))
    rays = "".join(f'<path d="{d}"/>' for d in strip)
    out = (f'<clipPath id="m"><rect width="360" height="162"/></clipPath><g transform="translate({mx} {my})"><g clip-path="url(#m)"><g class="film" fill="{t["fg"]}" fill-opacity=".2" stroke="{t["fg"]}" stroke-opacity=".55" stroke-width=".8">{rays}</g></g>'
           f'<path d="{walls}" fill="{t["dim"]}" stroke="{t["line"]}" stroke-width=".8"/>'
           f'<g class="me"><circle r="5" fill="{t["fg"]}"/><path d="M0 0H11" stroke="{t["fg"]}" stroke-width="2.4" stroke-linecap="round"/></g></g>')
    card("cub3d", theme, "Cub3D", "A first-person 3D engine in C, built on raycasting", out, css)


def philosophers(theme):
    t = THEMES[theme]
    slot, T = 1.6, 8
    cx, cy = 104, 94
    eats = lambda p, k: k % 5 in (p, (p + 3) % 5)  # slot k feeds k and k+2: never neighbours
    for k in range(5):
        assert not any(eats(p, k) and eats((p + 1) % 5, k) for p in range(5))
    out = f'<circle cx="{cx}" cy="{cy}" r="37" stroke="{t["line"]}" stroke-width="1.5"/>'
    css = ""

    def track(name, value):
        fr = []
        for k in range(5):
            fr += [(k * 20 + (3 if k else 0), value(k)), (k * 20 + 18, value(k))]
        fr.append((100, value(0)))
        return keyframes(name, fr) + f".{name}{{{value(0)};animation:{name} {T}s infinite}}"

    for p in range(5):
        a = math.radians(-90 + 72 * p)
        x, y = cx + 64 * math.cos(a), cy + 64 * math.sin(a)
        out += (f'<circle cx="{n(x)}" cy="{n(y)}" r="13" fill="{t["bg"]}" stroke="{t["mute"]}" stroke-width="1.5"/>'
                f'<circle class="e{p}" cx="{n(x)}" cy="{n(y)}" r="13" fill="{t["fg"]}"/>')
        css += track(f"e{p}", lambda k: f"opacity:{1 if eats(p, k) else 0}")

        def turn(k):  # fork p lies between philosopher p and p + 1
            d = -20 if eats(p, k) else 20 if eats((p + 1) % 5, k) else 0
            return f"transform:rotate({d}deg)"
        b = math.radians(-90 + 72 * p + 36)
        out += f'<path class="f{p}" style="transform-origin:{cx}px {cy}px" d="M{n(cx + 24 * math.cos(b))} {n(cy + 24 * math.sin(b))}L{n(cx + 46 * math.cos(b))} {n(cy + 46 * math.sin(b))}" stroke="{t["fg"]}" stroke-width="2.6" stroke-linecap="round"/>'
        css += track(f"f{p}", turn)

    gx, gw, gy = 218, 170, 34
    sw = gw / 5
    for p in range(5):
        y = gy + p * 28
        out += f'<path d="M{gx} {y}H{gx + gw}" stroke="{t["line"]}" stroke-width="1.5"/>'
        for k in range(5):
            if eats(p, k):
                out += f'<rect x="{n(gx + k * sw + 1)}" y="{y - 7}" width="{n(sw - 2)}" height="14" rx="4" fill="{t["fg"]}"/>'
            elif eats(p, (k - 1) % 5):
                out += f'<rect x="{n(gx + k * sw + 1)}" y="{y - 7}" width="{n(sw - 2)}" height="14" rx="4" fill="{t["bg"]}" stroke="{t["mute"]}" stroke-width="1.2"/>'
    out += f'<g class="now"><rect x="{gx}" y="{gy - 17}" width="{gw}" height="146" fill="{t["bg"]}" opacity=".62"/><path d="M{gx} {gy - 17}v146" stroke="{t["fg"]}" stroke-width="1.5"/></g>'
    out = f'<clipPath id="g"><rect x="{gx - 1}" y="0" width="{gw + 2}" height="{SH}"/></clipPath>' + out.replace('<g class="now">', '<g clip-path="url(#g)"><g class="now">') + "</g>"
    css += f".now{{transform:translateX({gw}px);animation:now {T}s linear infinite}}@keyframes now{{from{{transform:none}}}}"
    card("philosophers", theme, "Philosophers", "Threads and mutexes, with no deadlock", out, css)


def sort_run(values, chunk=5):
    """push_swap: chunks of small values to B, then the largest back to A."""
    a, b, ops, states = list(values), [], [], [(list(values), [])]

    def do(op):
        if op == "pb": b.insert(0, a.pop(0))
        if op == "pa": a.insert(0, b.pop(0))
        if op == "ra": a.append(a.pop(0))
        if op == "rra": a.insert(0, a.pop())
        if op == "rb": b.append(b.pop(0))
        if op == "rrb": b.insert(0, b.pop())
        ops.append(op)
        states.append((list(a), list(b)))

    limit = chunk
    while a:
        if all(v >= limit for v in a):
            limit += chunk
        best = min((min(i, len(a) - i), i) for i, v in enumerate(a) if v < limit)[1]
        for _ in range(min(best, len(a) - best)):
            do("ra" if best <= len(a) - best else "rra")
        do("pb")
        if len(b) > 1 and b[0] < limit - chunk / 2:
            do("rb")
    while b:
        i = b.index(max(b))
        for _ in range(min(i, len(b) - i)):
            do("rb" if i <= len(b) - i else "rrb")
        do("pa")
    assert a == sorted(values)
    return ops, states


def push_swap(theme):
    t = THEMES[theme]
    count = 14
    values = list(range(count))
    random.Random(42).shuffle(values)
    ops, states = sort_run(values)
    T = 16
    start, end = 4, 84
    row, ax, bx, top = 11.4, 28, 246, 13
    out, css = "", ""
    at = lambda s: start + (end - start) * s / len(ops)
    for v in range(count):
        def pos(s):
            a, b = states[s]
            return (ax, a.index(v)) if v in a else (bx, b.index(v))
        css_at = lambda s: "transform:translate({}px,{}px)".format(pos(s)[0], n(top + pos(s)[1] * row, 1))
        fr = [(0, css_at(0))] + [(at(s), css_at(s)) for s in range(len(states))] + [(100, css_at(len(states) - 1))]
        css += keyframes(f"v{v}", fr) + f".v{v}{{{css_at(len(states) - 1)};animation:v{v} {T}s linear infinite}}"
        out += f'<rect class="v{v}" width="{n(16 + v * 9.6)}" height="7.6" rx="2.5" fill="{t["fg"]}" fill-opacity="{n(.34 + .66 * v / (count - 1))}"/>'
    css += keyframes("loop", [(0, "opacity:0"), (2.5, "opacity:1"), (96, "opacity:1"), (99, "opacity:0"), (100, "opacity:0")]) + f".loop{{animation:loop {T}s infinite}}"
    labels = "".join(MONO.text(op, 211, 98 + i * 40, 17, anchor="middle") for i, op in enumerate(ops))
    css += (f".ops{{opacity:0;animation:ops {T}s infinite}}@keyframes ops{{0%,{start}%{{opacity:1;transform:none;animation-timing-function:steps({len(ops)})}}"
            f"{end}%{{opacity:1;transform:translateY(-{40 * len(ops)}px)}}{end + .1}%,100%{{opacity:0;transform:translateY(-{40 * len(ops)}px)}}}}")
    out = (f'<g class="loop">{out}</g><clipPath id="o"><rect x="186" y="76" width="50" height="34"/></clipPath>'
           f'<g clip-path="url(#o)"><g class="ops" fill="{t["mute"]}">{labels}</g></g>')
    card("push-swap", theme, "Push Swap", "Sorting with two stacks and few moves", out, css)
    return len(ops)


def born2beroot(theme):
    t = THEMES[theme]
    ports = [("22", 34), ("80", 72), ("4242", 110), ("3306", 148)]
    wall, T = 232, 6
    out, css = "", ""
    for port, y in ports:
        ok = port == "4242"
        out += MONO.text(port, 30, y + 5, 16, f'fill="{t["fg"] if ok else t["mute"]}"')
        out += f'<path d="M86 {y}H{334 if ok else wall - 12}" stroke="{t["line"]}" stroke-dasharray="2 6" stroke-width="1.5"/>'
    for y in range(8, 176, 14):                       # brick wall with one opening
        if abs(y + 6 - 110) < 14:
            continue
        for i, (bx, bw) in enumerate(((0, 14), (16, 8)) if (y // 14) % 2 else ((0, 8), (10, 14))):
            out += f'<rect x="{wall + bx}" y="{y}" width="{bw}" height="12" rx="2" fill="{t["dim"]}" stroke="{t["line"]}"/>'
    for i, (port, y) in enumerate(ports):
        for k in range(2):
            name, delay = f"k{i}{k}", -(i * 1.1 + k * T / 2)
            if port == "4242":
                fr = [(0, "transform:none;opacity:0"), (5, "opacity:1"), (60, "transform:translateX(242px);opacity:1"), (64, "transform:translateX(242px);opacity:0"), (100, "transform:translateX(242px);opacity:0")]
                css += f".k{i}{k}{{transform:translateX({150 + 70 * k}px)"
            else:
                stop = wall - 12 - 92
                fr = [(0, "transform:none;opacity:0"), (5, "opacity:1"), (34, f"transform:translateX({stop}px);opacity:1"), (37, f"transform:translateX({stop - 9}px);opacity:.8"), (48, f"transform:translateX({stop - 16}px);opacity:0"), (100, f"transform:translateX({stop - 16}px);opacity:0")]
                css += f".k{i}{k}{{transform:translateX({30 + 50 * k + i * 9}px)"
            css += f";animation:{name} {T}s {n(delay)}s linear infinite}}" + keyframes(name, fr)
            fill = f'fill="{t["fg"]}"' if port == "4242" else f'fill="{t["bg"]}" stroke="{t["mute"]}" stroke-width="1.5"'
            out += f'<rect class="{name}" x="86" y="{y - 5}" width="10" height="10" rx="3" {fill}/>'
    for i in range(3):
        y = 50 + i * 30
        out += f'<rect x="334" y="{y}" width="54" height="24" rx="6" fill="{t["bg"]}" stroke="{t["fg"]}" stroke-width="1.5"/><path d="M344 {y + 12}h18" stroke="{t["mute"]}" stroke-width="1.5"/><circle class="led" style="animation-delay:-{n(i * .7)}s" cx="377" cy="{y + 12}" r="2.6" fill="{t["fg"]}"/>'
    css += ".led{animation:led 2.1s infinite}@keyframes led{50%{opacity:.2}}"
    card("born2beroot", theme, "Born2beRoot", "A hardened Debian server, one port open", out, css)


# ---------------------------------------------------------------- stack and links

STACK = [
    ("Languages", ["C", "C++", "Python", "JavaScript", "TypeScript", "SQL", "Bash", "Java", "PHP"], True),
    ("Build with", ["Node.js", "Express", "React", "Next.js", "Prisma", "PostgreSQL", "MySQL", "Oracle"], True),
    ("Every day", ["Linux", "Git", "Make"], True),
    ("Learning next", ["Docker", "CI/CD", "Kubernetes", "AWS", "Terraform"], False),
]


def stack(theme):
    t = THEMES[theme]
    w, pad, size, y = 846, 34, 39, 30
    words = sum(len(g[1]) for g in STACK)
    T, i, out = 9, 0, ""
    for label, items, solid in STACK:
        y += 30
        out += MONO.text(label, pad, y, 23, f'fill="{t["mute"]}"')
        y += 48
        x = pad
        for item in items:
            wid = SYNE.width(item, size)
            if x + wid > w - pad:
                x, y = pad, y + 49
            style = f'fill="{t["fg"]}"' if solid else f'fill="{t["bg"]}" stroke="{t["fg"]}" stroke-width="{n(3 * SYNE.upem / size)}" paint-order="stroke"'
            out += SYNE.text(item, x, y, size, f'class="s" style="animation-delay:{n(i * T / words - T)}s" {style}')
            x += wid + 24
            i += 1
        y += 26
    css = f".s{{animation:s {T}s infinite}}@keyframes s{{0%,34%,100%{{opacity:.58}}10%,18%{{opacity:1}}}}"
    svg("stack", theme, w, y + 14, out, css, "Skills", 26)


def link(theme, slug, title, handle):
    t = THEMES[theme]
    body = (SYNE.text(title, 22, 47, 23, f'fill="{t["fg"]}"')
            + INTER.text(handle, CW - 56, 46, 15, f'fill="{t["mute"]}"', "end")
            + f'<g class="a"><path d="M{CW - 38} 45l12 -12m-10 0h10v10" fill="none" stroke="{t["fg"]}" stroke-width="2"/></g>')
    css = ".a{animation:a 3s cubic-bezier(.16,1,.3,1) infinite}@keyframes a{0%,60%,100%{transform:none}75%{transform:translate(4px,-4px)}}"
    svg(slug, theme, CW, 78, body, css, title)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    cams = route()
    for x, y, _ in cams:
        assert MAP[int(y)][int(x)] == ".", (x, y)
    for th in THEMES:
        header(th, cams)
        webserv(th), minishell(th), cub3d(th, cams), philosophers(th), born2beroot(th)
        moves = push_swap(th)
        stack(th)
        link(th, "linkedin", "LinkedIn", "Abdilah Chemlal")
        link(th, "medium", "Medium", "@devabdilah")
    print("push_swap moves:", moves)
    for p in sorted(OUT.glob("*.svg")):
        print(f"{p.stat().st_size / 1024:7.1f} KB  {p.name}")
