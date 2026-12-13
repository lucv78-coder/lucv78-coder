#!/usr/bin/env python3
"""Génère les visuels SVG du profil GitHub, dans la DA « nuit et bleu électrique » de lvt-dev.fr.

Chaque visuel existe en deux thèmes (sombre et clair), choisis par le README selon le thème
GitHub du visiteur. Les polices du site (Plus Jakarta Sans, JetBrains Mono, SIL OFL) sont
intégrées en sous-ensembles WOFF2 ; les images et logos sont intégrés en données, car un SVG
affiché comme image ne peut rien charger d'extérieur.

Usage : python tools/build.py   (écrit dans assets/)
Dépendances : fonttools, brotli, Pillow.
"""
from __future__ import annotations

import base64
import html
import io
import pathlib

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "src"
OUT = ROOT / "assets"

FONT_SANS = SRC / "fonts" / "plus-jakarta-sans-latin-wght-normal.woff2"
FONT_MONO = SRC / "fonts" / "jetbrains-mono-latin-wght-normal.woff2"

# Jetons repris de assets/css/style.css du site (décembre 2026).
THEMES = {
    "dark": dict(
        bg="#0a0e1a", surface="#10172a", head="#141d36", tile="#f4f7fb",
        ink="#e9eef8", muted="#9da9c2", line="#243049",
        accent="#5b8cff", accent_soft="#142350", cyan="#38d5ec", vivid="#22d3ee",
        action="#2563ff", grid="#6e96ff", grid_op=0.09, fx=1.0,
        border="#5b8cff", border_op=0.30, frame="#0a0e1a", pill="#f4f7fb", pill_ink="#0b1426",
        shadow="#000000", shadow_op=0.45,
    ),
    "light": dict(
        bg="#f4f7fb", surface="#ffffff", head="#eaf1fb", tile="#ffffff",
        ink="#0b1426", muted="#4b5875", line="#d6ddea",
        accent="#1f55e6", accent_soft="#e6edff", cyan="#0b7285", vivid="#0891b2",
        action="#2563ff", grid="#2563ff", grid_op=0.08, fx=0.6,
        border="#1f55e6", border_op=0.22, frame="#eef2f7", pill="#ffffff", pill_ink="#0b1426",
        shadow="#0b1426", shadow_op=0.14,
    ),
}

# La « faille » du personnage reste sombre en mode clair, comme sur le site.
RIFT = dict(bg="#060912", grid="#5b8cff", fill="#2563ff", stroke="#22d3ee", ring="#22d3ee")

REDUCED = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"


def esc(text: str) -> str:
    return html.escape(text, quote=True)


# --------------------------------------------------------------------------- polices

_FONT_CACHE: dict = {}


def _metrics(path: pathlib.Path, weight: int):
    key = (path, weight)
    if key not in _FONT_CACHE:
        font = TTFont(path)
        if "fvar" in font:
            font = instancer.instantiateVariableFont(font, {"wght": weight})
        _FONT_CACHE[key] = (font.getBestCmap(), font["hmtx"].metrics, font["head"].unitsPerEm)
    return _FONT_CACHE[key]


def measure(text: str, size: float, weight: int = 400, mono: bool = False, ls: float = 0.0) -> float:
    """Largeur approchée (sans crénage), letter-spacing ls en em."""
    cmap, hmtx, upm = _metrics(FONT_MONO if mono else FONT_SANS, weight)
    adv = 0
    for ch in text:
        glyph = cmap.get(ord(ch))
        adv += hmtx[glyph][0] if glyph else upm * 0.55
    return adv / upm * size + ls * size * len(text)


def font_b64(path: pathlib.Path, chars: set[str]) -> str:
    font = TTFont(path)
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]
    options.notdef_outline = True
    sub = subset.Subsetter(options)
    sub.populate(text="".join(sorted(chars | {" "})))
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


# --------------------------------------------------------------------------- images

def image_uri(name: str, width: int, crop=None, quality: int = 74) -> str:
    im = Image.open(SRC / "img" / name)
    if crop:
        im = im.crop(crop)
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def logo_uri(name: str) -> str:
    path = SRC / "logos" / name
    data = base64.b64encode(path.read_bytes()).decode()
    mime = "image/svg+xml" if path.suffix == ".svg" else "image/webp"
    return f"data:{mime};base64,{data}"


def crop_169(name: str) -> tuple[int, int, int, int]:
    """Recadrage 16/9 calé en haut."""
    w, h = Image.open(SRC / "img" / name).size
    target = round(w * 9 / 16)
    return (0, 0, w, min(h, target))


# --------------------------------------------------------------------------- document SVG

class Doc:
    def __init__(self, w: int, h: int, title: str, theme: str):
        self.w, self.h, self.title = w, h, title
        self.t = THEMES[theme]
        self.theme = theme
        self.defs: list[str] = []
        self.body: list[str] = []
        self.css: list[str] = []
        self.sans: set[str] = set()
        self.mono: set[str] = set()
        self._uid = 0

    def uid(self, prefix: str) -> str:
        self._uid += 1
        return f"{prefix}{self._uid}"

    def add(self, *parts: str) -> None:
        self.body.extend(parts)

    def text(self, x, y, parts, size, weight=400, fill=None, mono=False, ls=None,
             anchor="start", cls="", extra="") -> str:
        """parts : texte, ou liste de (texte, couleur|None, graisse|None)."""
        if isinstance(parts, str):
            parts = [(parts, None, None)]
        target = self.mono if mono else self.sans
        spans = []
        for txt, color, wgt in parts:
            target.update(txt)
            attrs = ""
            if color:
                attrs += f' fill="{color}"'
            if wgt:
                attrs += f' font-weight="{wgt}"'
            spans.append(f"<tspan{attrs}>{esc(txt)}</tspan>" if attrs else esc(txt))
        classes = ("m " if mono else "s ") + cls
        ls_attr = f' letter-spacing="{ls * size:.2f}"' if ls else ""
        anchor_attr = f' text-anchor="{anchor}"' if anchor != "start" else ""
        return (f'<text class="{classes.strip()}" x="{x:.1f}" y="{y:.1f}" font-size="{size}" '
                f'font-weight="{weight}" fill="{fill or self.t["ink"]}"{ls_attr}{anchor_attr}{extra}>'
                f'{"".join(spans)}</text>')

    def render(self) -> str:
        faces = []
        if self.sans:
            faces.append("@font-face{font-family:'LVT Sans';font-weight:200 800;"
                         f"src:url(data:font/woff2;base64,{font_b64(FONT_SANS, self.sans)}) format('woff2')}}")
        if self.mono:
            faces.append("@font-face{font-family:'LVT Mono';font-weight:400 800;"
                         f"src:url(data:font/woff2;base64,{font_b64(FONT_MONO, self.mono)}) format('woff2')}}")
        css = ("".join(faces)
               + ".s{font-family:'LVT Sans','Plus Jakarta Sans','Segoe UI',system-ui,sans-serif}"
               + ".m{font-family:'LVT Mono','JetBrains Mono',Consolas,'SF Mono',monospace}"
               + "".join(self.css) + REDUCED)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
                f'width="{self.w}" height="{self.h}" role="img" aria-labelledby="title">'
                f'<title id="title">{esc(self.title)}</title><style>{css}</style>'
                f'<defs>{"".join(self.defs)}</defs>{"".join(self.body)}</svg>')


