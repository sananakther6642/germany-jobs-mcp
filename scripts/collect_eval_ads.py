"""Draw the evaluation ads: random with a fixed seed, by source and ad language, then split dev and test.

Writes eval_data/ads.jsonl, which holds real ad text and must stay out of git. The German detector
plays no part in the selection. Refuses to overwrite an existing sample, so labels keep their ads.

Usage: collect_eval_ads.py            the first round
       collect_eval_ads.py --round2   100 more ads, englishjobs snippets and their full ads included
       collect_eval_ads.py --fit      50 ads to label apply, maybe or no, for the fit score
"""

import datetime as dt
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

from germany_jobs_mcp.dedupe import company_key, same_city, similar_title
from germany_jobs_mcp.filters import fit
from germany_jobs_mcp.filters.other import ad_language, in_location, is_entry_level_blocked
from germany_jobs_mcp.http import HttpError, fetch
from germany_jobs_mcp.sources import arbeitnow, boards, discover, englishjobs
from germany_jobs_mcp.sources.common import html_to_text, matches_query

SEED = 20261129
QUOTA = {("boards", "en"): 40, ("arbeitnow", "en"): 40, ("boards", "de"): 20, ("arbeitnow", "de"): 20}
PER_COMPANY = 3
DEV = 40
OUT = Path(__file__).resolve().parents[1] / "eval_data" / "ads.jsonl"
ROUND2_QUOTA = {
    ("boards", "en"): 25,
    ("arbeitnow", "en"): 25,
    ("boards", "de"): 10,
    ("arbeitnow", "de"): 10,
    ("englishjobs", "en"): 22,
    ("englishjobs_full", "en"): 8,
}
FIT_SIZE = 50
_QUERIES = ("software engineer", "test engineer", "developer", "data engineer")


def _job_of(ad: dict) -> tuple[str, str]:
    return company_key(ad["company"]), ad["title"].casefold()


def sample(
    pool: list[dict], seed: int = SEED, quota: dict | None = None, dev: int = DEV, used: list[dict] | None = None
) -> list[dict]:
    quota = QUOTA if quota is None else quota
    rng = random.Random(seed)
    pool = sorted(pool, key=lambda a: a["id"])
    rng.shuffle(pool)
    left = dict(quota)
    per_company: Counter = Counter()
    seen = {_job_of(a) for a in used or []}
    taken = {a["id"] for a in used or []}
    chosen = []
    for ad in (a for a in pool if a["id"] not in taken):
        stratum = (ad["source"], ad["language"])
        company = company_key(ad["company"])
        job = _job_of(ad)
        if left.get(stratum, 0) and per_company[company] < PER_COMPANY and job not in seen:
            left[stratum] -= 1
            per_company[company] += 1
            seen.add(job)
            chosen.append(ad)
    rng.shuffle(chosen)
    dev = round(len(chosen) * dev / sum(quota.values()))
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


def collect_englishjobs(full: int = 20) -> list[dict]:
    """Snippets as the site shows them, and up to `full` of the same ads in full from the companies' boards."""
    rows = []
    try:
        for query in _QUERIES:
            for page in (1, 2):
                url = f"{englishjobs._BASE}{englishjobs._path(query, 'germany')}?sort=date&format=md&page={page}"
                rows += englishjobs.parse(fetch(url, ttl=3600), dt.date.today())
    except HttpError as e:
        print(f"englishjobs stopped early: {e}", file=sys.stderr)
    rows = list({row["link"]: row for row in rows}.values())
    random.Random(SEED).shuffle(rows)
    ads, resolved = [], 0
    for row in rows:
        key = f"{company_key(row['company'])}:{len(ads)}"
        ad = _ad("englishjobs", f"englishjobs:{key}", row["company"], row["title"], row["snippet"], row["link"])
        ads.append(ad | {"language": "en"})  # a snippet is too short to tell
        if resolved >= full:
            continue
        try:
            answer = discover.find(row["company"])
            for raw in boards.fetch_board(answer["company"]) if answer["found"] else []:
                if similar_title(raw["title"], row["title"]) and same_city(raw["location"], row["city"]):
                    args = (row["company"], row["title"], raw["description"], raw["url"])
                    ads.append(_ad("englishjobs_full", f"englishjobs_full:{key}", *args))
                    resolved += 1
                    break
        except (HttpError, ValueError) as e:
            print(f"no full ad for {row['company']}: {e}", file=sys.stderr)
    return ads


def fit_sample(pool: list[dict], roles: list[str], used: list[dict], seed: int = SEED) -> list[dict]:
    """English ads whose title has a wanted role and is open to a starter: what a real search would return."""
    wanted = [
        a
        for a in pool
        if a["language"] == "en"
        and any(matches_query(a["title"], "", role) for role in roles)
        and not is_entry_level_blocked(a["title"], "")
    ]
    sources = {(a["source"], a["language"]) for a in wanted}
    # no fixed share per source: take FIT_SIZE at random
    ads = sample(wanted, seed, dict.fromkeys(sources, len(wanted)), 0, used)
    return ads[:FIT_SIZE]


def _write(path: Path, ads: list[dict]) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in ads), encoding="utf-8")


def _read(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x] if path.exists() else []


def main() -> None:
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    out = OUT.with_name({"--round2": "ads_round2.jsonl", "--fit": "ads_fit.jsonl"}.get(kind, OUT.name))
    if out.exists():
        sys.exit(f"{out} exists; move it away first if you really want a new sample (labels belong to this one)")
    used = _read(OUT) + _read(OUT.with_name("ads_round2.jsonl"))
    pool = collect()
    if kind == "--fit":
        if not os.environ.get(fit.ENV):
            sys.exit(f"set {fit.ENV} first: the sample takes its role words from the profile")
        quota, ads = {}, fit_sample(pool, fit.profile()["roles"], used)
    elif kind == "--round2":
        quota = ROUND2_QUOTA
        ads = sample(pool + collect_englishjobs(), SEED + 1, quota, 0, used)
    else:
        quota, ads = QUOTA, sample(pool)
    _write(out, ads)
    print(f"pool {len(pool)}, sampled {len(ads)} to {out}")
    got = Counter((a["source"], a["language"]) for a in ads)
    for stratum, want in quota.items():
        print(f"  {stratum[0]} {stratum[1]}: {got[stratum]} of {want}")


if __name__ == "__main__":
    main()
