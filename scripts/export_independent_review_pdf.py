import argparse
import base64
import hashlib
import io
import json
import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description="Export the frozen blinded study as a fillable PDF; no answers embedded.")
parser.add_argument("--pack", type=Path, default=ROOT / "review/three_rater_20261203")
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
PACK = args.pack
study = json.loads(
    re.search(
        r'<script id="study-data" type="application/json">(.*?)</script>',
        (PACK / "SHMS_Independent_Review.html").read_text(),
        re.S,
    ).group(1)
)
manifest = json.loads((PACK / "coordinator_manifest.json").read_text())
assert len(study["items"]) == 60
proposed = "excluded_study_manifest_sha256" in manifest


class PDF:
    def __init__(self):
        self.objects = []

    def add(self, value=b""):
        self.objects.append(value.encode("latin1") if isinstance(value, str) else value)
        return len(self.objects)

    def set(self, index, value):
        self.objects[index - 1] = value.encode("latin1") if isinstance(value, str) else value

    def stream(self, data, extra=""):
        return self.add(f"<< /Length {len(data)} {extra} >>\nstream\n".encode() + data + b"\nendstream")

    def save(self, path, root):
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for i, obj in enumerate(self.objects, 1):
            offsets.append(len(out))
            out.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
        start = len(out)
        out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
        for offset in offsets[1:]:
            out.extend(f"{offset:010d} 00000 n \n".encode())
        out.extend(f"trailer\n<< /Size {len(offsets)} /Root {root} 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
        path.write_bytes(out)


def escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text(x, y, value, size=11, bold=False):
    return f"BT /{'FB' if bold else 'F'} {size} Tf 0.08 0.14 0.24 rg 1 0 0 1 {x} {y} Tm ({escape(value)}) Tj ET\n"


p = PDF()
catalog = p.add()
pages = p.add()
font = p.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
bold = p.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
fields, pageids = [], []


def field(page, name, rect, length=12):
    x, y, w, h = rect
    appearance = p.stream(
        f"0.95 0.98 1 rg 0 0 {w} {h} re f 0.3 0.45 0.6 RG 0.8 w 0 0 {w} {h} re S".encode(),
        f"/Type /XObject /Subtype /Form /BBox [0 0 {w} {h}]",
    )
    f = p.add(
        f"<< /Type /Annot /Subtype /Widget /FT /Tx /T ({name}) /TU ({name}) /F 4 /P {page} 0 R /Rect [{x} {y} {x + w} {y + h}] /DA (/F 12 Tf 0 0 0 rg) /MaxLen {length} /V () /AP << /N {appearance} 0 R >> /MK << /BC [0.3 0.45 0.6] /BG [0.95 0.98 1] >> /BS << /W 1 /S /S >> >>"
    )
    fields.append(f)
    return f


def finish(page, commands, annotations, image=None):
    content = p.stream(commands.encode("latin1"))
    resources = f"/Font << /F {font} 0 R /FB {bold} 0 R >>"
    if image:
        resources += f" /XObject << /Photo {image} 0 R >>"
    p.set(
        page,
        f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 595.28 841.89] /Resources << {resources} >> /Contents {content} 0 R /Annots [ "
        + " ".join(f"{a} 0 R" for a in annotations)
        + " ] >>",
    )
    pageids.append(page)


cover = p.add()
a = []
c = text(40, 790, "SHMS | Site Hazard Management System", 18, True)
c += text(
    40,
    760,
    ("Proposed independent photo review" if proposed else "Independent photo review") + " - 60 images",
    16,
    True,
)
lines = [
    "Thank you for reviewing these photos independently. Allow 20-30 minutes.",
    "Hind: use R1. Safety supervisor 1: use R2. Safety supervisor 2: use R3.",
    "Each reviewer must complete their own copy of this same PDF.",
    "Do not discuss photos or inspect AI answers until all reviews are submitted.",
    "",
    "For each photo, type ONE letter into each of the three blue boxes:",
    "Y = Yes: at least one clearly visible relevant body part lacks the item.",
    "N = No: all assessable visible relevant body parts have the item.",
    "U = Uncertain: you cannot reliably judge the item or an occluded view.",
    "X = Not assessable: no relevant body part can be assessed in this photo.",
    "",
    "Answer all three questions for every photo. Zoom in to inspect details.",
    "Judge visible appearance only. Do not infer PPE suitability, site rules,",
    "chemical exposure, task requirements or the intentions of a worker.",
    "There are no AI predictions, original filenames or supplied answers here.",
    "",
    "Open in a PDF reader supporting forms (for example Adobe Acrobat).",
    "Save your completed copy as SHMS_R1.pdf, SHMS_R2.pdf or SHMS_R3.pdf.",
    "Close and reopen it to confirm your answers were saved, then send to Hind.",
    "If fields are unavailable, use PDF text annotations or mark a printed copy.",
]
if proposed:
    lines[:3] = [
        "Complete only after Hind and the professor approve the protocol and your eligibility.",
        "Use your coordinator-assigned ID: R1, R2 or R3. Allow 20-30 minutes.",
        "If you recognise a photo, pause and contact the coordinator before submitting.",
    ]
for i, line in enumerate(lines):
    c += text(40, 720 - i * 20, line)
c += text(40, 286, "Reviewer ID (R1 / R2 / R3):", 11, True)
a.append(field(cover, "reviewer_id", (275, 276, 100, 25), 2))
c += text(40, 245, "Professional role (optional):", 11, True)
a.append(field(cover, "reviewer_role", (275, 235, 270, 25), 80))
c += text(40, 204, "Review date:", 11, True)
a.append(field(cover, "review_date", (275, 194, 160, 25), 24))
c += text(40, 163, "After completing all 60 photos, type YES to confirm:", 11, True)
c += text(40, 145, "I reviewed these images independently, without AI answers or discussion.", 10)
a.append(field(cover, "independent_review", (440, 113, 100, 25), 3))
c += text(40, 80, "Photos: SH17, Ahmad & Rahimi (2024), CC BY-NC-SA 4.0.", 9)
c += text(40, 65, "Source and credits: github.com/ahmadmughees/SH17dataset", 9)
c += text(40, 50, "Images resized and metadata removed; image-to-source mapping held by coordinator.", 8)
finish(cover, c, a)
for i, item in enumerate(study["items"], 1):
    data = base64.b64decode(item["src"].split(",", 1)[1])
    frozen = manifest["items"][i - 1]
    assert item["id"] == frozen["id"] and hashlib.sha256(data).hexdigest() == frozen["review_jpeg_sha256"]
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
    image = p.stream(
        data,
        f"/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
    )
    page = p.add()
    anns = []
    c = text(40, 800, "SHMS | Independent photo review", 15, True) + text(
        40, 775, f"Photo {i:02d} / 60   |   {item['id']}", 12, True
    )
    scale = min(515 / w, 490 / h)
    dw, dh = w * scale, h * scale
    c += f"q {dw:.2f} 0 0 {dh:.2f} {(595 - dw) / 2:.2f} {265 + (490 - dh) / 2:.2f} cm /Photo Do Q\n"
    c += text(40, 242, "Enter Y = Yes, N = No, U = Uncertain, X = Not assessable.", 10, True)
    questions = [
        ("no_hard_hat", "Is at least one clearly visible head without a hard hat?"),
        ("no_eye_protection", "Are at least one person's clearly visible eyes without", "glasses or a face shield?"),
        ("no_gloves", "Is at least one clearly visible hand without a glove?"),
    ]
    for j, q in enumerate(questions):
        y = 207 - j * 52
        c += text(40, y, q[1], 11)
        if len(q) > 2:
            c += text(40, y - 15, q[2], 11)
        anns.append(field(page, item["id"] + "_" + q[0], (500, y - 13, 45, 28), 1))
    c += text(40, 48, "Visible appearance only. Zoom in when needed. Do not infer task requirements.", 9)
    c += text(40, 32, f"SH17 / CC BY-NC-SA 4.0 | {study['study_id']} | Page {i + 1} of 61", 8)
    finish(page, c, anns, image)
form = p.add(
    "<< /Fields ["
    + " ".join(f"{f} 0 R" for f in fields)
    + f"] /NeedAppearances true /DA (/F 12 Tf 0 0 0 rg) /DR << /Font << /F {font} 0 R >> >> >>"
)
p.set(pages, "<< /Type /Pages /Count 61 /Kids [" + " ".join(f"{x} 0 R" for x in pageids) + "] >>")
p.set(catalog, f"<< /Type /Catalog /Pages {pages} 0 R /AcroForm {form} 0 R >>")
out = args.out
p.save(out, catalog)
assert out.stat().st_size < 100_000_000
print(
    json.dumps(
        {
            "path": str(out),
            "bytes": out.stat().st_size,
            "pages": len(pageids),
            "fields": len(fields),
            "study_id": study["study_id"],
        }
    )
)
