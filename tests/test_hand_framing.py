from PIL import Image

from evaluation.hand_framing import choose_target, framed, matches, outcome
from shms.detection.base import Box, DetectorResult, Suggestion


def test_paired_hand_diagnostic_uses_same_target_and_distinguishes_abstention():
    hand = Box("hands", 1.0, 0.4, 0.4, 0.6, 0.6)
    glove = Box("gloves", 1.0, 0.1, 0.1, 0.3, 0.3)
    image = Image.new("RGB", (200, 200))
    assert choose_target([hand, glove], image.size) == ("annotated_glove", glove)
    assert choose_target([hand], image.size) == ("reference_bare", hand)
    assert choose_target([hand], (24, 24)) is None
    sizes = {}
    for mode in ("tight", "wider", "padded"):
        view, local = framed(image, hand, mode)
        sizes[mode] = view.size
        assert abs((local.x2 - local.x1) * view.width - 40) < 0.001
        assert abs((local.y2 - local.y1) * view.height - 40) < 0.001
        assert matches(local, local)
    assert sizes == {"tight": (50, 50), "padded": (100, 100), "wider": (120, 120)}
    checked = DetectorResult("fixture", [Suggestion("no_gloves", 0.9, [hand])], 1)
    assert outcome(checked, hand) == "missing_glove_suggested"
    assert outcome(checked, glove) == "no_matching_hand_assessment"
    checked.suggestions.clear()
    checked.visible_parts = {"no_gloves": [glove]}
    assert outcome(checked, glove) == "hand_assessed_without_alert"
