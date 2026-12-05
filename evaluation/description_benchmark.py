"""Run the frozen, synthetic description challenge or rescore its saved predictions offline."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from shms import description_model, observation_taxonomy

FIXTURE_DIGESTS = {
    "v1": "28ed325c61590ac26a99857487af06f249a0b762f456cb3604c3b62698edbe56",
    "v2": "f76e1bdd202c242417eacbb08d49c62ae65e2a13d559b9dd264841ecc500c240",
}
LABEL_SOURCES = {
    "v1": "Synthetic reference descriptions and labels specified before inference by the implementing assistant. No human annotators.",
    "v2": "Separately authored synthetic descriptions and labels from the taxonomy implementation agent, without reading the classifier prompt or initial benchmark. Frozen before evaluation. No human annotators.",
}


def cases(version):
    fixture = Path(__file__).with_name(f"description_cases_{version}.tsv")
    if hashlib.sha256(fixture.read_bytes()).hexdigest() != FIXTURE_DIGESTS[version]:
        raise ValueError("The frozen description fixture has changed.")
    result = []
    for line in fixture.read_text().splitlines():
        case_id, text, label = line.split("\t")
        observations = []
        if label not in ("no_hazard", "needs_clarification"):
            for obs in label.split(","):
                primary, *tags = obs.split("+")
                category, _, subtype = primary.partition(":")
                row = observation_taxonomy.by_id()[category]
                observation_taxonomy.validate_choice(row["group"], category, subtype or None)
                if any(tag not in observation_taxonomy.by_id() for tag in tags):
                    raise ValueError("Unknown secondary reference category.")
                observations.append({"category": category, "subtype": subtype or None, "tags": tags})
        result.append(
            {
                "id": case_id,
                "description": text,
                "status": "suggestions" if observations else label,
                "observations": observations,
            }
        )
    if len(result) != len({r["id"] for r in result}):
        raise ValueError("Repeated fixture ID.")
    return result


def _categories(rows):
    return {code for obs in rows for code in [obs["category"], *obs["tags"]]}


def _signatures(rows):
    return Counter((r["category"], r["subtype"], tuple(sorted(r["tags"]))) for r in rows)


def _ratio(num, den):
    return round(num / den, 4) if den else None


def score(reference: list[dict], predictions: list[dict], ids: list[str]) -> dict:
    by_id = {row["id"]: row for row in predictions}
    if len(predictions) != len(reference) or set(by_id) != {row["id"] for row in reference}:
        raise ValueError("Every frozen case must have exactly one prediction or recorded failure.")
    classes = {c: Counter(tp=0, fp=0, fn=0) for c in ids}
    statuses = Counter()
    ref_counts = Counter()
    status_hits = Counter()
    findings = []
    exact_sets = all_correct = n_reference = n_predicted = multi = multi_correct = 0
    for wanted in reference:
        actual = by_id[wanted["id"]]
        ref, pred = wanted["observations"], actual["observations"]
        ref_labels, pred_labels = _categories(ref), _categories(pred)
        for c, bucket in classes.items():
            if c in ref_labels:
                bucket["tp" if c in pred_labels else "fn"] += 1
            elif c in pred_labels:
                bucket["fp"] += 1
        rs, ps = wanted["status"], actual["status"]
        ref_counts[rs] += 1
        statuses[ps] += 1
        status_hits[rs] += ps == rs
        n_reference += len(ref)
        n_predicted += len(pred)
        # Abstaining correctly and a true no-hazard control each require their intended status.
        exact_sets += rs == ps and ref_labels == pred_labels
        correct = rs == ps and _signatures(ref) == _signatures(pred)
        all_correct += correct
        if len(ref) > 1:
            multi += 1
            multi_correct += correct
        if not correct:
            findings.append(wanted["id"])
    totals = sum(classes.values(), Counter())
    per_cat = {}
    for code, counts in classes.items():
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        per_cat[code] = dict(counts, support=tp + fn, precision=_ratio(tp, tp + fp), recall=_ratio(tp, tp + fn))
    tp, fp, fn = totals["tp"], totals["fp"], totals["fn"]
    return {
        "n_descriptions": len(reference),
        "reference_occurrences": n_reference,
        "predicted_occurrences": n_predicted,
        "multi_occurrence_cases": multi,
        "fully_correct_multi": multi_correct,
        "fully_correct": all_correct,
        "exact_category_sets_and_status": exact_sets,
        "micro": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
            "f1": _ratio(2 * tp, 2 * tp + fp + fn),
        },
        "unclear": {
            "reference": ref_counts["needs_clarification"],
            "predicted": statuses["needs_clarification"],
            "correct": status_hits["needs_clarification"],
        },
        "no_hazard": {
            "reference": ref_counts["no_hazard"],
            "predicted": statuses["no_hazard"],
            "correct": status_hits["no_hazard"],
        },
        "unavailable": statuses["unavailable"],
        "per_category": per_cat,
        "mismatch_ids": findings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rescore", type=Path, help="Use a saved real model run without contacting the service.")
    parser.add_argument("--out", type=Path, help="Write a new results file. Existing results are preserved.")
    parser.add_argument("--model-digest", help="Installed Ollama model digest from the server /api/tags.")
    parser.add_argument(
        "--fixture",
        choices=FIXTURE_DIGESTS,
        help="Live input fixture (default v2); rescore detects the stored version.",
    )
    args = parser.parse_args()
    version = args.fixture or "v2"
    if args.rescore:
        result = json.loads(args.rescore.read_text())
        version = result.get("dataset", "").removeprefix("description-cases-")
        if args.fixture and args.fixture != version:
            parser.error("Requested fixture differs from the saved run.")
        if version not in FIXTURE_DIGESTS or result.get("fixture_sha256") != FIXTURE_DIGESTS[version]:
            parser.error("Stored results do not use this fixture.")
    else:
        if not args.out or args.out.exists():
            parser.error("A new --out filename is required for a live run.")
        predicted = []
        for case in cases(version):
            try:
                response = description_model.classify(case["description"])
            except description_model.ModelUnavailable as exc:
                response = {"status": "unavailable", "observations": [], "error": str(exc)}
            predicted.append({"id": case["id"], **response})
            print(f"{case['id']} {response['status']}", flush=True)
        result = {
            "dataset": f"description-cases-{version}",
            "fixture_sha256": FIXTURE_DIGESTS[version],
            "label_source": LABEL_SOURCES[version],
            "model": description_model.model_id(),
            "model_digest": args.model_digest,
            "prompt": description_model.PROMPT_VERSION,
            "taxonomy": observation_taxonomy.VERSION,
            "adapter_sha256": hashlib.sha256(Path(description_model.__file__).read_bytes()).hexdigest(),
            "catalog_sha256": hashlib.sha256(
                json.dumps(observation_taxonomy.catalog(), ensure_ascii=False, sort_keys=True).encode()
            ).hexdigest(),
            "predictions": predicted,
        }
    result["scores"] = score(cases(version), result["predictions"], list(observation_taxonomy.by_id()))
    if args.out:
        with args.out.open("x") as output:
            output.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result["scores"], indent=2))


if __name__ == "__main__":
    main()
