"""Draws three 1024x768 screen concepts as SVG. All art is original."""
import math
import pathlib

OUT = pathlib.Path(__file__).parent
F = 'font-family="Verdana, DejaVu Sans, sans-serif"'


def t(x, y, s, size, fill, anchor="start", weight="400"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}" {F}>{s}</text>'


def reel(cx, cy, pack, hub, tape, face, spin, spokes=6):
    s = f'<circle cx="{cx}" cy="{cy}" r="{pack}" fill="{tape}"/>'
    for r in range(int(hub) + 8, int(pack), 7):
        s += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#fff" stroke-opacity=".06"/>'
    s += f'<circle cx="{cx}" cy="{cy}" r="{hub}" fill="{face}"/>'
    s += f'<circle cx="{cx}" cy="{cy}" r="{hub * .62}" fill="#0a0d12"/>'
    for i in range(spokes):
        a = math.radians(spin + i * 360 / spokes)
        x1, y1 = cx + math.cos(a) * hub * .62, cy + math.sin(a) * hub * .62
        x2, y2 = cx + math.cos(a) * hub * .38, cy + math.sin(a) * hub * .38
        s += f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{face}" stroke-width="{max(3, hub * .2):.1f}" stroke-linecap="round"/>'
    return s


def keys(y, items, ink, dim):
    s, x = "", 40
    for k, label in items:
        s += f'<circle cx="{x + 18}" cy="{y - 9}" r="18" fill="none" stroke="{ink}" stroke-width="2"/>'
        s += t(x + 18, y - 2, k, 18, ink, "middle", "700") + t(x + 46, y - 2, label, 20, dim)
        x += 46 + len(label) * 13 + 34
    return s


def a():
    bg, ink, dim, lime = "#101624", "#eef3fb", "#93a3bd", "#c6f04d"
    s = f'<rect width="1024" height="768" fill="{bg}"/>'
    s += t(40, 58, "Den", 28, ink, weight="700") + t(112, 58, "Denon, HEOS", 22, dim)
    s += t(984, 58, "Volume 32", 22, ink, "end")
    s += '<rect x="92" y="96" width="840" height="470" rx="26" fill="#26324c" stroke="#6f86b6" stroke-width="3"/>'
    s += '<path d="M250 566 L290 484 H734 L774 566 Z" fill="#1c263c" stroke="#6f86b6" stroke-width="2"/>'
    for x in (330, 430, 594, 694):
        s += f'<circle cx="{x}" cy="530" r="11" fill="{bg}"/>'
    for x, y in ((122, 126), (902, 126), (122, 536), (902, 536)):
        s += f'<circle cx="{x}" cy="{y}" r="9" fill="#141c2e"/><line x1="{x - 5}" y1="{y - 5}" x2="{x + 5}" y2="{y + 5}" stroke="#6f86b6" stroke-width="2"/>'
    s += f'<rect x="150" y="128" width="724" height="112" rx="10" fill="#eef3fb"/><rect x="150" y="226" width="724" height="14" fill="{lime}"/>'
    s += t(176, 178, "Track title goes here", 36, "#101624", weight="700") + t(176, 212, "Artist, album", 22, "#43506a")
    s += t(850, 190, "A", 44, "#101624", "end", "700")
    s += '<rect x="214" y="262" width="596" height="206" rx="103" fill="#0d1320"/>'
    s += '<clipPath id="ca"><rect x="214" y="262" width="596" height="206" rx="103"/></clipPath><g clip-path="url(#ca)">'
    s += reel(340, 365, 92, 42, "#5a463e", "#eef3fb", 12) + reel(684, 365, 64, 42, "#5a463e", "#eef3fb", 40) + '</g>'
    s += f'<rect x="92" y="604" width="840" height="10" rx="5" fill="#26324c"/><rect x="92" y="604" width="294" height="10" rx="5" fill="{lime}"/>'
    s += t(92, 650, "1:24", 24, ink) + t(932, 650, "3:58", 24, dim, "end")
    return s + keys(730, [("A", "Pause"), ("L", "Back"), ("R", "Next"), ("Y", "Search"), ("X", "Speakers")], ink, dim)


