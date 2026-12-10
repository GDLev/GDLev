"""Render the GDLev trading-card profile.

Every public repo becomes a collectible card; stars set its rarity. The
profile itself is a holographic hero card. Standard library only.

usage: python scripts/profile.py <login> <out_dir>
env:   GITHUB_TOKEN (required)
"""

import datetime as dt
import hashlib
import base64
import json
import re
import math
import os
import random
import sys
import zlib
import struct
import urllib.request
from html import escape
from pathlib import Path

INK = "#f4f4f5"
DIM = "#8b8b98"
CARD = "#141418"
LINE = "#2a2a31"
PANEL = "#0c0c10"
PINK = "#ffb3e6"
FOIL = ["#ffd6f5", "#c3f0ff", "#fff3b0", "#d4c6ff", "#ffd6f5"]
SANS = "'Jersey 10',monospace"
CAPS = "'Press Start 2P',monospace"
TEXT_SCALE = 1.3  # Jersey 10 runs small for its size; bump every label so layouts keep their weight
ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_FACE = "".join(
    "@font-face{font-family:'%s';src:url(data:font/woff2;base64,%s) format('woff2')}"
    % (fam, base64.b64encode((ASSETS / f).read_bytes()).decode())
    for fam, f in (("Jersey 10", "Jersey10-Regular.woff2"), ("Press Start 2P", "PressStart2P-Regular.woff2")))
SKIP = {"testmarkdown"}
MAX_CARDS = 9
MOBILE = False  # True while rendering the phone layouts into <dist>/mobile
HOLO_STARS = 5  # >= this is holo rare, >= 1 rare, else common


