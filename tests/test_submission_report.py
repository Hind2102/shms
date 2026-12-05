"""The submitted Git revision belongs in the course's fourth main section."""

import re
from pathlib import Path


def test_course_report_sections_and_repository_reference():
    source = (Path(__file__).resolve().parents[1] / "docs/FINAL_REPORT_DRAFT.md").read_text()
    assert re.findall(r"^## (.+)$", source, re.M) == [
        "Abstract",
        "1. Motivation and objectives",
        "2. Architecture and implementation",
        "3. Testing, evaluation and results",
        "4. Deliverables, setup and use",
        "5. Conclusion",
    ]
    section = source.split("## 4. Deliverables, setup and use")[1].split("## 5. Conclusion")[0]
    assert "Repository: https://github.com/Hind2102/shms" in section
