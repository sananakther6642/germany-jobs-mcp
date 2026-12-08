"""Label the evaluation ads by hand. Shows one ad at a time and never what the detector thinks.

Usage: uv run python scripts/label.py            the first round
       uv run python scripts/label.py --round2   the second round
       uv run python scripts/label.py --fit      would you apply? (the score is never shown)
Read docs/labelling_rule.md first. Every answer is saved at once, so you can quit and resume.
"""

import json
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADS = ROOT / "eval_data" / "ads.jsonl"
LABELS = ROOT / "eval_data" / "labels.json"
ANSWERS = {"r": "required", "n": "not_required", "u": "unclear"}
PROMPT = "German required?  [r]equired  [n]ot required  [u]nclear  [b]ack  [q]uit > "
FIT_ANSWERS = {"a": "apply", "m": "maybe", "n": "no"}
FIT_PROMPT = "Would you apply?  [a]pply  [m]aybe  [n]o  [b]ack  [q]uit > "


def load_ads(path: Path = ADS) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def _save(path: Path, labels: dict[str, str]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(labels, indent=1), encoding="utf-8")
    tmp.replace(path)


def _screen(ad: dict, done: int, total: int) -> str:
    body = "\n".join(textwrap.fill(line, 100) for line in ad["text"].splitlines())
    return f"\n{'=' * 100}\n{done + 1} of {total}\n{ad['title']}\n{ad['company']}\n{'-' * 100}\n{body}\n"


def run(
    ads: list[dict],
    path: Path,
    ask: Callable[[str], str] = input,
    show: Callable[[str], object] = print,
    answers: dict[str, str] = ANSWERS,
    prompt: str = PROMPT,
) -> None:
    labels = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    i = next((n for n, ad in enumerate(ads) if ad["id"] not in labels), len(ads))
    while i < len(ads):
        show(_screen(ads[i], i, len(ads)))
        answer = ask(prompt).strip().lower()
        while answer not in (*answers, "b", "q"):
            answer = ask(prompt).strip().lower()
        if answer == "q":
            break
        if answer == "b":
            i = max(0, i - 1)
            continue
        labels[ads[i]["id"]] = answers[answer]
        _save(path, labels)
        i += 1
    show(f"labelled {len(labels)} of {len(ads)}")


if __name__ == "__main__":
    kind = sys.argv[1].removeprefix("--") if len(sys.argv) > 1 else ""
    ads = ADS.with_name(f"ads_{kind}.jsonl") if kind else ADS
    if not ads.exists():
        sys.exit(f"no ads yet: run scripts/collect_eval_ads.py {'--' + kind if kind else ''} first")
    try:
        asked = {"answers": FIT_ANSWERS, "prompt": FIT_PROMPT} if kind == "fit" else {}
        run(load_ads(ads), LABELS.with_name(f"labels_{kind}.json") if kind else LABELS, **asked)
    except (KeyboardInterrupt, EOFError):
        print("\nstopped; your answers are saved")