# --------------------------------------------------------------------------- motifs

def cut_path(x, y, w, h, corner: str, c: float) -> str:
    pts = {
        "tl": [(x + c, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y + c)],
        "tr": [(x, y), (x + w - c, y), (x + w, y + c), (x + w, y + h), (x, y + h)],
        "br": [(x, y), (x + w, y), (x + w, y + h - c), (x + w - c, y + h), (x, y + h)],
        "bl": [(x, y), (x + w, y), (x + w, y + h), (x + c, y + h), (x, y + h - c)],
    }[corner]
    return "M" + "L".join(f"{px:.1f} {py:.1f}" for px, py in pts) + "Z"


def cut_line(x, y, w, h, corner: str, c: float):
    return {
        "tl": (x, y + c, x + c, y),
        "tr": (x + w - c, y, x + w, y + c),
        "br": (x + w, y + h - c, x + w - c, y + h),
        "bl": (x + c, y + h, x, y + h - c),
    }[corner]


def corner_point(x, y, w, h, corner: str):
    return {"tl": (x, y), "tr": (x + w, y), "br": (x + w, y + h), "bl": (x, y + h)}[corner]


def grid_pattern(doc: Doc, step: int, ox: float = 0, oy: float = 0, color=None, opacity=None) -> str:
    pid = doc.uid("grid")
    t = doc.t
    doc.defs.append(
        f'<pattern id="{pid}" width="{step}" height="{step}" patternUnits="userSpaceOnUse" x="{ox}" y="{oy}">'
        f'<path d="M{step} 0H0V{step}" fill="none" stroke="{color or t["grid"]}" '
        f'stroke-opacity="{opacity if opacity is not None else t["grid_op"]}" stroke-width="1"/></pattern>')
    return pid


def radial_mask(doc: Doc, cx, cy, rx, ry, inner=1.0, outer=0.0, mid=None) -> str:
    gid, mid_id = doc.uid("rg"), doc.uid("mask")
    stops = f'<stop offset="0" stop-color="#fff" stop-opacity="{inner}"/>'
    if mid:
        stops += f'<stop offset="{mid[0]}" stop-color="#fff" stop-opacity="{mid[1]}"/>'
    stops += f'<stop offset="1" stop-color="#fff" stop-opacity="{outer}"/>'
    doc.defs.append(
        f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{cx}" cy="{cy}" r="{rx}" '
        f'gradientTransform="translate({cx} {cy}) scale(1 {ry / rx:.4f}) translate({-cx} {-cy})">{stops}</radialGradient>'
        f'<mask id="{mid_id}" maskUnits="userSpaceOnUse" x="0" y="0" width="{doc.w}" height="{doc.h}">'
        f'<rect width="{doc.w}" height="{doc.h}" fill="url(#{gid})"/></mask>')
    return mid_id


