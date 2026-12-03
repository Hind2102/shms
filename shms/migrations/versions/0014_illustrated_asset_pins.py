"""Align automatic equipment pins to the owner-selected detailed illustration.

Only records exactly at the previous default for their equipment are moved.
Manually offset pins, unlinked records, timestamps and risk assessments are kept.
The frozen mapping is independent of later equipment-register edits.
"""

import sqlalchemy as sa
from alembic import op

revision = "0014_illustrated_asset_pins"
down_revision = "0013_equipment_assessment"
branch_labels = None
depends_on = None

POSITIONS = {
    "BXH-CV101": ((570, 220), (580, 256)),
    "BXH-CV102": ((990, 220), (1100, 256)),
    "BXH-HP103": ((1390, 220), (1390, 248)),
    "DIG-TK110": ((175, 420), (268, 425)),
    "DIG-TK111": ((315, 420), (268, 457)),
    "DIG-PU112": ((175, 625), (226, 616)),
    "DIG-PU113": ((315, 625), (226, 660)),
    "GRD-ML120": ((510, 377), (565, 399)),
    "GRD-PU121": ((665, 377), (705, 395)),
    "EVP-TK130": ((850, 392), (965, 331)),
    "EVP-TK131": ((1035, 392), (1077, 331)),
    "EVP-PU132": ((1215, 392), (1200, 436)),
    "CLR-TK140": ((500, 540), (500, 565)),
    "CLR-TK141": ((610, 540), (600, 565)),
    "CLR-PU142": ((555, 644), (478, 695)),
    "PRC-TK150": ((755, 560), (735, 591)),
    "PRC-TK151": ((895, 560), (792, 591)),
    "PRC-TK152": ((1035, 560), (857, 591)),
    "PRC-PU153": ((895, 638), (800, 644)),
    "CAL-KL160": ((1155, 582), (1220, 596)),
    "CAL-FN161": ((1250, 582), (1258, 552)),
    "HYD-PU210": ((525, 752), (508, 767)),
    "HYD-PU220": ((687, 752), (585, 767)),
    "HYD-DF230": ((847, 752), (786, 750)),
    "FLT-PU250": ((1017, 745), (1056, 764)),
    "ALS-TK260": ((1153, 745), (1132, 758)),
    "ALS-TK261": ((1250, 745), (1230, 758)),
    "TNK-TK270": ((1400, 351), (1388, 342)),
    "TNK-PU271": ((1510, 351), (1450, 375)),
    "LIM-SL280": ((1470, 444), (1395, 441)),
    "PWR-PU290": ((1400, 565), (1470, 597)),
    "PWR-TK291": ((1510, 565), (1538, 550)),
    "WKS-WS301": ((1480, 662), (1415, 659)),
    "LAB-LB310": ((1455, 782), (1438, 745)),
    "WTR-TK320": ((585, 837), (470, 839)),
    "WTR-PU321": ((1040, 837), (1090, 839)),
}


def _move(forward: bool) -> None:
    connection = op.get_bind()
    for equipment_id, (old, new) in POSITIONS.items():
        source, target = (old, new) if forward else (new, old)
        connection.execute(
            sa.text("UPDATE hazards SET x = :nx, y = :ny WHERE equipment_id = :eid AND x = :ox AND y = :oy"),
            {"eid": equipment_id, "ox": source[0], "oy": source[1], "nx": target[0], "ny": target[1]},
        )


def upgrade() -> None:
    _move(True)


def downgrade() -> None:
    _move(False)