def b():
    bg, ink, dim, hot = "#0e1b1a", "#eaf6f1", "#86a39a", "#ffb02e"
    s = f'<rect width="1024" height="768" fill="{bg}"/>'
    s += t(40, 74, "Track title goes here", 44, ink, weight="700") + t(40, 112, "Artist, album", 24, dim)
    s += '<path d="M70 270 L800 170 L970 410 L210 540 Z" fill="#1e3732"/>'
    s += '<path d="M70 270 L210 540 L210 576 L70 306 Z" fill="#0a1413"/><path d="M210 540 L970 410 L970 446 L210 576 Z" fill="#132320"/>'
    s += '<path d="M280 420 L430 500 L622 468 L760 350" fill="none" stroke="#c07a48" stroke-width="10" stroke-linejoin="round"/>'
    for cx, cy, p in ((320, 352, 118), (712, 290, 80)):
        s += f'<g transform="translate({cx} {cy}) skewX(14) scale(1 .6)"><circle cx="0" cy="30" r="{p}" fill="#050b0a"/>' + reel(0, 0, p, 40, "#7a4a2c", "#eaf6f1", 20) + '</g>'
    for x, y in ((430, 506), (622, 474)):
        s += f'<rect x="{x - 13}" y="{y - 54}" width="26" height="56" fill="#b9ccc5"/><ellipse cx="{x}" cy="{y + 2}" rx="13" ry="6" fill="#b9ccc5"/><ellipse cx="{x}" cy="{y - 54}" rx="13" ry="6" fill="#fff"/>'
    s += f'<rect x="490" y="436" width="72" height="62" rx="6" fill="{hot}"/>' + t(526, 475, "1:24", 22, "#241500", "middle", "700")
    y = 644
    s += f'<line x1="70" y1="{y}" x2="954" y2="{y}" stroke="{hot}" stroke-width="6" stroke-dasharray="10 14"/>'
    for x, top, sub in ((40, "BBC Sounds", "where it comes from"), (387, "Music Assistant", "playing, 3 to go"), (734, "Den", "volume 32")):
        edge = hot if x == 734 else "#3a5b53"
        s += f'<rect x="{x}" y="{y - 44}" width="250" height="84" rx="14" fill="#1b302c" stroke="{edge}" stroke-width="3"/>'
        s += t(x + 125, y - 6, top, 24, ink, "middle", "700") + t(x + 125, y + 24, sub, 19, dim, "middle")
    return s + keys(744, [("A", "Pause"), ("L", "Back"), ("R", "Next"), ("Y", "Search"), ("X", "Speakers")], ink, dim)


def c():
    bg, ink, dim = "#1a1422", "#f6f0fa", "#a798b5"
    cols = ["#ff6b5e", "#3fb8af", "#f4c95d", "#8f7ae5", "#5aa9e6", "#ec7fb1"]
    s, x = f'<rect width="1024" height="768" fill="{bg}"/>', 40
    for i, n in enumerate(("Recent", "Playlists", "Radio", "Albums", "Artists")):
        on, w = i == 2, len(n) * 15 + 36
        if on:
            s += f'<rect x="{x}" y="24" width="{w}" height="48" rx="24" fill="{ink}"/>'
        s += t(x + w / 2, 56, n, 23, bg if on else dim, "middle", "700" if on else "400")
        x += w + 14
    y = 92
    for i in range(6):
        on = i == 2
        h, dx = (104, 0) if on else (66, 46)
        s += f'<rect x="{40 + dx}" y="{y}" width="{944 - dx}" height="{h}" rx="8" fill="{cols[i]}"/>'
        s += f'<rect x="{40 + dx}" y="{y}" width="14" height="{h}" fill="#000" opacity=".25"/><rect x="860" y="{y}" width="124" height="{h}" rx="8" fill="#fff" opacity=".28"/>'
        s += t(82 + dx, y + (50 if on else 42), f"Station name {i + 1}", 36 if on else 25, "#180f20", weight="700")
        if on:
            s += t(82, y + 84, "RadioBrowser", 21, "#180f20")
        s += t(922, y + h / 2 + 8, "LIVE", 20, "#180f20", "middle", "700")
        y += h + 9
    s += '<rect x="0" y="600" width="1024" height="168" fill="#251c30"/>'
    s += '<rect x="40" y="616" width="112" height="76" rx="8" fill="#f6f0fa"/>' + reel(72, 656, 20, 10, "#5b4636", "#f6f0fa", 0, 3) + reel(122, 656, 14, 10, "#5b4636", "#f6f0fa", 20, 3)
    s += t(176, 648, "Track title goes here", 26, ink, weight="700") + t(176, 680, "Playing on this Brick", 21, dim) + t(984, 648, "1:24", 24, ink, "end")
    return s + keys(744, [("A", "Play"), ("B", "Back"), ("Y", "Search"), ("X", "Speakers")], ink, dim)


for k, fn in (("a", a), ("b", b), ("c", c)):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 768" width="1024" height="768">{fn()}</svg>'
    (OUT / f"concept-{k}.svg").write_text(svg, encoding="utf-8")