# ── api ──────────────────────────────────────────────────────────────────────
def _req(url, token, data=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data else None,
        headers={"Authorization": f"bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "trading-card-profile"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


QUERY = """
query($login: String!, $since: GitTimestamp!) {
  user(login: $login) {
    login name bio location websiteUrl createdAt
    followers { totalCount }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar { totalContributions
        weeks { contributionDays { contributionCount date } } }
    }
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes {
        name description url stargazerCount forkCount isFork isArchived pushedAt createdAt
        primaryLanguage { name color }
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } }
        defaultBranchRef { target { ... on Commit { history(since: $since) { totalCount } } } }
      }
    }
  }
}
"""


def fetch(login, token, now):
    since = (now - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    res = _req("https://api.github.com/graphql", token,
               {"query": QUERY, "variables": {"login": login, "since": since}})
    if "errors" in res:
        raise SystemExit(f"graphql: {res['errors']}")
    try:
        events = _req(f"https://api.github.com/users/{login}/events/public?per_page=50", token)
    except Exception as exc:
        print(f"events unavailable: {exc}", file=sys.stderr)
        events = []
    return res["data"]["user"], events


# ── data helpers ─────────────────────────────────────────────────────────────
def streak(days):
    best = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] else 0
        best = max(best, run)
    return best


def languages(repos, top=3):
    tally = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            tally[e["node"]["name"]] = tally.get(e["node"]["name"], 0) + e["size"]
    total = sum(tally.values()) or 1
    return [(n, round(s / total * 100)) for n, s in sorted(tally.items(), key=lambda kv: -kv[1])[:top]]


def no_dot(s):
    """Drop a closing full stop from a GitHub description (an ellipsis stays)."""
    return s[:-1] if s.endswith(".") and not s.endswith("..") else s


NAMES = {"BetterMCScreenshots": "Better MC Screenshots"}  # repos whose shown name needs more than dashes to spaces


def shown(name):
    """Repo name as shown on the cards: dashes read as spaces. Links, seeds and the skip list keep the real name."""
    return NAMES.get(name) or name.replace("-", " ")


def commits(repo):
    ref = repo.get("defaultBranchRef") or {}
    return ((ref.get("target") or {}).get("history") or {}).get("totalCount", 0)


def rarity(stars):
    if stars >= HOLO_STARS:
        return "HOLO RARE", "holo"
    if stars >= 1:
        return "RARE", "rare"
    return "COMMON", "common"


def ago(iso, now):
    s = (now - dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()
    for unit, n in (("y", 31536000), ("mo", 2592000), ("d", 86400), ("h", 3600), ("m", 60)):
        if s >= n:
            return f"{int(s // n)}{unit} ago"
    return "just now"


def wrap(text, width, lines):
    out, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > width:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][: width - 1].rstrip() + "…"
    return out


# ── svg helpers ──────────────────────────────────────────────────────────────
def css():
    return FONT_FACE + f"""
text{{font-family:{SANS};fill:{INK};font-weight:400!important;font-style:normal!important}}
rect,path,polygon{{shape-rendering:crispEdges}}
.dim{{fill:{DIM}}} .pink{{fill:{PINK}}}
.cap{{font-family:{CAPS};font-size:8px!important;letter-spacing:1px}}
.float{{animation:float 4s steps(4) infinite}}
@keyframes float{{0%,100%{{transform:translateY(4px)}}50%{{transform:translateY(-4px)}}}}
.in{{opacity:0;animation:in .8s cubic-bezier(.2,.8,.2,1) forwards}}
@keyframes in{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1;transform:none}}}}
.tw{{animation:tw 2.6s ease-in-out infinite}}
@keyframes tw{{0%,100%{{opacity:.15}}50%{{opacity:1}}}}
"""


BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


FOIL_PERIOD = 200  # px; the foil tile, the colour cycle along x and the noise all repeat on this
FOIL_CELL = 2      # dither cell size, px
FOIL_WAVE = .3     # how far the waves bend the bands, as a share of one colour cycle
FOIL_LEVELS = 7    # discrete output steps: ceil(ramp 4 + wave 4*.3 + dither 1)


def foil_ramp(t, levels=FOIL_LEVELS):
    """Ramp shaping: each colour holds for a while, then rises into the next; scaled to the output steps."""
    pal = len(FOIL) - 1
    v = t * pal
    i = min(int(v), pal - 1)
    return (i + min(1.0, max(0.0, (v - i - .35) / .65))) / levels


def foil_wave(x, y, P=FOIL_PERIOD):
    """Slow, smooth noise in 0..1 that tiles every P px; it bends the colour bands into waves."""
    u, v = 2 * math.pi * x / P, 2 * math.pi * y / P
    return .5 + .22 * math.sin(2 * u + 1.3) * math.cos(3 * v + .4) + .18 * math.sin(u + 3 * v + 2.1) + .1 * math.cos(3 * u - 2 * v)


def png(rows, palette):
    """Indexed-colour PNG from rows of palette indices (stdlib only)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    w, h = len(rows[0]), len(rows)
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    plte = b"".join(bytes(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in palette)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", plte) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def foil_frames(P=FOIL_PERIOD, cell=FOIL_CELL, levels=FOIL_LEVELS):
    """The dithered foil tile, with the colour field shifted 0..3 cells to the right.

    The diagonal colour ramp plus the waves is thresholded against a 4x4 Bayer map that stays fixed
    on the pixel grid, then snapped to the palette. Shifting the field by four cells is the same as
    moving the whole tile 8px, so these four frames plus a stepped slide give the full animation,
    re-dithered on every step, without a live SVG filter."""
    n = P // cell
    pal = FOIL[:-1]
    frames = []
    for j in range(4):
        rows = []
        for cy in range(n):
            row = []
            for cx in range(n):
                x, y = (cx - j + .5) * cell, (cy + .5) * cell
                t = ((x - y) / P) % 1
                v = foil_ramp(t) + 4 * FOIL_WAVE / levels * foil_wave(x, y) + (BAYER[cy % 4][cx % 4] + .5) / 16 / levels
                row.append(min(levels - 1, int(v * levels)) % len(pal))
            rows.append(row)
        frames.append("data:image/png;base64," + base64.b64encode(png(rows, pal)).decode())
    return frames


FOIL_FRAMES = foil_frames()


def foil_defs(uid, w=0, h=0, speed=7):
    """Dithered holo foil: four precomputed frames swapped in turn while the tile slides 8px every
    fourth step, one dither cell per step. Repeats every FOIL_PERIOD px."""
    P, cell = FOIL_PERIOD, FOIL_CELL
    steps = P // cell
    dur = speed * .8
    step = dur / steps
    imgs = "".join(
        f'<image href="{src}" width="{P}" height="{P}" preserveAspectRatio="none" style="image-rendering:pixelated">'
        f'<animate attributeName="visibility" values="{";".join("visible" if k == j else "hidden" for k in range(4))}" '
        f'dur="{4 * step:.4f}s" calcMode="discrete" repeatCount="indefinite"/></image>'
        for j, src in enumerate(FOIL_FRAMES))
    slide = ";".join(f"{4 * cell * k} 0" for k in range(steps // 4))
    return f"""
<pattern id="foil{uid}" patternUnits="userSpaceOnUse" width="{P}" height="{P}">
  {imgs}
  <animateTransform attributeName="patternTransform" type="translate" values="{slide}" dur="{dur:g}s" calcMode="discrete" repeatCount="indefinite"/>
</pattern>"""


def sheen(uid, x, y, w, h, rx, delay=0.0, dur=5):
    """A chunky light bar leaning "/" in 2px stairs, sweeping from the card's top left to its bottom right
    in whole 2px steps, clipped to the card's stepped outline."""
    rows = math.ceil(h / 2)
    lean = (rows - 1) * 2
    steps = ";".join(f"{v} 0" for v in range(int(x) - 40 - lean, int(x + w) + 18, 2))

    def bar(width):
        return (f"M{lean} {y}h{width}" + "v2h-2" * (rows - 1) + f"v2h{-width}" + "v-2h2" * (rows - 1) + "Z")

    return f"""
<clipPath id="clip{uid}"><path d="{notched(x, y, w, h, notch_depth(rx))}"/></clipPath>
<g clip-path="url(#clip{uid})" style="mix-blend-mode:overlay">
  <path d="{bar(16)}" fill="#fff" fill-opacity=".45" transform="translate({int(x) - 40 - lean} 0)">
    <animateTransform attributeName="transform" type="translate" values="{steps}" dur="{dur}s" begin="{delay}s" calcMode="discrete" repeatCount="indefinite"/>
  </path>
  <path d="{bar(6)}" fill="#fff" fill-opacity=".3" transform="translate({int(x) - 40 - lean} 0)">
    <animateTransform attributeName="transform" type="translate" values="{steps}" dur="{dur}s" begin="{delay + .25}s" calcMode="discrete" repeatCount="indefinite"/>
  </path>
</g>"""


def notch_depth(rx):
    """How deep the staircase corners go for a given corner radius."""
    return 2 if rx < 8 else 4 if rx < 16 else 6


def notched(x, y, w, h, n):
    """Rectangle path with staircase corners, 2px steps, n px deep."""
    k = max(1, int(n // 2))
    st = n / k
    d = [f"M{x + n:g} {y:g}H{x + w - n:g}"]
    for i in range(k):
        d.append(f"v{st:g}h{st:g}")
    d.append(f"V{y + h - n:g}")
    for i in range(k):
        d.append(f"h{-st:g}v{st:g}")
    d.append(f"H{x + n:g}")
    for i in range(k):
        d.append(f"v{-st:g}h{-st:g}")
    d.append(f"V{y + n:g}")
    for i in range(k):
        d.append(f"h{st:g}v{-st:g}")
    return "".join(d) + "Z"


ATTR = re.compile(r'([\w:-]+)="([^"]*)"')


def pixelate(markup):
    def circle(m):
        a = dict(ATTR.findall(m.group(1)))
        cx, cy, rad = float(a.pop("cx")), float(a.pop("cy")), float(a.pop("r"))
        rad = max(2, round(rad / 2) * 2)
        rest = " ".join(f'{k}="{v}"' for k, v in a.items())
        rx = ' rx="4"' if rad >= 6 else ""
        return f'<rect x="{cx - rad:g}" y="{cy - rad:g}" width="{2 * rad:g}" height="{2 * rad:g}"{rx} {rest}/>'

    def rect(m):
        a = dict(ATTR.findall(m.group(1)))
        rx = float(a.pop("rx", 0) or 0)
        a.pop("ry", None)
        rest = " ".join(f'{k}="{v}"' for k, v in a.items())
        if rx < 3 or m.group(2) != "/":  # tiny radius, or a rect with animated children: keep it square
            return f"<rect {rest}{m.group(2)}>"
        x, y = float(a.pop("x", 0)), float(a.pop("y", 0))
        w, h = float(a.pop("width")), float(a.pop("height"))
        n = notch_depth(rx)
        rest = " ".join(f'{k}="{v}"' for k, v in a.items())
        return f'<path d="{notched(x, y, w, h, n)}" {rest}/>'

    markup = re.sub(r"<circle\s([^>]*?)/>", circle, markup)
    return re.sub(r"<rect\s([^>]*?)(/?)>", rect, markup)


def svg(w, h, body, defs="", label=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-label="{escape(label)}"><title>{escape(label)}</title>'
            f"<style>{css()}</style><defs>{pixelate(defs)}</defs>{pixelate(body)}</svg>")


def t(x, y, s, size=13, cls="", anchor="start", weight=400, extra=""):
    size = f"{float(size) * TEXT_SCALE:.1f}"
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" class="{cls}" '
            f'text-anchor="{anchor}" {extra}>{escape(str(s))}</text>')


# Jersey 10 advance widths for ASCII 32..126, per 1000 em (measured in a browser); anything else counts as "·"
JERSEY_ADV = [214,161,321,643,429,643,589,161,268,268,321,375,161,375,161,321,375,214,429,429,375,375,429,375,429,429,161,161,482,375,482,375,643,429,429,429,429,375,375,429,429,161,375,375,321,536,482,429,429,429,429,429,375,429,429,589,429,482,482,268,321,268,429,429,161,429,429,429,429,429,321,429,429,161,214,375,161,589,429,429,429,429,375,375,321,429,429,589,429,375,429,268,161,268,429]


def text_width(s, size, spacing=0.0):
    em = float(size) * TEXT_SCALE
    return sum(JERSEY_ADV[ord(c) - 32] if 32 <= ord(c) < 127 else 161 for c in s) * em / 1000 + spacing * len(s)


# Symbols the pixel fonts don't have (★ ↗), drawn on the font's own pixel grid instead of falling back to a smooth font
SPRITES = {
    "star": ["...#...", "..###..", "#######", ".#####.", "..###..", ".##.##.", ".#...#."],
    "arrow": ["..#####", ".....##", "....#.#", "...#..#", "..#....", ".#.....", "#......"],
}


def sprite_width(size):
    return 7 * float(size) * TEXT_SCALE / 10


def sprite(name, x, baseline, size, fill):
    """Pixel symbol sitting on a text baseline; one cell is one Jersey 10 pixel at this text size."""
    cell = float(size) * TEXT_SCALE / 10
    rows = SPRITES[name]
    y0 = baseline - len(rows) * cell
    d = []
    for r, row in enumerate(rows):
        for m in re.finditer(r"#+", row):
            d.append(f"M{x + m.start() * cell:.2f} {y0 + r * cell:.2f}h{len(m.group()) * cell:.2f}v{cell:.2f}h{-len(m.group()) * cell:.2f}Z")
    return f'<path d="{"".join(d)}" fill="{fill}"/>'


def sparkles(seed, x, y, w, h, n=10, fill="#fff", avoid=()):
    """n twinkling stars scattered over the box, none inside the (x0, y0, x1, y1) areas in avoid.

    Seeded, so a render is stable, but spread out: each star keeps a minimum distance from the
    others, and size, twinkle speed and phase differ per star."""
    rng = random.Random(seed)
    gap = math.sqrt(w * h / max(n, 1)) * .55
    pts, out = [], []
    for _ in range(n * 80):
        if len(pts) == n:
            break
        px, py = x + rng.random() * w, y + rng.random() * h
        if any(a[0] <= px <= a[2] and a[1] <= py <= a[3] for a in avoid):
            continue
        if any((px - qx) ** 2 + (py - qy) ** 2 < gap * gap for qx, qy in pts):
            continue
        pts.append((px, py))
        u = rng.choice((2, 2, 3))
        px, py = int(px) - int(px) % 2, int(py) - int(py) % 2  # whole 2px pixels
        d = f"M{px} {py - 2 * u}h{u}v{u}h{u}v{u}h{-u}v{u}h{-u}v{-u}h{-u}v{-u}h{u}Z"
        dur = rng.uniform(1.8, 4.2)
        out.append(f'<path class="tw" style="animation-duration:{dur:.1f}s;animation-delay:-{rng.uniform(0, dur):.1f}s" '
                   f'fill="{fill}" d="{d}"/>')
    return "".join(out)


TAGLINE = "I build Minecraft mods, Proxmox tools and web apps."


# ── hero: the profile card ───────────────────────────────────────────────────
def hero(user, repos, days, now):
    W, H = (400, 0) if MOBILE else (1000, 470)  # phone: card on top, column underneath, height from content
    login = user["login"]
    name = user.get("name") or login
    bio = (user.get("bio") or "").replace("🇵🇱", "").strip() or "Developer"
    loc = (user.get("location") or "").strip("./ ") or "Earth"
    total = user["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    best = streak(days)
    stars = sum(r["stargazerCount"] for r in repos)
    langs = languages(repos)
    year = now.year

    cw, ch = 300, 410
    cx, cy = ((W - cw) / 2, 24) if MOBILE else (80, (H - ch) / 2)  # vertically centred in the panel
    ix, iy = cx + 12, cy + 12
    iw, ih = cw - 24, ch - 24

    # art window: recent weeks of contributions over foil, square cells, centred
    ax, ay, aw, ah = ix + 12, iy + 62, iw - 24, 132
    size, gap = 10.0, 2.6
    step = size + gap
    n_weeks = int((aw - 24 + gap) // step)
    all_weeks = [days[i:i + 7] for i in range(0, len(days), 7)]
    weeks = all_weeks[-n_weeks:]
    mx = max((d["contributionCount"] for w in weeks for d in w), default=0) or 1
    gx = ax + (aw - (n_weeks * step - gap)) / 2
    gy = ay + (ah - (7 * step - gap)) / 2
    heat = []
    for w, wk in enumerate(weeks):
        for d, day in enumerate(wk):
            c = day["contributionCount"]
            op = 0.22 if not c else 0.45 + 0.55 * math.sqrt(c / mx)
            col = "#ffffff" if not c else "#5b3fd6"
            heat.append(f'<rect class="in" style="animation-delay:{.6 + w * .03:.2f}s" x="{gx + w * step:.1f}" '
                        f'y="{gy + d * step:.1f}" width="{size}" height="{size}" rx="2.2" '
                        f'fill="{col}" fill-opacity="{op:.2f}"/>')

    moves = [(lang_icon(langs[0][0]) if langs else "code", langs[0][0] if langs else "Code", "primary language",
              f"{langs[0][1]}%" if langs else "-"),
             (lang_icon(langs[1][0]) if len(langs) > 1 else "code", langs[1][0] if len(langs) > 1 else "Tools",
              "secondary", f"{langs[1][1]}%" if len(langs) > 1 else "-"),
             ("flame", "Streak", "longest run", f"{best}d")]
    mv = []
    for i, (slug, label, sub, val) in enumerate(moves):
        y = ay + ah + 36 + i * 38
        mv.append(any_icon(slug, ix + 24, y + 2, 17, PINK) + t(ix + 44, y, label, 15, "", "start", 700) +
                  t(ix + 44, y + 15, sub, 10.5, "dim") + t(ix + iw - 14, y + 4, val, 20, "", "end", 800))
        if i < 2:
            mv.append(f'<line x1="{ix + 14}" y1="{y + 24}" x2="{ix + iw - 14}" y2="{y + 24}" stroke="{LINE}"/>')

    # footer like the repo cards: divider, rarity in pink on the left, class and year dim on the right
    foot = (f'<line x1="{ix + 14}" y1="{cy + ch - 46}" x2="{ix + iw - 14}" y2="{cy + ch - 46}" stroke="{LINE}"/>'
            + t(ix + 14, cy + ch - 26, "HOLO RARE", 10, "pink", "start", 800, 'letter-spacing="2"')
            + t(ix + iw - 14, cy + ch - 26, f"FULLSTACK · {year}", 10, "dim", "end", 700, 'letter-spacing="1.5"'))
    card = f"""
<g class="float"><g>
  <rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="20" fill="url(#foilH)"/>
  <rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" rx="12" fill="{CARD}"/>
  {t(ix + 14, iy + 34, name, 24, "", "start", 800, 'letter-spacing="-.5"')}
  {t(ix + iw - 14, iy + 33, f"HP {total}", 13, "pink", "end", 800)}
  {t(ix + 14, iy + 52, f"{bio} · {loc}", 11, "dim")}
  <rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="8" fill="url(#foilH)" opacity=".92"/>
  {sparkles(login, ax + 6, ay + 6, aw - 12, ah - 12, 7)}
  {''.join(heat)}
  {''.join(mv)}
  {foot}
  {sheen("H", cx, cy, cw, ch, 20, 1.2, 5)}
</g></g>"""

    # right column
    rx = 20 if MOBILE else 460
    rw = W - 2 * rx if MOBILE else 460
    cdy = 84 if MOBILE else 0  # chips wrap to a second row on phones
    deck = sorted(repos, key=lambda r: (-r["stargazerCount"], r["name"]))[:4]
    deck_rows = []
    for i, r in enumerate(deck):
        label, kind = rarity(r["stargazerCount"])
        stroke = "url(#foilH)" if kind == "holo" else ACCENTS[3] if kind == "rare" else LINE
        y = 300 + cdy + i * 40
        deck_rows.append(
            f'<g class="in" style="animation-delay:{.9 + i * .12:.2f}s">'
            f'<rect x="{rx}" y="{y}" width="{rw}" height="32" rx="9" fill="{CARD}" stroke="{stroke}" stroke-width="{1.6 if kind != "common" else 1}"/>'
            + t(rx + 16, y + 21, shown(r["name"]), 13.5, "", "start", 600)
            + t(rx + rw - (64 if MOBILE else 130), y + 21, label, 10, "dim", "end", 700, 'letter-spacing="1.5"')
            + t(f"{rx + rw - 16 - sprite_width(13) - 5:.1f}", y + 21, r["stargazerCount"], 13, "pink" if kind != "common" else "dim", "end", 700)
            + sprite("star", rx + rw - 16 - sprite_width(13), y + 21, 13, PINK if kind != "common" else DIM)
            + "</g>")

    chips = []
    for i, (val, lab) in enumerate([(f"{total:,}", "contributions"), (f"{best}d", "best streak"),
                                    (f"{stars}", "stars"), (f"{len(repos)}", "public projects")]):
        x, yy = (rx + i % 2 * 186, 188 + i // 2 * 84) if MOBILE else (rx + i * 118, 188)
        cw2 = 174 if MOBILE else 108
        chips.append(f'<g class="in" style="animation-delay:{.5 + i * .1:.2f}s">'
                     f'<rect x="{x}" y="{yy}" width="{cw2}" height="72" rx="12" fill="{CARD}" stroke="{LINE}"/>'
                     + t(x + 14, yy + 34, val, 22, "", "start", 800) + t(x + 14, yy + 56, lab, 11, "dim") + "</g>")

    # right column spans from the label's cap top (~70) to the last deck row's bottom; centre it vertically
    col_top, col_bottom = 70, 300 + cdy + (len(deck_rows) - 1) * 40 + 32
    if MOBILE:  # column starts under the card
        col_dy = cy + ch + 40 - col_top
        H = col_bottom + col_dy + 28
    else:
        col_dy = (H - (col_bottom - col_top)) / 2 - col_top
    # background stars stay in the empty margins: never on the floating card or the right column
    bg_clear = [(cx - 16, cy - 16, cx + cw + 16, cy + ch + 16),
                (rx - 16, col_top + col_dy - 16, W - 20, col_bottom + col_dy + 16)]
    intro = TAGLINE
    intro_size = f"{min(14.5, rw / (len(intro) * .52)):.1f}" if MOBILE else 14.5  # one line on phones too
    body = f"""
{sparkles("bg" + login, 20, 20, W - 40, H - 40, 16, STAR, avoid=bg_clear)}
{card}
<g transform="translate(0 {col_dy:.1f})">
<g class="in" style="animation-delay:.2s">{t(rx, 78, f"{bio.upper()} · {loc.upper()} · ME@GDLEV.DEV", 11, "cap pink")}</g>
<g class="in" style="animation-delay:.3s">{t(rx - 2, 128, f"Hi, I'm {name}", 38 if MOBILE else 44, "", "start", 800, 'letter-spacing="-1.5"')}</g>
<g class="in" style="animation-delay:.4s">{t(rx, 158, intro, intro_size, "dim")}</g>
{''.join(chips)}
{t(rx, 288 + cdy, "TOP PROJECTS", 10.5, "cap dim")}
{''.join(deck_rows)}
</g>
"""
    return svg(W, H, body, foil_defs("H", cw, ch), f"{name}: {bio}, {loc}. {total} contributions this year.")


# ── repo cards ───────────────────────────────────────────────────────────────
def sigil(name, color, x, y, w, h):
    """Deterministic 11x9 mirrored pixel sprite for a repo, seeded by its name."""
    hsh = hashlib.sha1(name.encode()).digest()
    cols, rows = 11, 9
    half = cols // 2 + 1
    bits = int.from_bytes(hsh, "big")
    cell = int(min(w / (cols + 4), h / (rows + 2)))
    ox = x + (w - cols * cell) / 2
    oy = y + (h - rows * cell) / 2
    d = []
    for r_ in range(rows):
        for c in range(half):
            on = (bits >> (r_ * half + c)) & 1
            # keep a solid core so every sprite reads as a creature, not noise
            if 2 <= r_ <= 6 and c == half - 1:
                on = 1
            if on:
                for cc in {c, cols - 1 - c}:
                    d.append(f"M{ox + cc * cell:g} {oy + r_ * cell:g}h{cell}v{cell}h{-cell}Z")
    eyes = "".join(f"M{ox + cc * cell:g} {oy + 3 * cell:g}h{cell}v{cell}h{-cell}Z" for cc in (3, cols - 4))
    return (f'<path d="{"".join(d)}" fill="{color}"/>'
            f'<path d="{eyes}" fill="{PANEL}"/>')


PICTURES = json.loads((Path(__file__).with_name("pictures.json")).read_text(encoding="utf-8"))["pictures"]


def picture(name, color, x, y, w, h):
    """Hand-drawn mono pixel picture for a repo (scripts/pictures.json), centred in the art window."""
    rows = PICTURES[name]
    cols = len(rows[0])
    cell = int(min(w / (cols + 4), h / (len(rows) + 2)))
    ox = x + (w - cols * cell) // 2
    oy = y + (h - len(rows) * cell) // 2
    d = []
    for r_, row in enumerate(rows):
        for m in re.finditer(r"#+", row):
            d.append(f"M{ox + m.start() * cell:g} {oy + r_ * cell:g}h{len(m.group()) * cell}v{cell}h{-len(m.group()) * cell}Z")
    return f'<path d="{"".join(d)}" fill="{color}"/>'


def repo_card(i, total_cards, repo, now):
    W, H = 320, 450
    uid = f"R{i}"
    label, kind = rarity(repo["stargazerCount"])
    lang = repo["primaryLanguage"] or {"name": "", "color": "#a1a1aa"}
    border = f"url(#foil{uid})" if kind == "holo" else ACCENTS[3] if kind == "rare" else EDGE
    name = repo["name"]
    title = shown(name)
    nsize = min(22, 250 / max(len(title) * 0.58, 1))
    desc = wrap(no_dot(repo["description"].strip()), 40, 3) if repo["description"] else []
    power = commits(repo)
    ix, iy, iw, ih = 12, 12, W - 24, H - 24
    ax, ay, aw, ah = ix + 12, iy + 58, iw - 24, 150
    art_bg = f"url(#foil{uid})" if kind == "holo" else WELL
    art_col = ART if kind == "holo" else ACCENTS[i % len(ACCENTS)]  # pastels from the foil (deeper on light), neighbours differ
    stats = [("star", "Stars", repo["stargazerCount"]), ("git-fork", "Forks", repo["forkCount"]),
             ("git-commit", "Commits, past year", power)]
    rows = []
    for k, (icon, lab, val) in enumerate(stats):
        y = ay + ah + 32 + k * 30
        rows.append(pixel_icon(icon, ix + 21, y - 5, 16, PINK if kind != "common" else DIM) +
                    t(ix + 36, y, lab, 13, "", "start", 600) + t(ix + iw - 14, y, val, 16, "", "end", 800))
    flavor = "".join(t(ix + 14, ay + ah + 128 + k * 15, line, 11, "dim", "start", 400, 'font-style="italic"')
                     for k, line in enumerate(desc))
    body = f"""
<g class="in" style="animation-delay:{i * .12:.2f}s">
<rect x="0" y="0" width="{W}" height="{H}" rx="18" fill="{border}"/>
<rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" rx="11" fill="{PANEL}"/>
{t(ix + 14, iy + 32, title, f"{nsize:.1f}", "", "start", 800, 'letter-spacing="-.3"')}
{t(ix + 14, iy + 48, " · ".join(x for x in (lang["name"], f"updated {ago(repo['pushedAt'], now)}") if x), 10.5, "dim")}
<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="8" fill="{art_bg}"/>
<g>{(picture if name in PICTURES else sigil)(name, art_col, ax, ay, aw, ah)}</g>
{sparkles(name, ax + 8, ay + 8, aw - 16, ah - 16, 6 if kind == "holo" else 3)}
{''.join(rows)}
{flavor}
<line x1="{ix + 14}" y1="{H - 46}" x2="{ix + iw - 14}" y2="{H - 46}" stroke="{LINE}"/>
{t(ix + 14, H - 26, label, 10, "pink" if kind != "common" else "dim", "start", 800, 'letter-spacing="2"')}
{t(ix + iw - 14, H - 26, f"{i + 1}/{total_cards}", 10, "dim", "end", 700, 'letter-spacing="1.5"')}
<circle cx="{ix + iw / 2}" cy="{H - 29}" r="5" fill="{ACCENTS[i % len(ACCENTS)]}"/>
{sheen(uid, 0, 0, W, H, 18, 1 + i * .7, 6) if kind != "common" else ""}
</g>"""
    return svg(W, H, body, foil_defs(uid, W, H, 8), f"{title} — {label} card: {repo['description'] or ''}")


def mini_card(i, repo):
    """Phone version of a repo card. These sit three to a row at about 110px wide, so only name, art and counts."""
    W, H = 200, 250
    uid = f"M{i}"
    label, kind = rarity(repo["stargazerCount"])
    border = f"url(#foil{uid})" if kind == "holo" else ACCENTS[3] if kind == "rare" else EDGE
    lines = [ln for ln in wrap(shown(repo["name"]), 17, 2) if ln]
    size = min(21, 164 / max(max(len(ln) for ln in lines) * .58, 1))
    ax, ay, aw, ah = 18, 82, W - 36, 104
    art_bg = f"url(#foil{uid})" if kind == "holo" else WELL
    art_col = ART if kind == "holo" else ACCENTS[i % len(ACCENTS)]
    color = PINK if kind != "common" else DIM

    def stat(name, x, y, val):
        return pixel_icon(name, x + 9, y - 7, 18, color) + t(x + 24, y, val, 20, "", "start", 800)

    title = "".join(t(18, 40 + k * 24, ln, f"{size:.1f}", "", "start", 800, 'letter-spacing="-.3"') for k, ln in enumerate(lines))
    body = f"""
<g class="in" style="animation-delay:{i * .12:.2f}s">
<rect x="0" y="0" width="{W}" height="{H}" rx="14" fill="{border}"/>
<rect x="8" y="8" width="{W - 16}" height="{H - 16}" rx="9" fill="{PANEL}"/>
{title}
<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="6" fill="{art_bg}"/>
<g>{(picture if repo["name"] in PICTURES else sigil)(repo["name"], art_col, ax, ay, aw, ah)}</g>
{stat("star", 18, 222, repo["stargazerCount"])}{stat("git-fork", 106, 222, repo["forkCount"])}
{sheen(uid, 0, 0, W, H, 14, 1 + i * .7, 6) if kind != "common" else ""}
</g>"""
    return svg(W, H, body, foil_defs(uid, W, H, 8), f"{shown(repo['name'])}: {label} card")


def link_mini(name, slug, i):
    """Phone version of a link card: no box, big logo with the name under it, sized for a third of a phone screen."""
    W, H, s = 200, 150, 80
    body = (icon(slug, W / 2, 16 + s / 2, s)
            + t(W / 2, 128, name, 22, "", "middle", 800, 'letter-spacing="-.3"'))
    return svg(W, H, f'<g class="in" style="animation-delay:{i * .1:.2f}s">{body}</g>', "", name)


# ── recent pulls + footer ────────────────────────────────────────────────────
VERBS = {
    "PushEvent": "Pushed to", "CreateEvent": "Created in", "ReleaseEvent": "Released",
    "PullRequestEvent": "Pull request in", "IssuesEvent": "Issue in", "IssueCommentEvent": "Commented in",
    "PublicEvent": "Open-sourced", "WatchEvent": "Starred", "ForkEvent": "Forked",
}


EVENT_ICONS = {
    "PushEvent": "git-commit", "CreateEvent": "git-branch", "ReleaseEvent": "tag",
    "PullRequestEvent": "git-pull-request", "IssuesEvent": "alert-circle", "IssueCommentEvent": "message-circle",
    "PublicEvent": "world", "WatchEvent": "star", "ForkEvent": "git-fork",
}


def event_tile(kind, x, y, size=40):
    """Holo foil tile with the event's line icon, like the art window on a holo card."""
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="10" fill="url(#foilX)"/>'
            + line_icon(EVENT_ICONS.get(kind, "git-commit"), x + size / 2, y + size / 2, size * .55, ART))


def pulls(events, now):
    rows = []
    for e in events:
        verb = VERBS.get(e.get("type"))
        repo = e["repo"]["name"].split("/", 1)[-1]
        if not verb or repo in SKIP:
            continue
        if e["type"] == "ReleaseEvent":
            verb = f"Released {e['payload'].get('release', {}).get('tag_name', '')} of"
        if rows and rows[-1][1:3] == (verb, repo):
            continue
        rows.append((e["created_at"], verb, repo, e["type"]))
        if len(rows) == 5:
            break
    W, b = (400 if MOBILE else 1000), 12
    H = 66 + max(len(rows), 1) * 54 + 10
    out = [card_head(W, "Recent pulls", f"updated {now:%d.%m.%Y}")]
    for i, (when, verb, repo, kind) in enumerate(rows or [(now.isoformat(), "Quiet week in", "the deck", "")]):
        y = 66 + i * 54
        out.append(f'<g class="in" style="animation-delay:{.1 + i * .1:.2f}s">' + event_tile(kind, b + 14, y + 5)
                   + ((t(b + 70, y + 22, verb, 13, "dim") + t(b + 70, y + 43, shown(repo), 17, "pink", "start", 700))
                      if MOBILE else f'<text x="{b + 70}" y="{y + 30}" font-size="19.5">{escape(verb)} <tspan class="pink">{escape(shown(repo))}</tspan></text>')
                   + t(W - b - 14, y + (22 if MOBILE else 30), ago(when, now), 12.5, "dim", "end") + "</g>")
        if i < len(rows) - 1:
            out.append(f'<line x1="{b + 70}" y1="{y + 52}" x2="{W - b - 14}" y2="{y + 52}" stroke="{LINE}"/>')
    return svg(W, H, "".join(out), foil_defs("X", 260, 260), "Recent public GitHub activity")


# ── personal content (edit freely) ───────────────────────────────────────────
PROFILE = {
    # (name, url, subtitle, icon from scripts/pixels.json)
    "links": [
        ("Discord", "https://discord.gg/JyPBejzDTk", "community server", "discord"),
        ("CurseForge", "https://www.curseforge.com/members/gdlev", "@gdlev", "curseforge"),
        ("Modrinth", "https://modrinth.com/user/GDLev", "@gdlev", "modrinth"),
    ],
    # (name, description, icon from scripts/pixels.json)
    "abilities": [
        ("Minecraft", "plugins, mods, datapacks, raw protocol", "pick"),
        ("Web", "functional, clean, modern. dashboards that make sense", "world"),
        ("APIs", "REST, integrations, whatever needs to talk to whatever", "api"),
        ("Bots", "Discord & Minecraft, anything that should answer on its own", "robot"),
        ("Automations", "scrapers, pipelines, workflows that run themselves", "settings-automation"),
        ("Security", "web apps, networks, OS hardening, the boring stuff done right", "shield-lock"),
    ],
    # (name, icon slug) — one pastel tile each
    "stack": [
        ("React", "react"), ("Next.js", "nextdotjs"), ("TypeScript", "typescript"), ("Tailwind", "tailwindcss"),
        ("Python", "python"), ("Java", "java"), ("MongoDB", "mongodb"),
    ],
}

PIXELS = json.loads((Path(__file__).with_name("pixels.json")).read_text(encoding="utf-8"))["icons"]
ART = "#3b2a8c"  # ink used on foil art windows, same as holo repo cards
LANG_ICONS = {"Java": "java", "Python": "python", "JavaScript": "javascript", "TypeScript": "typescript"}


def lang_icon(name):
    return LANG_ICONS.get(name, "code")


def pixel_icon(name, cx, cy, size, color=None, cell=None):
    """Icon from its square bitmap (20x20, or finer for detailed logos); runs of lit cells merge into one rect per row."""
    color = color or INK  # resolved per call, so the active theme applies
    grid = PIXELS[name]
    n = math.isqrt(len(grid) * 4)  # each row is n bits as n/4 hex digits
    if cell:  # explicit cell size, for icons drawn at a fixed pixel scale
        size = cell * n
    else:
        size = max(1, round(size / 20)) * 20  # whole pixels on the 20 grid; finer grids fill the same box
        cell = size / n
    x0, y0 = round(cx - size / 2), round(cy - size / 2)
    d = []
    w = n // 4
    for row in range(n):
        bits = int(grid[row * w:row * w + w], 16)
        col = 0
        while col < n:
            if bits >> (n - 1 - col) & 1:
                start = col
                while col < n and bits >> (n - 1 - col) & 1:
                    col += 1
                d.append(f"M{x0 + start * cell:.2f} {y0 + row * cell:.2f}h{(col - start) * cell:.2f}v{cell:.2f}h{-(col - start) * cell:.2f}Z")
            col += 1
    return f'<path d="{"".join(d)}" fill="{color}"/>'


def icon(slug, cx, cy, size, fill=None):
    fill = fill or INK  # resolved per call, so the active theme applies
    return pixel_icon(slug, cx, cy, size * 1.15, fill)


def line_icon(name, cx, cy, size, color=None):
    color = color or INK  # resolved per call, so the active theme applies
    return pixel_icon(name, cx, cy, size * 1.1, color)


def any_icon(name, cx, cy, size, color=None):
    color = color or INK  # resolved per call, so the active theme applies
    return pixel_icon(name, cx, cy, size * 1.1, color)


EDGE = "#3a3a42"  # common-card border; holo foil is kept for the hero and holo rare repos


def frame(w, h, rx=18, border=12, fill=None):
    """Same anatomy as a common repo card: plain border, dark inner face."""
    fill = fill or EDGE  # resolved per call, so the active theme applies
    if border == 0:  # quiet variant: dark face with a hairline edge
        return (f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="{rx}" fill="{PANEL}" '
                f'stroke="{EDGE}" stroke-width="1.5"/>')
    return (f'<rect width="{w}" height="{h}" rx="{rx}" fill="{fill}"/>'
            f'<rect x="{border}" y="{border}" width="{w - 2 * border}" height="{h - 2 * border}" rx="{rx - 7}" fill="{PANEL}"/>')


def card_head(w, title, meta, b=12):
    return (t(b + 14, b + 34, title, 22, "", "start", 800, 'letter-spacing="-.3"')
            + t(w - b - 14, b + 33, meta, 13, "pink", "end", 800))


def abilities(now):
    W, b = (400 if MOBILE else 1000), 12
    p = PROFILE
    RH = 82 if MOBILE else 64  # phones: description wraps to two lines
    H = 70 + len(p["abilities"]) * RH + 8
    out = [card_head(W, "Abilities", f"{len(p['abilities'])} moves")]
    y = 72
    for i, (name, desc, ico) in enumerate(p["abilities"]):
        tile = (f'<rect x="{b + 14}" y="{y + 10}" width="42" height="42" rx="10" fill="{WELL}" stroke="{EDGE}"/>'
                + pixel_icon(ico, b + 35, y + 31, 0, PINK, cell=2))  # 16x16 icons, 2px pixels, in the 42px tile
        tx = b + 14 + 42 + 18
        out.append(f'<g class="in" style="animation-delay:{.1 + i * .08:.2f}s">' + tile
                   + t(tx, y + 26, name, 17, "", "start", 800) + "".join(t(tx, y + 45 + k * 18, ln, 13.5, "dim") for k, ln in enumerate(wrap(desc, 38, 2) if MOBILE else [desc])) + "</g>")
        if i < len(p["abilities"]) - 1:
            out.append(f'<line x1="{b + 14}" y1="{y + RH - 2}" x2="{W - b - 14}" y2="{y + RH - 2}" stroke="{LINE}"/>')
        y += RH
    return svg(W, H, "".join(out), "", "What I work on and areas of expertise")


def stack(now):
    """The stack as logos in pastel, a pastel dot between each, names underneath with a short
    underline in the logo's colour. Colours cycle through the foil. Phones get rows of four."""
    items = PROFILE["stack"]
    W, box, per = (400, 64, 4) if MOBILE else (1000, 88, len(items))
    step = W / per
    row_h = box + 70
    pal = ACCENTS
    out = []
    for i, (name, slug) in enumerate(items):
        c = pal[i % len(pal)]
        row, col = divmod(i, per)
        in_row = min(per, len(items) - row * per)
        cx = (W - in_row * step) / 2 + step * (col + .5)  # short last row is centred
        cy = 8 + box / 2 + row * row_h
        bot = cy + box / 2
        dot = (f'<rect x="{cx - step / 2 - 3:.1f}" y="{cy - 3:.1f}" width="6" height="6" fill="{c}"/>' if col else "")
        out.append(f'<g class="in" style="animation-delay:{.05 + i * .05:.2f}s">' + dot
                   + icon(slug, cx, cy, 40 if MOBILE else 52, c)
                   + t(f"{cx:.1f}", bot + 34, name, 15, "", "middle", 800)
                   + f'<rect x="{cx - 22:.1f}" y="{bot + 48:.1f}" width="44" height="3" fill="{c}"/>'
                   + "</g>")
    rows = -(-len(items) // per)
    return svg(W, (rows - 1) * row_h + box + 8 + 56 + 16, "".join(out), "", "Tech stack: " + ", ".join(n for n, _ in items))  # +16: room before the next section


def link_card(name, sub, slug, i, n):
    """No box, like the other sections: big logo, name and handle beside it, a small arrow right after the name."""
    W, H = 320, 120
    name_w = text_width(name, 19, -.3) + 6 + sprite_width(11)  # name + arrow
    sub_w = text_width(sub, 12)
    x0 = (W - (64 + 20 + max(name_w, sub_w))) / 2  # logo + gap + text, centred in the card
    tx, ty = x0 + 84, H / 2 - 1  # name baseline; name + handle centre on the logo
    body = (icon(slug, x0 + 32, H / 2, 64)
            + t(tx, ty, name, 19, "", "start", 800, 'letter-spacing="-.3"')
            + t(tx, ty + 18, sub, 12, "dim")
            + sprite("arrow", tx + name_w - sprite_width(11), ty, 11, PINK))
    return svg(W, H, f'<g class="in" style="animation-delay:{i * .1:.2f}s">{body}</g>', "", f"{name}: {sub}")


# ── readme ───────────────────────────────────────────────────────────────────
def readme(user, cards, d):
    login = user["login"]
    site = user.get("websiteUrl") or f"https://github.com/{login}"
    rows = []
    for k in range(0, len(cards), 3):
        rows.append("\n".join(f'  <a href="{c["url"]}"><img src="{d}/{c["file"]}" width="32%" '
                              f'alt="{escape(shown(c["name"]))}: {escape(c["description"])}"/></a>' for c in cards[k:k + 3]))
    grid = "\n</p>\n<p align=\"center\">\n".join(rows)
    links = "\n".join(f'  <a href="{url}"><img src="{d}/link-{name.lower()}.svg" width="32%" alt="{name}: {escape(sub)}"/></a>'
                      for name, url, sub, _ in PROFILE["links"])
    return themed(f"""<!-- Generated by scripts/profile.py. Edit the script, not this file. -->
<a href="{site}"><img src="{d}/hero.svg" width="100%" alt="{escape(user.get('name') or login)}: holographic profile card with contribution stats."/></a>

<p align="center">
{links}
</p>

<img src="{d}/abilities.svg" width="100%" alt="What I work on: Minecraft, Web, APIs, Bots, Automations, Security. Areas of expertise."/>

<p align="center">
{grid}
</p>

<img src="{d}/stack.svg" width="100%" alt="Tech stack."/>

<img src="{d}/pulls.svg" width="100%" alt="Recent public GitHub activity."/>
""")


# ── themes ───────────────────────────────────────────────────────────────────
# Every image is rendered twice: dark into dist/, light into dist/light/. The README shows one per
# GitHub theme (see themed()). ACCENTS are the foil pastels where they are drawn as ink (logos, dots,
# card art); on a light page they need more depth to read. The foil itself stays the same.
THEMES = {
    "dark": {"INK": INK, "DIM": DIM, "CARD": CARD, "LINE": LINE, "PANEL": PANEL, "PINK": PINK, "EDGE": EDGE,
             "WELL": "#1c1c22", "STAR": "#ffffff", "ACCENTS": FOIL[:-1]},
    "light": {"INK": "#24212c", "DIM": "#6b6679", "CARD": "#efecf5", "LINE": "#e1dcea", "PANEL": "#f7f5fb",
              "PINK": "#c8378a", "EDGE": "#d6d0e2", "WELL": "#ebe7f2", "STAR": "#c9c2d8",
              "ACCENTS": ["#e0559f", "#2f9fd0", "#c99a00", "#8a6cf0"]},
}
WELL, STAR, ACCENTS = THEMES["dark"]["WELL"], THEMES["dark"]["STAR"], THEMES["dark"]["ACCENTS"]


def use_theme(name):
    globals().update(THEMES[name])


def themed(text):
    """Pair each dist image with its dist/light copy, tagged #gh-dark-mode-only / #gh-light-mode-only, and wrap
    each in a <picture> that switches to the phone layout in <folder>/mobile on narrow screens.

    GitHub's own CSS hides a link ending in one of those tags by the theme picked in GitHub's settings.
    A <picture> colour-scheme query would follow the system setting instead, so the theme stays on the tags
    and the <picture> only switches on width. The tag always goes on a link's href: images that
    have none get a link to themselves, as GitHub would add (it doesn't for one inside a <picture>)."""
    phone = '<source media="(max-width: 700px)" srcset="{}"/>'

    def pic(folder, f, attrs):
        return f'<picture>{phone.format(f"{folder}/mobile/{f}")}<img src="{folder}/{f}" {attrs}/></picture>'

    text = re.sub(r'(?<!">)<img src="([^"]+)/([^"/]+\.svg)" ([^>]*)/>',
                  lambda m: f'<a href="{m[1]}/{m[2]}#gh-dark-mode-only">{pic(m[1], m[2], m[3])}</a>'
                            f'<a href="{m[1]}/light/{m[2]}#gh-light-mode-only">{pic(f"{m[1]}/light", m[2], m[3])}</a>', text)
    return re.sub(r'<a href="([^"]+)"><img src="([^"]+)/([^"/]+\.svg)" ([^>]*)/></a>',
                  lambda m: f'<a href="{m[1]}#gh-dark-mode-only">{pic(m[2], m[3], m[4])}</a>'
                            f'<a href="{m[1]}#gh-light-mode-only">{pic(f"{m[2]}/light", m[3], m[4])}</a>', text)


# ── main ─────────────────────────────────────────────────────────────────────
def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    login, out = sys.argv[1], Path(sys.argv[2])
    token = os.environ.get("GITHUB_TOKEN") or sys.exit("GITHUB_TOKEN is required")
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    user, events = fetch(login, token, now)
    repos = [r for r in user["repositories"]["nodes"]
             if not r["isFork"] and not r["isArchived"] and r["name"] not in SKIP
             and r["name"].lower() != login.lower()]
    days = [d for w in user["contributionsCollection"]["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    deck = sorted(sorted(repos, key=lambda r: r["pushedAt"], reverse=True),
                  key=lambda r: -r["stargazerCount"])[:MAX_CARDS]

    if out.exists():
        for old in out.rglob("*.svg"):
            old.unlink()
        for sub in sorted((p for p in out.rglob("*") if p.is_dir()), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()
    global MOBILE
    for theme, base in (("light", out / "light"), ("dark", out)):
        use_theme(theme)
        for MOBILE, folder in ((True, base / "mobile"), (False, base)):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "hero.svg").write_text(hero(user, repos, days, now), encoding="utf-8")
            (folder / "pulls.svg").write_text(pulls(events, now), encoding="utf-8")
            for fname, content in (("abilities.svg", abilities(now)), ("stack.svg", stack(now))):
                (folder / fname).write_text(content, encoding="utf-8")
            for i, (name, _, sub, slug) in enumerate(PROFILE["links"]):
                card = link_mini(name, slug, i) if MOBILE else link_card(name, sub, slug, i, len(PROFILE["links"]))
                (folder / f"link-{name.lower()}.svg").write_text(card, encoding="utf-8")
            cards = []
            for i, repo in enumerate(deck):
                fname = f"card-{i + 1}.svg"
                card = mini_card(i, repo) if MOBILE else repo_card(i, len(deck), repo, now)
                (folder / fname).write_text(card, encoding="utf-8")
                cards.append({"file": fname, "name": repo["name"], "url": repo["url"], "description": repo["description"] or ""})
    Path("README.md").write_text(readme(user, cards, out.as_posix()), encoding="utf-8")
    print(f"rendered {len(cards)} cards for {login} at {now.isoformat()}")


if __name__ == "__main__":
    main()
