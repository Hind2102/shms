"""Generate a quiet, scalable equipment plan from the existing register.

This generator never writes equipment IDs, coordinates, zones or hazard records.
Run: python scripts/generate_equipment_plan.py
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "shms" / "config"
OUTPUT = ROOT / "shms" / "static" / "site_map" / "equipment_plan.svg"
SHORT = {
    "BXH": "Bauxite handling",
    "DIG": "Digestion",
    "GRD": "Grinding & slurry",
    "EVP": "Evaporation",
    "CLR": "Clarification",
    "PRC": "Precipitation & classification",
    "CAL": "Calcination",
    "HYD": "Hydrate filtration",
    "FLT": "CCL wash",
    "ALS": "Alumina storage",
    "TNK": "Caustic & reagents",
    "LIM": "Lime handling",
    "PWR": "Cooling water",
    "WKS": "Workshops",
    "LAB": "Laboratory & offices",
    "WTR": "Water basins",
}


def label(x: float, y: float, text: str, cls: str, anchor: str = "start") -> str:
    return f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{html.escape(text)}</text>'


def symbol(asset: dict) -> str:
    x, y = asset["x"], asset["y"]
    if asset["kind"] == "tank":
        radius = 14 if asset["area_code"] == "DIG" else 21
        art = (
            f'<ellipse cx="3" cy="5" rx="{radius + 2}" ry="{radius}" fill="#c4d3df"/>'
            f'<circle r="{radius}" fill="url(#tank-metal)" stroke="#42637c" stroke-width="2"/>'
            f'<circle r="{radius - 5}" fill="none" stroke="#a0b9cb" stroke-width="1"/>'
            f'<path d="M{-radius + 4} 0H{radius - 4}M0 {-radius + 4}V{radius - 4}" stroke="#89a6ba" stroke-width="1"/>'
            '<circle r="3" fill="#496b83"/>'
        )
    elif asset["kind"] == "pump":
        art = (
            '<rect x="-26" y="-5" width="55" height="21" rx="4" fill="#c0d2df"/>'
            '<path d="M-30 0H-14M2-18V-8M2-18H16" fill="none" stroke="#557f99" stroke-width="5"/>'
            '<circle cx="-5" cy="0" r="12" fill="#e3f1f8" stroke="#28607f" stroke-width="2"/>'
            '<circle cx="-5" cy="0" r="5" fill="#67a1c0"/>'
            '<rect x="8" y="-9" width="21" height="18" rx="3" fill="url(#motor-metal)" stroke="#28607f" stroke-width="2"/>'
            '<path d="M13-6V6M18-6V6M23-6V6" stroke="#d4eaf5"/>'
        )
    else:
        art = (
            '<rect x="-27" y="-16" width="58" height="35" rx="4" fill="#c6d5df"/>'
            '<rect x="-30" y="-20" width="58" height="35" rx="4" fill="url(#equipment-metal)" stroke="#57758d" stroke-width="2"/>'
            '<path d="M-21-13V8M-12-13V8M-3-13V8M6-13V8M15-13V8" stroke="#a6bdce" stroke-width="2"/>'
        )
    return f'<g transform="translate({x} {y})">{art}</g>'


def render(config: dict, assets: list[dict]) -> str:
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1672" height="941" viewBox="0 0 1672 941" role="img" aria-labelledby="title desc">',
        '<title id="title">Alumina refinery primary equipment plan</title>',
        f'<desc id="desc">{len(assets)} registered equipment items, labelled and aligned with the SHMS report coordinate system. Illustrative, not surveyed. Expand an area in SHMS to select equipment.</desc>',
        '<defs><linearGradient id="tank-metal" x2="1" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#b9d5e5"/></linearGradient>',
        '<linearGradient id="motor-metal" x2="0" y2="1"><stop stop-color="#6fabc9"/><stop offset="1" stop-color="#376d92"/></linearGradient>',
        '<linearGradient id="equipment-metal" x2="0" y2="1"><stop stop-color="#f6fafc"/><stop offset="1" stop-color="#d5e2ec"/></linearGradient></defs>',
        "<style>text{font-family:Arial,sans-serif}.title{font-size:28px;font-weight:700;fill:#173954}.sub{font-size:16px;fill:#516b80}.zone{font-size:19px;font-weight:700;fill:#254b68;paint-order:stroke;stroke:#f5f9fc;stroke-width:5px;stroke-linejoin:round}.tag{font-size:18px;font-weight:700;fill:#184e78;paint-order:stroke;stroke:#fff;stroke-width:5px;stroke-linejoin:round}.pump-tag{font-size:19px;fill:#145d8e}.road{font-size:12px;letter-spacing:2px;fill:#fff}.footer{font-size:15px;fill:#526a7c}</style>",
        '<rect width="1672" height="941" fill="#f4f7fa"/>',
        '<path d="M0 66H1672V103L1550 100 1480 108 1300 101 1160 108 980 101 760 107 560 101 330 109 160 103 0 109Z" fill="#b9deee"/>',
        '<path d="M0 95Q100 87 180 97T360 95T540 97T720 94T900 98T1080 94T1260 96T1440 94T1672 96" stroke="#e9f8ff" stroke-width="3" fill="none"/>',
        label(60, 42, "ALUMINA REFINERY", "title"),
        label(1612, 40, "PRIMARY EQUIPMENT · ILLUSTRATIVE PLAN", "sub", "end"),
        '<rect x="66" y="123" width="1534" height="755" rx="35" fill="#edf2f5" stroke="#d8e1e8" stroke-width="25"/>',
    ]
    x0, y0, x1, y1 = config["perimeter"]
    roads = config["roads"] + [[[x0, y0], [x1, y0]], [[x0, y1], [x1, y1]], [[x0, y0], [x0, y1]], [[x1, y0], [x1, y1]]]
    for a, b in roads:
        parts.append(
            f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke="#8495a3" stroke-width="17" stroke-linecap="round"/>'
        )
        parts.append(
            f'<path d="M{a[0]} {a[1]}L{b[0]} {b[1]}" stroke="#ecf1f5" stroke-width="1.5" stroke-dasharray="10 12"/>'
        )
    for code, zone in config["zones"].items():
        points = " ".join(f"{x},{y}" for x, y in zone["polygon"])
        parts.append(
            f'<polygon points="{points}" fill="{"#e4f1f7" if code == "WTR" else "#f8fbfd"}" stroke="#c8d7e1" stroke-width="1.5"/>'
        )
        x, y = zone["polygon"][0]
        # Titles sit near a clear corner, leaving the equipment and its tags visible.
        if code == "WTR":
            x, y = 110, 815
        parts.append(label(x + 12, y + 23, SHORT[code], "zone"))
    # Only a few recognizable site elements; no decorative unregistered pumps or tanks.
    parts.extend(
        [
            '<rect x="430" y="182" width="770" height="48" rx="3" fill="#d9e5ed" stroke="#9db5c7" stroke-width="2"/>',
            '<path d="M430 182 465 162H1165L1200 182M465 162V230M535 162V230M605 162V230M675 162V230M745 162V230M815 162V230M885 162V230M955 162V230M1025 162V230M1095 162V230M1165 162V230" fill="none" stroke="#b7cad8" stroke-width="2"/>',
            '<path d="M140 256H1500" stroke="#8dabbf" stroke-width="6"/>',
            label(820, 291, "MAIN ACCESS ROAD", "road", "middle"),
            label(850, 802, "MAIN ACCESS ROAD", "road", "middle"),
        ]
    )
    for asset in assets:
        parts.append(
            f'<g id="equipment-{asset["id"]}" data-equipment-id="{asset["id"]}"><title>{html.escape(asset["id"] + " · " + asset["name"])}</title>'
        )
        parts.append(symbol(asset))
        x, y = asset["x"], asset["y"]
        tag = asset["id"].split("-", 1)[1]
        text = "Pump " + tag[2:] if asset["kind"] == "pump" else tag
        anchor = "middle"
        ly = y + 36
        if asset["kind"] == "tank":
            ly = y - 28
        if asset["id"] == "DIG-TK110":
            x -= 28
            ly = y + 5
            anchor = "end"
        elif asset["id"] == "DIG-TK111":
            x += 28
            ly = y + 5
            anchor = "start"
        elif asset["area_code"] == "HYD":
            ly = y + 25
        elif asset["area_code"] == "WTR":
            x += 40
            ly = y + 5
            anchor = "start"
        elif asset["area_code"] == "WKS":
            x += 43
            ly = y + 5
            anchor = "start"
        elif asset["id"] == "CLR-PU142":
            ly = y - 25
        elif asset["id"] == "TNK-PU271":
            ly = y + 18
        elif asset["id"] == "LIM-SL280":
            x += 38
            ly = y + 5
            anchor = "start"
        parts.append(label(x, ly, text, "tag pump-tag" if asset["kind"] == "pump" else "tag", anchor))
        parts.append("</g>")
    parts.extend(
        [
            label(
                65,
                920,
                "All equipment symbols correspond to registered items. Select an area to expand its equipment.",
                "footer",
            ),
            label(1605, 920, "Not to scale · No route guidance", "footer", "end"),
            "</svg>",
        ]
    )
    return "\n".join(parts) + "\n"


def main() -> None:
    config = json.loads((CONFIG / "site_zones.json").read_text())
    assets = json.loads((CONFIG / "equipment.json").read_text())["assets"]
    assets += json.loads((CONFIG / "equipment_additions.json").read_text())["assets"]
    OUTPUT.write_text(render(config, assets))
    print(f"Created {OUTPUT.relative_to(ROOT)} from {len(assets)} unchanged equipment records")


if __name__ == "__main__":
    main()
