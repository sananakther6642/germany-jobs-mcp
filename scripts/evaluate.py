"""Score the German detector and the fit score against the hand labels.

Usage: uv run python scripts/evaluate.py          # dev ads, with disagreements, for tuning
       uv run python scripts/evaluate.py --test   # unseen ads, counts only, once the detector is frozen
       uv run python scripts/evaluate.py --round2 # the second round, counts only, englishjobs apart
       uv run python scripts/evaluate.py --fit    # precision at 10 of the fit score (set GERMAN_JOBS_PROFILE)
"""

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

from germany_jobs_mcp.filters.german import german_required
from germany_jobs_mcp.sources.common import build_job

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


def _fit_score(ad: dict) -> int:
    job = build_job(
        id=ad["id"],
        title=ad["title"],
        company=ad["company"],
        location="",
        posted=None,
        date_origin="company",
        source="boards",
        url="",
        description=ad["text"],
    )
    if job.fit is None:
        sys.exit("set GERMAN_JOBS_PROFILE to a profile that can be read")
    return job.fit["score"]


def fit_precision(ads: list[dict], labels: dict[str, str], k: int = 10) -> dict:
    """How many of the k best-scored ads the person would apply to."""
    missing = [a for a in ads if a["id"] not in labels]
    if missing:
        sys.exit(f"{len(missing)} ad(s) not labelled yet: run scripts/label.py --fit")
    best = [labels[a["id"]] for a in sorted(ads, key=lambda a: (-_fit_score(a), a["id"]))[:k]]
    return {
        "k": len(best),
        "ads": len(ads),
        "apply": best.count("apply") / len(best),
        "apply_or_maybe": (best.count("apply") + best.count("maybe")) / len(best),
        "apply_among_all": [labels[a["id"]] for a in ads].count("apply") / len(ads),
    }


def main() -> None:
    from label import load_ads  # same folder

    if "--fit" in sys.argv[1:]:
        labels = json.loads((DATA / "labels_fit.json").read_text(encoding="utf-8"))
        print(json.dumps(fit_precision(load_ads(DATA / "ads_fit.jsonl"), labels), indent=1))
        return
    round2 = "--round2" in sys.argv[1:]
    split = "test" if round2 or "--test" in sys.argv[1:] else "dev"
    suffix = "_round2" if round2 else ""
    ads = [a for a in load_ads(DATA / f"ads{suffix}.jsonl") if a["split"] == split]
    labels = json.loads((DATA / f"labels{suffix}.json").read_text(encoding="utf-8"))
    result = score(ads, labels)
    commit = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True, text=True)
    report = {"split": split, "date": dt.date.today().isoformat(), "commit": commit.stdout.strip(), "ads": len(ads)}
    report |= {k: result[k] for k in ("counts", "precision", "recall")}
    if round2:  # snippets hide most of an ad, so their numbers must not be mixed with the full texts
        report["by_source"] = {
            source: {
                k: v
                for k, v in score([a for a in ads if a["source"] == source], labels).items()
                if k != "disagreements"
            }
            for source in sorted({a["source"] for a in ads})
        }
    if split == "test":
        history = DATA / f"test_runs{suffix}.jsonl"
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
