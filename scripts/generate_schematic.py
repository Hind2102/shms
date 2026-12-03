"""Generate the synthetic refinery diagram and its matching equipment register.

Run from any directory: python scripts/generate_schematic.py
The drawing uses the existing reporting-zone geometry. Asset coordinates are
illustrative plan coordinates, never surveyed latitude/longitude.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "shms" / "config"
OUTPUT = ROOT / "shms" / "static" / "site_map" / "refinery_schematic.svg"

# area, tag, friendly name, kind, x, y
ASSETS = [
    ("BXH", "CV101", "Bauxite conveyor 101", "equipment", 570, 220),
    ("BXH", "CV102", "Bauxite conveyor 102", "equipment", 990, 220),
    ("BXH", "HP103", "Feed hopper 103", "equipment", 1390, 220),
    ("DIG", "TK110", "Digestion vessel 110", "tank", 175, 420),
    ("DIG", "TK111", "Digestion vessel 111", "tank", 315, 420),
    ("DIG", "PU112", "Digestion pump 112", "pump", 175, 625),
    ("DIG", "PU113", "Digestion pump 113", "pump", 315, 625),
    ("GRD", "ML120", "Grinding mill 120", "equipment", 510, 377),
    ("GRD", "PU121", "Slurry pump 121", "pump", 665, 377),
    ("EVP", "TK130", "Evaporator 130", "tank", 850, 392),
    ("EVP", "TK131", "Evaporator 131", "tank", 1035, 392),
    ("EVP", "PU132", "Evaporation pump 132", "pump", 1215, 392),
    ("CLR", "TK140", "Clarifier 140", "tank", 500, 540),
    ("CLR", "TK141", "Clarifier 141", "tank", 610, 540),
    ("CLR", "PU142", "Underflow pump 142", "pump", 555, 644),
    ("PRC", "TK150", "Precipitation tank 150", "tank", 755, 560),
    ("PRC", "TK151", "Precipitation tank 151", "tank", 895, 560),
    ("PRC", "TK152", "Precipitation tank 152", "tank", 1035, 560),
    ("PRC", "PU153", "Precipitation pump 153", "pump", 895, 638),
    ("CAL", "KL160", "Calciner 160", "equipment", 1155, 582),
    ("CAL", "FN161", "Exhaust fan 161", "equipment", 1250, 582),
    ("HYD", "PU210", "Pump 210", "pump", 525, 752),
    ("HYD", "PU220", "Pump 220", "pump", 687, 752),
    ("HYD", "DF230", "Hydrate filter 230", "equipment", 847, 752),
    ("FLT", "PU250", "Wash pump 250", "pump", 1017, 745),
    ("ALS", "TK260", "Alumina silo 260", "tank", 1153, 745),
    ("ALS", "TK261", "Alumina silo 261", "tank", 1250, 745),
    ("TNK", "TK270", "Caustic tank 270", "tank", 1400, 351),
    ("TNK", "PU271", "Transfer pump 271", "pump", 1510, 351),
    ("LIM", "SL280", "Lime silo 280", "tank", 1470, 444),
    ("PWR", "PU290", "Cooling-water pump 290", "pump", 1400, 565),
    ("PWR", "TK291", "Cooling-water tank 291", "tank", 1510, 565),
    ("WKS", "WS301", "Workshop 301", "equipment", 1480, 662),
    ("LAB", "LB310", "Laboratory 310", "equipment", 1455, 782),
    ("WTR", "TK320", "Water basin 320", "tank", 585, 837),
    ("WTR", "PU321", "Water-transfer pump 321", "pump", 1040, 837),
]

SHORT_NAMES = {
    "BXH": "Bauxite storage & handling",
    "DIG": "Digestion",
    "GRD": "Grinding & slurry",
    "EVP": "Evaporation",
    "CLR": "Clarification",
    "PRC": "Precipitation",
    "CAL": "Calcination",
    "HYD": "Hydrate filtration",
    "FLT": "CCL wash",
    "ALS": "Alumina storage",
    "TNK": "Caustic & reagents",
    "LIM": "Lime handling",
    "PWR": "Cooling water & utilities",
    "WKS": "Workshops",
    "LAB": "Laboratory & offices",
    "WTR": "Water basins",
}


def contains(points: list[list[int]], x: int, y: int) -> bool:
    """Interior point test; all generated assets deliberately avoid boundaries."""
    inside = False
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def equipment_data(cfg: dict) -> dict:
    assets = []
    aliases_seen: set[str] = set()
    for area, tag, name, kind, x, y in ASSETS:
        if not contains(cfg["zones"][area]["polygon"], x, y):
            raise ValueError(f"{area}-{tag} is outside its reporting zone")
        aliases = [tag]
        if kind == "pump":
            aliases.append(f"PUMP {tag.removeprefix('PU')}")
        for alias in [f"{area}-{tag}", *aliases]:
            normal = re.sub(r"[^A-Z0-9]", "", alias.upper())
            if normal in aliases_seen:
                raise ValueError(f"Ambiguous equipment alias: {alias}")
            aliases_seen.add(normal)
        assets.append(
            {
                "id": f"{area}-{tag}",
                "name": name,
                "area_code": area,
                "kind": kind,
                "x": x,
                "y": y,
                "latitude": None,
                "longitude": None,
                "gps_radius_m": 25,
                "aliases": aliases,
            }
        )
    return {
        "schema_version": 1,
        "coordinate_status": "synthetic_plan_only",
        "note": (
            "Fictional equipment on an illustrative alumina-refinery diagram. Plan positions support the course "
            "demonstration only. No equipment location is surveyed or georeferenced. Latitude and longitude "
            "are intentionally null; populate verified coordinates before enabling real-photo GPS matching."
        ),
        "assets": assets,
    }


def text(x: float, y: float, value: str, css: str, anchor: str = "start") -> str:
    return f'<text x="{x}" y="{y}" class="{css}" text-anchor="{anchor}">{html.escape(value)}</text>'


def symbol(kind: str, x: int, y: int, small: bool = False) -> str:
    scale = ".72" if small else "1"
    shapes = {
        "tank": (
            '<circle r="21" fill="#fff" stroke="#75909f" stroke-width="2.5"/>'
            '<circle r="15" fill="#e9f3f7" stroke="#b6cbd5" stroke-width="1.5"/>'
            '<path d="M-15 0H15M0-15V15" stroke="#b6cbd5" stroke-width="1.5"/>'
            '<circle r="4" fill="#75909f"/>'
        ),
        "pump": (
            '<path d="M-29 0H-18M17 0H29" stroke="#67858e" stroke-width="4"/>'
            '<rect x="-20" y="-17" width="40" height="34" rx="9" fill="#fff" stroke="#527c89" stroke-width="2.5"/>'
            '<circle r="10" fill="#d9eef0" stroke="#527c89" stroke-width="1.5"/>'
            '<path d="M-4-5L7 0-4 5Z" fill="#24808e"/>'
        ),
        "equipment": (
            '<rect x="-26" y="-19" width="52" height="38" rx="5" fill="#fff" stroke="#75909f" stroke-width="2.5"/>'
            '<rect x="-18" y="-11" width="36" height="22" rx="2" fill="#e7eff4"/>'
            '<path d="M-11-8V8M0-8V8M11-8V8" stroke="#a0b5c1" stroke-width="2"/>'
        ),
    }
    return f'<g transform="translate({x} {y}) scale({scale})">{shapes[kind]}</g>'


def render(cfg: dict, register: dict) -> str:
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1672" height="941" viewBox="0 0 1672 941" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">Synthetic alumina refinery equipment plan</title>',
        '<desc id="desc">Sixteen reporting zones and 36 labelled fictional assets, drawn on the existing SHMS '
        "plan coordinates. Tanks, pumps and other equipment are symbolic. This diagram is not a surveyed site map.</desc>",
        '<defs><pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">'
        '<circle cx="1" cy="1" r=".7" fill="#dfe7ed"/></pattern></defs>',
        "<style>text{font-family:Inter,Arial,sans-serif}.brand{font-size:24px;fill:#19364b;font-weight:700;"
        "letter-spacing:2px}.sub{font-size:15px;fill:#5e7484}.zone{font-size:18px;fill:#183b50;font-weight:700}"
        ".zone-sm{font-size:16px;fill:#183b50;font-weight:700}.code{font-size:12px;fill:#577c8c;letter-spacing:1px;"
        "font-weight:700}.tag{font-size:14px;fill:#28485a;font-weight:600}.footer{font-size:14px;fill:#4f6879}"
        ".note{font-size:12px;fill:#577c8c}</style>",
        '<rect width="1672" height="941" fill="#edf3f7"/>',
        '<rect x="45" y="78" width="1582" height="814" rx="20" fill="#f9fbfd" stroke="#d4dfe7"/>',
        '<rect x="60" y="124" width="1552" height="753" fill="url(#grid)"/>',
        text(75, 44, "SHMS / ALUMINA REFINERY", "brand"),
        text(1592, 42, "SYNTHETIC EQUIPMENT PLAN", "sub", "end"),
        text(75, 111, "PROCESS AREAS", "code"),
        text(1592, 111, "36 ASSETS  /  16 REPORTING ZONES", "code", "end"),
    ]

    # Roads retain the exact source centre-lines and perimeter. Direction or route safety is not implied.
    x0, y0, x1, y1 = cfg["perimeter"]
    roads = cfg["roads"] + [
        [[x0, y0], [x1, y0]],
        [[x0, y1], [x1, y1]],
        [[x0, y0], [x0, y1]],
        [[x1, y0], [x1, y1]],
    ]
    for a, b in roads:
        parts.append(
            f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke="#d5e0e7" stroke-width="13" stroke-linecap="round"/>'
        )
    for a, b in roads:
        parts.append(
            f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke="#f9fcff" stroke-width="1.4" stroke-dasharray="8 8"/>'
        )

    for code, z in cfg["zones"].items():
        xs, ys = zip(*z["polygon"], strict=True)
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        title_x = z["polygon"][0][0] if code == "EVP" else x
        points = " ".join(f"{px},{py}" for px, py in z["polygon"])
        parts.append(f'<polygon points="{points}" fill="#f0f7fa" stroke="#bdcfd9" stroke-width="1.5"/>')
        # Compact service zones use a single-line title; larger areas get a process code.
        if code == "WTR":
            parts.append(text(x + 15, y + 30, "WTR · Water basins", "zone-sm"))
        elif code == "WKS":
            parts.append(text(x + 14, y + 25, "Workshops", "zone-sm"))
            parts.append(text(x + 14, y + 44, code, "code"))
        else:
            parts.append(text(title_x + 14, y + 25, SHORT_NAMES[code], "zone-sm" if w < 260 or h < 100 else "zone"))
            if h >= 130:
                parts.append(text(title_x + 14, y + 45, code, "code"))

    # Simple process pipe runs provide visual structure; these are not real piping connections.
    for d in [
        "M175 445V590H315V445",
        "M850 392H1215",
        "M500 560V612H610V560M555 612V626",
        "M755 560H1035M895 580V623",
        "M525 752H847",
        "M1400 565H1510",
        "M1400 351H1510",
    ]:
        parts.append(f'<path d="{d}" fill="none" stroke="#a2c4ce" stroke-width="3"/>')
    # Bauxite covered stockpile, diagrammatic rather than a satellite texture.
    parts.append('<path d="M155 205H390L415 244H155Z" fill="#dfebf1" stroke="#a9c0cc" stroke-width="2"/>')
    parts.append(
        '<path d="M155 205L185 190H365L390 205M185 190V230M215 190V235M245 190V240M275 190V240'
        'M305 190V240M335 190V240M365 190V240" fill="none" stroke="#b6cbd5" stroke-width="1.4"/>'
    )
    parts.append('<path d="M420 220H1415" stroke="#bed1db" stroke-width="7"/>')

    for asset in register["assets"]:
        code, tag = asset["id"].split("-", 1)
        x, y = asset["x"], asset["y"]
        small = code in {"HYD", "FLT", "ALS", "TNK", "LIM", "WKS", "WTR"}
        parts.append(f'<g id="asset-{asset["id"]}"><title>{html.escape(asset["id"] + " · " + asset["name"])}</title>')
        parts.append(symbol(asset["kind"], x, y, small))
        if code == "WTR":
            parts.append(text(x + 34, y + 5, asset["id"], "tag"))
        elif code == "WKS":
            parts.append(text(x + 27, y + 5, tag, "tag"))
        else:
            parts.append(text(x, y + (29 if small else 38), asset["id"], "tag", "middle"))
        parts.append("</g>")

    gx, gy = cfg["gate"]
    parts += [
        f'<rect x="{gx - 23}" y="{gy - 6}" width="46" height="12" rx="3" fill="#2a687d"/>',
        text(gx, gy + 28, "SITE ENTRY", "code", "middle"),
        text(
            75,
            920,
            "SYNTHETIC CONCEPT · Equipment positions are illustrative, not surveyed. No route guidance.",
            "footer",
        ),
        text(1592, 920, "PUMP", "note", "end"),
        symbol("pump", 1517, 915, True),
        text(1455, 920, "TANK", "note", "end"),
        symbol("tank", 1387, 915, True),
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def main() -> None:
    cfg = json.loads((CONFIG / "site_zones.json").read_text())
    register = equipment_data(cfg)
    (CONFIG / "equipment.json").write_text(json.dumps(register, indent=2) + "\n")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(cfg, register))
    print(f"Created {OUTPUT.relative_to(ROOT)} and equipment.json ({len(register['assets'])} validated assets)")


if __name__ == "__main__":
    main()
