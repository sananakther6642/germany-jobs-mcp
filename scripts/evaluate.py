"""Score the German detector against the hand labels.

Usage: uv run python scripts/evaluate.py          # dev ads, with disagreements, for tuning
       uv run python scripts/evaluate.py --test   # unseen ads, counts only, once the detector is frozen
"""

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

from germany_jobs_mcp.filters.german import german_required

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "eval_data"


def score(ads: list[dict], labels: dict[str, str]) -> dict:
    missing = [a for a in ads if a["id"] not in labels]
    if missing:
        sys.exit(f"{len(missing)} ad(s) not labelled yet: run scripts/label.py")
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "unclear": 0}
    disagreements = []
    for ad in ads:
        truth = labels[ad["id"]]
        if truth == "unclear":
            counts["unclear"] += 1
            continue
        phrase = german_required(ad["text"])
        cell = ("tp" if phrase else "fn") if truth == "required" else ("fp" if phrase else "tn")
        counts[cell] += 1
        if cell in ("fp", "fn"):
            disagreements.append({"id": ad["id"], "label": truth, "phrase": phrase})
    flagged = counts["tp"] + counts["fp"]
    required = counts["tp"] + counts["fn"]
    return {
        "counts": counts,
        "precision": counts["tp"] / flagged if flagged else None,
        "recall": counts["tp"] / required if required else None,
        "disagreements": disagreements,
    }


def main() -> None:
    split = "test" if "--test" in sys.argv[1:] else "dev"
    from label import load_ads  # same folder

    ads = [a for a in load_ads(DATA / "ads.jsonl") if a["split"] == split]
    labels = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
    result = score(ads, labels)
    commit = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True, text=True)
    report = {"split": split, "date": dt.date.today().isoformat(), "commit": commit.stdout.strip(), "ads": len(ads)}
    report |= {k: result[k] for k in ("counts", "precision", "recall")}
    if split == "test":
        history = DATA / "test_runs.jsonl"
        if history.exists():
            print("WARNING: the test ads were scored before; say so wherever you publish these numbers")
        with history.open("a", encoding="utf-8") as f:
            f.write(json.dumps(report) + "\n")
    print(json.dumps(report, indent=1))
    if split == "dev":
        for d in result["disagreements"]:
            print(f"{d['id']}  labelled {d['label']}  matched: {d['phrase']!r}")


if __name__ == "__main__":
    main()
