"""Draw the evaluation ads: random with a fixed seed, by source and ad language, then split dev and test.

Writes eval_data/ads.jsonl, which holds real ad text and must stay out of git. The German detector
plays no part in the selection. Refuses to overwrite an existing sample, so labels keep their ads.
"""

import json
import random
import sys
from collections import Counter
from pathlib import Path

from germany_jobs_mcp.dedupe import company_key
from germany_jobs_mcp.filters.other import ad_language, in_location
from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.sources import arbeitnow, boards
from germany_jobs_mcp.sources.common import html_to_text

SEED = 20261129
QUOTA = {("boards", "en"): 40, ("arbeitnow", "en"): 40, ("boards", "de"): 20, ("arbeitnow", "de"): 20}
PER_COMPANY = 3
DEV = 40
OUT = Path(__file__).resolve().parents[1] / "eval_data" / "ads.jsonl"


def sample(pool: list[dict], seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    pool = sorted(pool, key=lambda a: a["id"])
    rng.shuffle(pool)
    left = dict(QUOTA)
    per_company: Counter = Counter()
    seen: set[tuple[str, str]] = set()
    chosen = []
    for ad in pool:
        stratum = (ad["source"], ad["language"])
        company = company_key(ad["company"])
        job = (company, ad["title"].casefold())
        if left.get(stratum, 0) and per_company[company] < PER_COMPANY and job not in seen:
            left[stratum] -= 1
            per_company[company] += 1
            seen.add(job)
            chosen.append(ad)
    rng.shuffle(chosen)
    dev = round(len(chosen) * DEV / sum(QUOTA.values()))
    return [ad | {"split": "dev" if i < dev else "test"} for i, ad in enumerate(chosen)]


def _ad(source: str, job_id: str, company: str, title: str, text: str, url: str) -> dict:
    return {
        "id": job_id,
        "source": source,
        "company": company,
        "title": title,
        "language": ad_language(text),
        "url": url,
        "text": text,
    }


def collect() -> list[dict]:
    pool = []
    for company in boards.load_companies():
        try:
            jobs = boards.fetch_board(company)
        except HttpError as e:
            print(f"boards {company['slug']}: {e}", file=sys.stderr)
            continue
        pool += [
            _ad(
                "boards",
                f"boards:{company['slug']}:{j['key']}",
                company["name"],
                j["title"],
                j["description"],
                j["url"],
            )
            for j in jobs
            if boards.is_german(company, j["location"])
        ]
    try:
        for _, items in arbeitnow._pages():
            for raw in items:
                url = raw.get("url", "")
                if url.startswith("https://www.arbeitnow.com/") and in_location(raw.get("location", ""), "Germany"):
                    text = html_to_text(raw.get("description", ""))
                    job_id = arbeitnow._job_id(raw)
                    pool.append(_ad("arbeitnow", job_id, raw.get("company_name", ""), raw.get("title", ""), text, url))
    except HttpError as e:
        print(f"arbeitnow stopped early: {e}", file=sys.stderr)
    return list({ad["id"]: ad for ad in pool}.values())


def main() -> None:
    if OUT.exists():
        sys.exit(f"{OUT} exists; move it away first if you really want a new sample (labels belong to this one)")
    pool = collect()
    ads = sample(pool)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in ads), encoding="utf-8")
    print(f"pool {len(pool)}, sampled {len(ads)}")
    got = Counter((a["source"], a["language"]) for a in ads)
    for stratum, want in QUOTA.items():
        print(f"  {stratum[0]} {stratum[1]}: {got[stratum]} of {want}")


if __name__ == "__main__":
    main()