def glow(doc: Doc, cx, cy, r, color, opacity) -> str:
    gid = doc.uid("glow")
    doc.defs.append(
        f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{cx}" cy="{cy}" r="{r}">'
        f'<stop offset="0" stop-color="{color}" stop-opacity="{opacity}"/>'
        f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient>')
    return gid


def grid_card(doc: Doc, x, y, w, h, corner="tr", c=28, step=32, glow_r=None):
    """Carte générique du site : quadrillage qui s'efface depuis le coin coupé, lueur bleue, diagonale cyan."""
    t = doc.t
    clip = doc.uid("clip")
    shape = cut_path(x, y, w, h, corner, c)
    doc.defs.append(f'<clipPath id="{clip}"><path d="{shape}"/></clipPath>')
    px, py = corner_point(x, y, w, h, corner)
    pid = grid_pattern(doc, step, x, y, opacity=t["grid_op"] * 2.2)
    mask = radial_mask(doc, px, py, max(w, h) * 0.95, max(w, h) * 0.95, inner=1, outer=0.12)
    gl = glow(doc, px, py, glow_r or max(w, h) * 0.55, t["action"], 0.30 * t["fx"])
    x1, y1, x2, y2 = cut_line(x, y, w, h, corner, c)
    doc.add(
        f'<g clip-path="url(#{clip})"><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{t["surface"]}"/>'
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#{pid})" mask="url(#{mask})"/>'
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#{gl})"/></g>'
        f'<path d="{shape}" fill="none" stroke="{t["border"]}" stroke-opacity="{t["border_op"]}" stroke-width="1.2"/>'
        f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{t["vivid"]}" stroke-width="2" stroke-linecap="square"/>')


def lit_cell(doc: Doc, x, y, size, cls="", strength=1.0, style=""):
    t = doc.t
    style_attr = f' style="{style}"' if style else ""
    return (f'<rect class="{cls}" x="{x + 0.5:.1f}" y="{y + 0.5:.1f}" width="{size - 1}" height="{size - 1}" '
            f'fill="{t["action"]}" fill-opacity="{0.22 * strength * t["fx"]:.3f}" stroke="{t["vivid"]}" '
            f'stroke-opacity="{0.55 * strength:.2f}" stroke-width="1.2"{style_attr}/>').replace('class="" ', "")


def icon(path_d: str, x, y, size, color, width=1.8) -> str:
    s = size / 24
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({s:.4f})" fill="none" stroke="{color}" '
            f'stroke-width="{width / s:.2f}" stroke-linecap="round" stroke-linejoin="round">'
            + "".join(f'<path d="{d}"/>' if not d.startswith("circle") else
                      '<circle cx="{}" cy="{}" r="{}"/>'.format(*d.split()[1:]) for d in path_d.split("|"))
            + "</g>")


ICONS = {
    "besoins": "circle 11 11 6|m20 20-4.5-4.5",
    "plan": "M6 3h8l4 4v14H6z|M14 3v4h4M9 12h6M9 16h6",
    "previsionnel": "M4 18l5-5 4 3 7-8|M15 8h5v5",
    "reprise": "circle 8 15 4|m11 12 8-8M16 7l2 2M14 9l2 2",
    "suivi": "M20 12a8 8 0 1 1-2.3-5.6|M20 4v5h-5",
    "fusee": "M9 15 6 12l6-8c2.5-1 5-1 7 1s2 4.5 1 7l-8 6z|M6 12H3l3-3h3M12 18v3l3-3v-3|circle 15 9 1.5",
    "ampoule": "M9 18h6M10 21h4|M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
    "formation": "M3 4h18M5 4v11h14V4M12 15v5M8 20h8",
    "equipe": "circle 9 8 3|M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6|circle 17 9 2.5|M16 14c2.8 0 5 2.2 5 5",
    "etincelle": "M12 3c.6 4.6 2.4 6.4 8 9-5.6 2.6-7.4 4.4-8 9-.6-4.6-2.4-6.4-8-9 5.6-2.6 7.4-4.4 8-9z|M19 3v3M17.5 4.5h3",
    "code": "m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14",
}


# --------------------------------------------------------------------------- bannière

def build_hero(theme: str) -> str:
    W, H = 1200, 500
    doc = Doc(W, H, "lvt.dev — Je vous conseille en innovation & IA. Je conseille, je forme, je construis. "
                    "Luc Van Tan, lvt-dev.fr", theme)
    t = doc.t
    doc.css.append(
        "@keyframes cell{0%,100%{opacity:0}18%,46%{opacity:1}64%{opacity:0}}"
        ".cell{opacity:0;animation:cell 7.5s ease-in-out infinite}"
        "@keyframes run{from{transform:translateX(0)}to{transform:translateX(1500px)}}"
        ".run{animation:run 7s linear infinite}"
        "@keyframes runy{from{transform:translateY(0)}to{transform:translateY(760px)}}"
        ".runy{animation:runy 6s linear infinite}"
        "@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-7px)}}"
        ".float{animation:float 7s ease-in-out infinite}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        ".orbit{transform-origin:950px 250px;animation:spin 90s linear infinite}"
        "@keyframes split{0%,80%,100%{transform:scale(1);opacity:0}84%{transform:scale(1.035);opacity:.9}"
        "88%{transform:scale(1.06);opacity:0}}"
        ".split{transform-origin:950px 250px;opacity:0;animation:split 3.8s ease-out infinite}"
        "@keyframes gl{0%,84%{opacity:0;transform:none}85%{opacity:1;transform:translateX(-5px)}"
        "87%{opacity:1;transform:translateX(4px)}89%{opacity:0}93%{opacity:1;transform:translateX(-3px)}"
        "94%,100%{opacity:0;transform:none}}"
        ".gl{opacity:0;animation:gl 5.2s steps(1) infinite}"
        ".gl2{animation-delay:.04s}"
        "@keyframes jit{0%,84%,95%,100%{transform:none}86%{transform:translateX(2px)}88%{transform:translateX(-1px)}}"
        ".jit{animation:jit 5.2s steps(1) infinite}"
        "@keyframes beat{0%,100%{opacity:.55}50%{opacity:1}}"
        ".beat{animation:beat 2.4s ease-in-out infinite}")

    # Fond et quadrillage de 64 px
    clip = doc.uid("clip")
    shape = cut_path(0.5, 0.5, W - 1, H - 1, "bl", 34)
    doc.defs.append(f'<clipPath id="{clip}"><path d="{shape}"/></clipPath>')
    ox, oy = 24, 26
    pid = grid_pattern(doc, 64, ox, oy)
    mask = radial_mask(doc, 640, 230, 760, 400, inner=1, outer=0.05, mid=(0.6, 0.85))
    doc.add(f'<g clip-path="url(#{clip})"><rect width="{W}" height="{H}" fill="{t["bg"]}"/>'
            f'<g mask="url(#{mask})"><rect width="{W}" height="{H}" fill="url(#{pid})"/>')
    cells = [(10, 0, 0.0, 1), (9, 6, -2.2, 1), (17, 1, -4.1, 1), (16, 6, -5.6, 1), (12, 6, -1.1, 0.8),
             (8, 0, -6.4, 0.8), (17, 4, -0.6, 1), (6, 0, -3.3, 0.8)]
    for col, row, delay, s in cells:
        doc.add(lit_cell(doc, ox + col * 64, oy + row * 64, 64, "cell", s, f"animation-delay:{delay}s"))
    # cases fixes, visibles aussi sans animation
    for col, row in [(13, 6), (5, 0)]:
        doc.add(lit_cell(doc, ox + col * 64, oy + row * 64, 64, "", 0.55))
    # impulsions sur les lignes
    pg = doc.uid("pulse")
    doc.defs.append(f'<linearGradient id="{pg}"><stop offset="0" stop-color="{t["vivid"]}" stop-opacity="0"/>'
                    f'<stop offset=".85" stop-color="{t["vivid"]}" stop-opacity=".9"/>'
                    f'<stop offset="1" stop-color="#ffffff" stop-opacity="{0.95 * t["fx"]:.2f}"/></linearGradient>')
    pgv = doc.uid("pulsev")
    doc.defs.append(f'<linearGradient id="{pgv}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["vivid"]}" stop-opacity="0"/>'
                    f'<stop offset=".85" stop-color="{t["vivid"]}" stop-opacity=".9"/>'
                    f'<stop offset="1" stop-color="#ffffff" stop-opacity="{0.95 * t["fx"]:.2f}"/></linearGradient>')
    for row, delay, dur in [(0, -1.5, 8), (6, -5.0, 6.5), (3, -3.2, 9)]:
        y = oy + row * 64
        doc.add(f'<rect class="run" x="-260" y="{y - 1}" width="130" height="2" fill="url(#{pg})" '
                f'style="animation-delay:{delay}s;animation-duration:{dur}s"/>')
    for col, delay in [(14, -2.0), (4, -4.4)]:
        x = ox + col * 64
        doc.add(f'<rect class="runy" x="{x - 1}" y="-200" width="2" height="110" fill="url(#{pgv})" '
                f'style="animation-delay:{delay}s"/>')
    doc.add("</g>")

    # Logo lvt.dev
    doc.add(doc.text(72, 86, [("lvt", None, 800), (".", t["accent"], 800), ("dev", None, 400)], 36, 800, ls=-0.055))
    # Sur-titre mono
    doc.add(f'<rect x="72.5" y="140.5" width="14" height="14" fill="{t["action"]}" fill-opacity="{0.35 * t["fx"]:.2f}" '
            f'stroke="{t["vivid"]}" stroke-width="2"/>')
    doc.add(doc.text(98, 154, [("code", t["cyan"], 700), (" & projets", t["muted"], 500)], 19, 500, mono=True))
    # Titre
    doc.add(doc.text(70, 222, "Je vous conseille en", 42, 500, ls=-0.045))
    size = 88
    full = "innovation & IA"
    while measure(full, size, 800, ls=-0.05) > 640:
        size -= 1
    doc.add(doc.text(66, 308, [("innovation ", None, None), ("& IA", t["accent"], None)], size, 800, ls=-0.05))
    # Valeurs : Je conseille · Je forme · Je construis, avec rafale glitch
    values = [("Je conseille", None, None), ("  ·  ", t["accent"], None), ("Je forme", None, None),
              ("  ·  ", t["accent"], None), ("Je construis", None, None)]
    vy = 372
    c1, c2 = doc.uid("cut"), doc.uid("cut")
    doc.defs.append(f'<clipPath id="{c1}"><rect x="0" y="{vy - 24}" width="700" height="9"/>'
                    f'<rect x="0" y="{vy - 9}" width="700" height="6"/></clipPath>'
                    f'<clipPath id="{c2}"><rect x="0" y="{vy - 15}" width="700" height="7"/>'
                    f'<rect x="0" y="{vy - 2}" width="700" height="8"/></clipPath>')
    doc.add(f'<g class="jit">{doc.text(72, vy, values, 30, 700, fill=t["cyan"], ls=-0.03)}</g>')
    doc.add(f'<g clip-path="url(#{c1})"><g class="gl">{doc.text(72, vy, values, 30, 700, fill=t["vivid"], ls=-0.03)}</g></g>')
    doc.add(f'<g clip-path="url(#{c2})"><g class="gl gl2">{doc.text(72, vy, values, 30, 700, fill=t["action"], ls=-0.03)}</g></g>')
    # Adresse du site, filet et point
    lg = doc.uid("line")
    doc.defs.append(f'<linearGradient id="{lg}"><stop offset="0" stop-color="{t["vivid"]}" stop-opacity="0"/>'
                    f'<stop offset="1" stop-color="{t["vivid"]}" stop-opacity=".9"/></linearGradient>')
    doc.add(doc.text(72, 450, "lvt-dev.fr", 19, 600, fill=t["accent"], mono=True))
    doc.add(f'<rect x="210" y="443.5" width="250" height="1.6" fill="url(#{lg})"/>'
            f'<circle class="beat" cx="462" cy="444.3" r="9" fill="{t["vivid"]}" fill-opacity=".25"/>'
            f'<circle cx="462" cy="444.3" r="4" fill="{t["vivid"]}"/>')

    # Scène : orbite, faille quadrillée, anneau, personnage
    cx, cy, R = 950, 250, 150
    doc.add(f'<g class="orbit"><circle cx="{cx}" cy="{cy}" r="{R + 62}" fill="none" stroke="{t["accent"]}" '
            f'stroke-opacity=".38" stroke-width="1.2" stroke-dasharray="2 7"/></g>')
    halo = glow(doc, cx, cy, R + 70, t["action"], 0.42 * t["fx"])
    doc.add(f'<circle cx="{cx}" cy="{cy}" r="{R + 70}" fill="url(#{halo})"/>')
    disc = doc.uid("disc")
    doc.defs.append(f'<clipPath id="{disc}"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>')
    rift_grid = doc.uid("rgrid")
    step = 30
    doc.defs.append(f'<pattern id="{rift_grid}" width="{step}" height="{step}" patternUnits="userSpaceOnUse" '
                    f'x="{cx - R}" y="{cy - R}"><path d="M{step} 0H0V{step}" fill="none" stroke="{RIFT["grid"]}" '
                    f'stroke-opacity=".55" stroke-width="1"/></pattern>')
    edge = radial_mask(doc, cx, cy, R, R, inner=0.25, outer=1)
    doc.add(f'<g clip-path="url(#{disc})"><rect x="{cx - R}" y="{cy - R}" width="{2 * R}" height="{2 * R}" fill="{RIFT["bg"]}"/>'
            f'<rect x="{cx - R}" y="{cy - R}" width="{2 * R}" height="{2 * R}" fill="url(#{rift_grid})" mask="url(#{edge})"/>')
    rift_cells = [(1, 2, -0.5), (7, 1, -2.4), (8, 6, -4.0), (2, 7, -5.5), (5, 4, -1.6), (6, 8, -3.1), (3, 4, -6.2)]
    for col, row, delay in rift_cells:
        x, y = cx - R + col * step, cy - R + row * step
        doc.add(f'<rect class="cell" x="{x + 0.5}" y="{y + 0.5}" width="{step - 1}" height="{step - 1}" '
                f'fill="{RIFT["fill"]}" fill-opacity=".45" stroke="{RIFT["stroke"]}" stroke-width="1.2" '
                f'style="animation-delay:{delay}s;animation-duration:4.6s"/>')
    doc.add("</g>")
    blur = doc.uid("blur")
    doc.defs.append(f'<filter id="{blur}" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="7"/></filter>')
    doc.add(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="none" stroke="{RIFT["ring"]}" stroke-width="9" '
            f'stroke-opacity=".55" filter="url(#{blur})"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="none" stroke="{RIFT["ring"]}" stroke-width="2.6"/>'
            f'<circle class="split" cx="{cx}" cy="{cy}" r="{R}" fill="none" stroke="{t["action"]}" stroke-width="2"/>')
    av = doc.uid("avatar")
    doc.defs.append(f'<clipPath id="{av}"><circle cx="{cx}" cy="{cy}" r="{R - 1.5}"/>'
                    f'<rect x="{cx - 190}" y="0" width="380" height="{cy}"/></clipPath>')
    aw = 300
    ah = round(aw * 616 / 480)
    doc.add(f'<image href="{image_uri("avatar-3d-salut-480.webp", 480, quality=80)}" x="{cx - 160}" y="{cy - R - 52}" '
            f'width="{aw}" height="{ah}" clip-path="url(#{av})"/>')

    # Cartes flottantes, comme l'ouverture du site
    def float_card(x, y, rot, title, lines, icon_key, delay, badge=True):
        w = max(measure(title, 16.5, 800, ls=-0.03), *(measure(ln, 12.5, 500) for ln in lines)) + 68
        if x < 0:
            x = W + x - w
        h = 40 + 17 * len(lines)
        out = [f'<g transform="translate({x} {y}) rotate({rot})"><g class="float" style="animation-delay:{delay}s">',
               f'<rect x="3" y="6" width="{w}" height="{h}" rx="5" fill="{t["shadow"]}" fill-opacity="{t["shadow_op"] * 0.5:.2f}"/>',
               f'<rect width="{w}" height="{h}" rx="5" fill="{t["surface"]}" fill-opacity=".94" '
               f'stroke="{t["border"]}" stroke-opacity="{t["border_op"] + 0.1:.2f}"/>',
               f'<rect x="12" y="13" width="30" height="30" rx="8" fill="{t["accent_soft"]}"/>',
               icon(ICONS[icon_key], 18, 19, 18, t["accent"]),
               doc.text(52, 31, title, 16.5, 800, ls=-0.03)]
        for i, ln in enumerate(lines):
            out.append(doc.text(52, 51 + i * 17, ln, 12.5, 500, fill=t["muted"]))
        if badge:
            out.append(f'<circle cx="{w - 2}" cy="0" r="10" fill="{t["action"]}" stroke="{t["bg"]}" stroke-width="2.5"/>'
                       f'<path d="M{w - 6.5} 0.2l3 3 5.5-6" fill="none" stroke="#fff" stroke-width="2.2" '
                       f'stroke-linecap="round" stroke-linejoin="round"/>')
        out.append("</g></g>")
        doc.add(*out)

    float_card(600, 64, -3, "Conseil & innovation", ["Création, reprise et projets", "innovants"], "ampoule", 0)
    float_card(-26, 226, 2.5, "Intelligence artificielle", ["Audits, modèles locaux,", "agents et RAG"], "etincelle", -2.3)
    float_card(690, 318, 1.5, "Développement", ["Linux, virtualisation,", "NAS et domotique"], "code", -4.1)

    # Étiquette du nom
    name = "Luc Van Tan"
    nw = measure(name, 19, 800, ls=-0.03) + 36
    px, py = cx + 36 - nw / 2, cy + R - 24
    doc.add(f'<rect x="{px - 3}" y="{py - 3}" width="{nw + 6}" height="50" rx="25" fill="{t["action"]}" fill-opacity=".35"/>'
            f'<rect x="{px}" y="{py}" width="{nw}" height="44" rx="22" fill="{t["pill"]}"/>')
    doc.add(doc.text(px + nw / 2, py + 29, name, 19, 800, fill=t["pill_ink"], ls=-0.03, anchor="middle"))

    doc.add("</g>")
    doc.add(f'<path d="{shape}" fill="none" stroke="{t["border"]}" stroke-opacity="{t["border_op"]}" stroke-width="1.2"/>')
    x1, y1, x2, y2 = cut_line(0.5, 0.5, W - 1, H - 1, "bl", 34)
    doc.add(f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{t["vivid"]}" stroke-width="2"/>')
    return doc.render()


# --------------------------------------------------------------------------- titres de section

def build_heading(theme: str, line1: str, line2: str, sub: list[str] | None = None, cells=((1040, 6), (1104, 70))) -> str:
    W, top = 1200, 28
    H = top + (160 if not sub else 214)
    doc = Doc(W, H, f"{line1} {line2}" + (" — " + " · ".join(sub) if sub else ""), theme)
    t = doc.t
    for i, (x, y) in enumerate(cells):
        doc.add(lit_cell(doc, x, top + y, 64, "", 1.0 if i == 0 else 0.5))
    doc.add(doc.text(2, top + 64, line1, 62, 800, ls=-0.05))
    doc.add(doc.text(2, top + 134, line2, 62, 800, fill=t["accent"], ls=-0.05))
    if sub:
        parts = []
        for i, word in enumerate(sub):
            if i:
                parts.append(("  ·  ", t["accent"], None))
            parts.append((word, None, None))
        doc.add(doc.text(4, top + 194, parts, 28, 700, fill=t["cyan"], ls=-0.03))
    return doc.render()


# --------------------------------------------------------------------------- cartes de projet

def browser(doc: Doc, x, y, w, address: str, image: str, img_h: float):
    t = doc.t
    bar = 34
    clip = doc.uid("shot")
    doc.defs.append(f'<clipPath id="{clip}"><rect x="{x}" y="{y + bar}" width="{w}" height="{img_h}"/></clipPath>')
    doc.add(f'<rect x="{x}" y="{y}" width="{w}" height="{bar + img_h}" fill="{t["frame"]}" stroke="{t["line"]}"/>')
    for i in range(3):
        doc.add(f'<rect x="{x + 12 + i * 12}" y="{y + 13}" width="8" height="8" fill="{t["accent"]}" fill-opacity="{0.55 - i * 0.12:.2f}"/>')
    aw = measure(address, 13, 500, mono=True) + 20
    doc.add(f'<rect x="{x + 56}" y="{y + 7}" width="{aw}" height="20" fill="none" stroke="{t["line"]}"/>')
    doc.add(doc.text(x + 66, y + 21.5, address, 13, 500, fill=t["muted"], mono=True))
    doc.add(f'<image href="{image}" x="{x}" y="{y + bar}" width="{w}" height="{img_h}" '
            f'preserveAspectRatio="xMidYMin slice" clip-path="url(#{clip})"/>')
    doc.add(f'<rect x="{x}" y="{y}" width="{w}" height="{bar + img_h}" fill="none" stroke="{t["line"]}"/>'
            f'<path d="M{x} {y + bar}H{x + w}" stroke="{t["line"]}"/>')


def build_project(theme: str, p: dict) -> str:
    W, H = 600, 590
    doc = Doc(W, H, f'{p["title"]} — {" ".join(p["desc"])} {p["link"]}', theme)
    t = doc.t
    grid_card(doc, 0.5, 0.5, W - 1, H - 1, p["corner"], 30)
    img_name = p["image_light"] if theme == "light" and p.get("image_light") else p["image"]
    image = image_uri(img_name, 760, crop=crop_169(img_name), quality=72)
    browser(doc, 28, 28, W - 56, p["address"], image, round((W - 56) * 9 / 16))
    y0 = 28 + 34 + round((W - 56) * 9 / 16)
    doc.add(doc.text(30, y0 + 44, p["eyebrow"].upper(), 15, 700, fill=t["cyan"], mono=True, ls=0.06))
    doc.add(doc.text(28, y0 + 86, p["title"], 34, 800, ls=-0.045))
    for i, line in enumerate(p["desc"]):
        doc.add(doc.text(30, y0 + 120 + i * 26, line, 18.5, 500, fill=t["muted"]))
    doc.add(doc.text(30, H - 30, [("▸ ", t["cyan"], None), (p["link"], None, None)], 16, 700, fill=t["accent"], mono=True))
    return doc.render()


PROJECTS = [
    dict(slug="chaos", corner="tr", image="jeu-titre-960.webp", address="lucv78-coder.github.io",
         eyebrow="Jeu · idle parodique", title="AI DevOps Chaos Simulator",
         desc=["Des agents IA déploient en prod. Un vendredi.", "100 % vibecodé, 0 ligne relue. Rien n’y est réel."],
         link="Jouer en ligne", href="https://lucv78-coder.github.io/ai-devops-chaos-simulator/"),
    dict(slug="offmap", corner="tl", image="offmap-lobby-1280.webp", address="lvt-dev.fr/backrooms",
         eyebrow="Jeu · exploration 3D", title="OFFMAP",
         desc=["Exploration 3D en solo, dans le navigateur.", "Clavier et souris, casque conseillé."],
         link="Jouer gratuitement", href="https://lvt-dev.fr/backrooms/"),
    dict(slug="repere", corner="br", image="repere-expertise-accueil-sombre-960.webp",
         image_light="repere-expertise-accueil-960.webp", address="repere-expertise.fr",
         eyebrow="Site vitrine · Normandie", title="Repère Expertise",
         desc=["Expert technique des dommages, pour les assurés", "après un sinistre et les cabinets d’expertise."],
         link="repere-expertise.fr", href="https://repere-expertise.fr/"),
    dict(slug="bonsmoulins", corner="bl", image="bonsmoulins-accueil-apercu.jpg", address="lvt-dev.fr/projet-bonsmoulins",
         eyebrow="Site communal · en développement", title="Bonsmoulins",
         desc=["Actualités, agenda, démarches et documents", "publics de la commune (Orne)."],
         link="Voir le projet", href="https://lvt-dev.fr/projet-bonsmoulins.html"),
]


# --------------------------------------------------------------------------- interventions

def build_talk(theme: str, d: dict) -> str:
    W, H = 400, 404
    doc = Doc(W, H, f'{d["title"]} — {d["eyebrow"]}, {d["date"]}. Voir la présentation.', theme)
    t = doc.t
    grid_card(doc, 0.5, 0.5, W - 1, H - 1, d["corner"], 24, step=32)
    image = image_uri(d["image"], 520, crop=crop_169(d["image"]), quality=74)
    browser(doc, 20, 20, W - 40, d["address"], image, round((W - 40) * 9 / 16))
    y0 = 20 + 34 + round((W - 40) * 9 / 16)
    doc.add(doc.text(22, y0 + 36, d["eyebrow"].upper(), 13, 700, fill=t["cyan"], mono=True, ls=0.05))
    for i, line in enumerate(d["lines"]):
        doc.add(doc.text(20, y0 + 70 + i * 28, line, 24, 800, ls=-0.04))
    doc.add(doc.text(22, H - 24, [(d["date"], t["muted"], 500), ("  ·  ", t["accent"], None), (d["slides"], t["muted"], 500)],
                     13.5, 500, mono=True))
    return doc.render()


TALKS = [
    dict(slug="arnaques", corner="tr", image="deck-arnaques-960.webp", address="lvt-dev.fr/deck-arnaques",
         eyebrow="Business Café · CCI Évreux", title="Arnaques : déjouez les nouveaux pièges",
         lines=["Arnaques : déjouez", "les nouveaux pièges"], date="26 nov. 2026", slides="24 diapositives",
         href="https://lvt-dev.fr/deck-arnaques/#/1"),
    dict(slug="bernay", corner="tl", image="deck-bernay-960.webp", address="lvt-dev.fr/deck-bernay",
         eyebrow="Atelier pratique · Bernay", title="L’IA au service de votre activité",
         lines=["L’IA au service", "de votre activité"], date="3 nov. 2026", slides="35 diapositives",
         href="https://lvt-dev.fr/deck-bernay/#/1"),
    dict(slug="soiree", corner="br", image="deck-soiree-entrepreneurs-960.webp", address="lvt-dev.fr/deck2",
         eyebrow="Soirée entrepreneurs · CCI", title="Reconnaître le vrai du faux dans l’IA",
         lines=["Reconnaître le vrai", "du faux dans l’IA"], date="8 oct. 2026", slides="30 diapositives",
         href="https://lvt-dev.fr/deck2/#/1"),
]


# --------------------------------------------------------------------------- compétences

def build_stack(theme: str) -> str:
    """Trois bandes (conseil, IA, dev) : une ligne de titre, puis une rangée de cases de 100 px."""
    W, CW, TH, RH = 1200, 100, 46, 104
    BAND = TH + RH
    H = BAND * 3 + 2
    doc = Doc(W, H, "Compétences. Conseil & formation : besoins, business plan, prévisionnel, création et reprise, "
                    "suivi, entrepreneuriat, innovation, formation, management. IA & automatisation : Moon AI, "
                    "LM Studio, Codex, Claude Code, OpenCode, n8n, agents et skills, workflows et RAG, audits IA, "
                    "modèles locaux. Dev & infrastructure : PHP, MySQL, Laravel, Python, Node.js, npm, Git, Debian, "
                    "Proxmox, Kubernetes, NAS et domotique.", theme)
    t = doc.t
    doc.css.append("@keyframes grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
                   ".bar{transform-box:fill-box;transform-origin:50% 100%;animation:grow 1.1s cubic-bezier(.2,.75,.25,1) both}")
    x0, y0, w, h = 0.5, 0.5, W - 1, H - 1
    clip = doc.uid("clip")
    shape = cut_path(x0, y0, w, h, "br", 24)
    doc.defs.append(f'<clipPath id="{clip}"><path d="{shape}"/></clipPath>')
    doc.add(f'<g clip-path="url(#{clip})"><rect width="{W}" height="{H}" fill="{t["surface"]}"/>')
    lines = []

    def band_top(b):
        return b * BAND

    def label(cx, top, txt, size=15, cell_w=CW):
        """Étiquette sous l'icône, sur une ou deux lignes."""
        max_w = cell_w - 6
        if measure(txt, size, 600) <= max_w:
            doc.add(doc.text(cx, top + 85, txt, size, 600, fill=t["muted"], anchor="middle"))
            return
        if " " in txt:
            a, b = txt.rsplit(" ", 1)
            sz = size - 1
            while max(measure(a, sz, 600), measure(b, sz, 600)) > max_w:
                sz -= 0.5
            doc.add(doc.text(cx, top + 79, a, sz, 600, fill=t["muted"], anchor="middle"))
            doc.add(doc.text(cx, top + 95, b, sz, 600, fill=t["muted"], anchor="middle"))
            return
        sz = size
        while measure(txt, sz, 600) > max_w:
            sz -= 0.5
        doc.add(doc.text(cx, top + 85, txt, sz, 600, fill=t["muted"], anchor="middle"))

    def head(b, title):
        y = band_top(b)
        doc.add(f'<rect x="0" y="{y}" width="{W}" height="{TH}" fill="{t["head"]}"/>')
        doc.add(doc.text(18, y + 31, title, 21, 800, ls=-0.03))
        lines.append(f"M0 {y + TH}H{W}")
        if b:
            lines.append(f"M0 {y}H{W}")

    def icon_cell(b, x, cw, key, lab, num=None, active=False):
        top = band_top(b) + TH
        if active:
            doc.add(f'<rect x="{x + 1}" y="{top + 1}" width="{cw - 2}" height="{RH - 2}" fill="{t["accent_soft"]}" '
                    f'stroke="{t["vivid"]}" stroke-opacity=".8"/>')
        if num:
            doc.add(doc.text(x + 9, top + 19, num, 13, 700, fill=t["muted"], mono=True))
        doc.add(icon(ICONS[key], x + cw / 2 - 15, top + 18, 30, t["vivid"] if active else t["accent"], 1.7))
        label(x + cw / 2, top, lab, cell_w=cw)

    def logo_cell(b, col, file, lab):
        x, top = col * CW, band_top(b) + TH
        size = 48
        doc.add(f'<rect x="{x + CW / 2 - size / 2}" y="{top + 12}" width="{size}" height="{size}" rx="9" '
                f'fill="{t["tile"]}" stroke="{t["line"]}"/>')
        pad = 8 if file.endswith(".svg") else 5
        doc.add(f'<image href="{logo_uri(file)}" x="{x + CW / 2 - size / 2 + pad}" y="{top + 12 + pad}" '
                f'width="{size - 2 * pad}" height="{size - 2 * pad}"/>')
        label(x + CW / 2, top, lab)

    def practice(x, y, w, hh, txt):
        doc.add(doc.text(x + w / 2, y + hh / 2 + 5.5, [("› ", t["vivid"], None), (txt, None, None)],
                         16, 700, mono=True, anchor="middle"))

    def vlines(b, cols):
        top = band_top(b) + TH
        for c in cols:
            lines.append(f"M{c * CW} {top}V{top + RH}")

    # Conseil & formation : cinq étapes, quatre domaines, puis le prévisionnel sur trois cases
    head(0, "Conseil & formation")
    steps = [("1", "besoins", "Besoins"), ("2", "plan", "Business plan"), ("3", "previsionnel", "Prévisionnel"),
             ("4", "reprise", "Création / reprise"), ("5", "suivi", "Suivi")]
    cells = [(num, key, lab) for num, key, lab in steps] + [
        (None, "fusee", "Entrepreneuriat"), (None, "ampoule", "Innovation"),
        (None, "formation", "Formation"), (None, "equipe", "Management")]
    x = 0
    top = band_top(0) + TH
    for num, key, lab in cells:
        cw = 124 if key == "fusee" else 98
        icon_cell(0, x, cw, key, lab, num, active=(key == "previsionnel"))
        x += cw
        lines.append(f"M{x} {top}V{top + RH}")
    doc.add(doc.text(x + 16, top + 22, "prévisionnel · 3 ans", 13, 500, fill=t["muted"], mono=True))
    bar_id = doc.uid("bar")
    doc.defs.append(f'<linearGradient id="{bar_id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["vivid"]}"/>'
                    f'<stop offset="1" stop-color="{t["action"]}" stop-opacity=".6"/></linearGradient>')
    for i, bh in enumerate([22, 44, 66]):
        bw = (W - x - 32 - 2 * 10) / 3
        bx = x + 16 + i * (bw + 10)
        doc.add(f'<rect class="bar" x="{bx:.1f}" y="{top + RH - bh}" width="{bw:.1f}" height="{bh}" fill="url(#{bar_id})" '
                f'style="animation-delay:{0.2 + i * 0.15:.2f}s"/>')
        doc.add(doc.text(bx + bw / 2, top + RH - 7, f"An {i + 1}", 13, 800, fill="#ffffff", mono=True, anchor="middle"))

    # IA & automatisation : six outils, puis quatre pratiques en 2 × 2
    head(1, "IA & automatisation")
    for i, (f, lab) in enumerate([("moon-ai-symbol-128.webp", "Moon AI"), ("lmstudio.svg", "LM Studio"),
                                  ("codex.svg", "Codex"), ("claude-code.svg", "Claude Code"),
                                  ("opencode.svg", "OpenCode"), ("n8n.svg", "n8n")]):
        logo_cell(1, i, f, lab)
    vlines(1, range(1, 7))
    top = band_top(1) + TH
    half = RH / 2
    for j, txt in enumerate(["Agents / Skills", "Workflows / RAG", "Audits IA", "Modèles locaux"]):
        px, py = 600 + (j % 2) * 300, top + (j // 2) * half
        practice(px, py, 300, half, txt)
    lines.append(f"M600 {top + half}H{W}M900 {top}V{top + RH}")

    # Dev & infrastructure : dix outils, puis NAS / domotique sur deux cases
    head(2, "Dev & infrastructure")
    for i, (f, lab) in enumerate([("php.svg", "PHP"), ("mysql.svg", "MySQL"), ("laravel.svg", "Laravel"),
                                  ("python.svg", "Python"), ("nodejs.svg", "Node.js"), ("npm.svg", "npm"),
                                  ("git.svg", "Git"), ("debian.svg", "Debian"), ("proxmox.svg", "Proxmox"),
                                  ("kubernetes.svg", "Kubernetes")]):
        logo_cell(2, i, f, lab)
    vlines(2, range(1, 11))
    practice(1000, band_top(2) + TH, 200, RH, "NAS / Domotique")

    doc.add(f'<path d="{"".join(lines)}" stroke="{t["line"]}" stroke-width="1" fill="none"/>')
    doc.add("</g>")
    doc.add(f'<path d="{shape}" fill="none" stroke="{t["border"]}" stroke-opacity="{t["border_op"] + 0.1:.2f}" stroke-width="1.2"/>')
    x1, y1, x2, y2 = cut_line(x0, y0, w, h, "br", 24)
    doc.add(f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{t["vivid"]}" stroke-width="2"/>')
    return doc.render()


# --------------------------------------------------------------------------- contact

def build_contact(theme: str) -> str:
    W, H = 1200, 300
    doc = Doc(W, H, "Un sujet en tête ? Échangeons. Une intervention sur l’IA, une formation à organiser, un projet "
                    "ou une idée à partager : écrivez-moi. Interventions IA, formations, échanges et réseau. "
                    "Écrire un message sur lvt-dev.fr.", theme)
    t = doc.t
    doc.css.append(
        "@keyframes gl{0%,80%{opacity:0;transform:none}81%{opacity:1;transform:translateX(-6px)}"
        "83%{opacity:1;transform:translateX(5px)}85%{opacity:0}90%{opacity:1;transform:translateX(-3px)}"
        "91%,100%{opacity:0;transform:none}}"
        ".gl{opacity:0;animation:gl 4.8s steps(1) infinite}"
        "@keyframes cell{0%,100%{opacity:0}18%,46%{opacity:1}64%{opacity:0}}"
        ".cell{opacity:0;animation:cell 7.5s ease-in-out infinite}")
    grid_card(doc, 0.5, 0.5, W - 1, H - 1, "tl", 30, step=64, glow_r=520)
    for col, row, delay in [(15, 0, 0), (17, 3, -2.5), (12, 4, -5.0), (9, 0, -3.7)]:
        doc.add(lit_cell(doc, 0.5 + col * 64, 0.5 + row * 64, 64, "cell", 1, f"animation-delay:{delay}s"))
    doc.add(doc.text(56, 98, "Un sujet en tête ?", 52, 800, ls=-0.05))
    doc.add(doc.text(56, 156, "Échangeons", 52, 800, fill=t["accent"], ls=-0.05))
    doc.add(doc.text(58, 200, "Une intervention sur l’IA, une formation à organiser, un projet", 18.5, 500, fill=t["muted"]))
    doc.add(doc.text(58, 226, "ou une idée à partager : écrivez-moi.", 18.5, 500, fill=t["muted"]))
    x = 58
    for tag in ["Interventions IA", "Formations", "Échanges et réseau"]:
        tw = measure(tag, 14, 600, mono=True) + 26
        doc.add(f'<rect x="{x}" y="248" width="{tw}" height="30" fill="{t["accent_soft"]}" stroke="{t["border"]}" '
                f'stroke-opacity="{t["border_op"]}"/>')
        doc.add(doc.text(x + tw / 2, 268, tag, 14, 600, fill=t["ink"], mono=True, anchor="middle"))
        x += tw + 10
    # Bouton carré « Écrire un message », qui glitche comme celui du site
    label = "Écrire un message"
    bw, bh = measure(label, 22, 700, ls=-0.02) + 64, 62
    bx, by = W - 64 - bw, 112
    doc.add(f'<rect x="{bx + 5}" y="{by + 8}" width="{bw}" height="{bh}" fill="{t["action"]}" fill-opacity=".25"/>'
            f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="{t["action"]}"/>')
    tx, ty = bx + bw / 2, by + 39
    c1, c2 = doc.uid("cut"), doc.uid("cut")
    doc.defs.append(f'<clipPath id="{c1}"><rect x="{bx - 20}" y="{ty - 18}" width="{bw + 40}" height="7"/>'
                    f'<rect x="{bx - 20}" y="{ty - 6}" width="{bw + 40}" height="5"/></clipPath>'
                    f'<clipPath id="{c2}"><rect x="{bx - 20}" y="{ty - 11}" width="{bw + 40}" height="5"/>'
                    f'<rect x="{bx - 20}" y="{ty}" width="{bw + 40}" height="6"/></clipPath>')
    doc.add(doc.text(tx, ty, label, 22, 700, fill="#ffffff", ls=-0.02, anchor="middle"))
    doc.add(f'<g clip-path="url(#{c1})"><g class="gl">{doc.text(tx, ty, label, 22, 700, fill="#22d3ee", ls=-0.02, anchor="middle")}</g></g>')
    doc.add(f'<g clip-path="url(#{c2})"><g class="gl" style="animation-delay:.05s">'
            f'{doc.text(tx, ty, label, 22, 700, fill="#9db4ff", ls=-0.02, anchor="middle")}</g></g>')
    doc.add(doc.text(bx + bw, by + bh + 34, "lvt-dev.fr/#contact", 15, 600, fill=t["accent"], mono=True, anchor="end"))
    return doc.render()


# --------------------------------------------------------------------------- écriture

def main() -> None:
    OUT.mkdir(exist_ok=True)
    jobs = {"hero": build_hero, "stack": build_stack, "contact": build_contact}
    headings = {
        "titre-projets": ("Mes projets,", "à ouvrir dans le navigateur", None),
        "titre-competences": ("Du conseil", "au code", ["Accompagner", "Transmettre", "Expérimenter"]),
        "titre-interventions": ("Mes interventions,", "diapositive par diapositive", None),
    }
    for theme in THEMES:
        files = {f"{name}-{theme}.svg": fn(theme) for name, fn in jobs.items()}
        for name, (l1, l2, sub) in headings.items():
            files[f"{name}-{theme}.svg"] = build_heading(theme, l1, l2, sub)
        for p in PROJECTS:
            files[f"projet-{p['slug']}-{theme}.svg"] = build_project(theme, p)
        for d in TALKS:
            files[f"intervention-{d['slug']}-{theme}.svg"] = build_talk(theme, d)
        for name, svg in files.items():
            (OUT / name).write_text(svg, encoding="utf-8")
            print(f"{name:42} {len(svg.encode()) / 1024:7.1f} Ko")


if __name__ == "__main__":
    main()
