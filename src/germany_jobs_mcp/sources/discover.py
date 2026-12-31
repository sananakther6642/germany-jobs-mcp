"""Find a company's job board from its career page address or its name.

A caller's address is never fetched: only the board's name is read from it. A company name costs at most one
request per system, and the answer is kept for 30 days.
"""

import json
import os
import re
import threading
import time
import tomllib
from pathlib import Path
from typing import Any

from germany_jobs_mcp.dedupe import company_key
from germany_jobs_mcp.http import HttpError
from germany_jobs_mcp.sources import boards

_KEEP = 30 * 86400
# the order in which a name is tried, most common system first
_BY_NAME = ("personio", "greenhouse", "ashby", "lever", "recruitee")
# career page address -> system, host key
_ADDRESSES = (
    # an embedded board names the company in "for=", not in the path
    (
        r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/"
        r"(?:embed/job_(?:board|app)\?(?:[^#]*&)?for=|(?!embed/))([\w.-]+)",
        "greenhouse",
        "",
    ),
    (r"jobs\.ashbyhq\.com/([\w.-]+)", "ashby", ""),
    (r"jobs\.lever\.co/([\w.-]+)", "lever", ""),
    (r"jobs\.eu\.lever\.co/([\w.-]+)", "lever", "eu"),
    (r"(?!www\.)([a-zA-Z0-9-]+)\.recruitee\.com", "recruitee", ""),
    (r"([a-zA-Z0-9-]+)\.jobs\.personio\.de", "personio", ""),
    (r"([a-zA-Z0-9-]+)\.jobs\.personio\.com", "personio", "com"),
)


def from_url(url: str) -> dict[str, str] | None:
    """The board named by a career page address, or None."""
    host_name, slash, path = re.sub(r"^https?://", "", url.strip(), flags=re.I).partition("/")
    address = host_name.lower() + slash + path
    for pattern, ats, host in _ADDRESSES:
        if match := re.match(pattern + r"(?=[/?#&]|$)", address):
            return {"name": match[1], "ats": ats, "slug": match[1]} | ({"host": host} if host else {})
    return None


def _slug(name: str) -> str:
    spelled = company_key(name).translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    return re.sub(r"[^a-z0-9-]", "", spelled)


def _store() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "germany-jobs-mcp" / "discovered.json"


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_store().read_text(encoding="utf-8"))
        return {key: answer for key, answer in data.items() if time.time() - answer["at"] < _KEEP}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


_writing = threading.Lock()  # tool calls run side by side


def _remember(key: str, answer: dict[str, Any]) -> None:
    with _writing:
        try:
            _store().parent.mkdir(parents=True, exist_ok=True)
            tmp = _store().with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(_load() | {key: answer | {"at": time.time()}}), encoding="utf-8")
            tmp.replace(_store())
        except OSError:
            pass  # the cache is optional


def _probe(candidates: list[dict[str, str]], accept_empty: bool) -> tuple[dict[str, Any], bool]:
    """Ask the candidates in turn. The flag says whether the answer is firm enough to keep."""
    firm = True
    for company in candidates:
        try:
            boards.check_company(company)
            jobs = boards.read_feed(boards.board_url(company), company, retries=0)
        except ValueError:
            continue
        except HttpError as e:
            if e.status == 429 or (e.status or 0) >= 500 or str(e).startswith("request failed"):
                firm = False
            continue
        if jobs or accept_empty:
            german = sum(boards.is_german(company, job["location"]) for job in jobs)
            return {"found": True, "company": company, "jobs": len(jobs), "jobs_in_germany": german}, True
    note = "No board found." if firm else "No board found, but some systems could not be checked; try again later."
    return {"found": False, "note": note + " A career page address finds it for sure."}, firm


def _add(company: dict[str, str]) -> str:
    """Append the company to the user's list. What the file holds stays as it is."""
    boards.check_company(company)
    path = boards.own_list()
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    lines = "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in company.items())
    block = ("\n" if old and not old.endswith("\n") else "") + "\n[[company]]\n" + lines
    tomllib.loads(old + block)  # never leave a file that cannot be read
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(block)
    return str(path)


def find(name: str = "", career_url: str = "", add: bool = False) -> dict[str, Any]:
    """Find a company's board. add=True appends a board found to the user's company list."""
    name = name.strip()
    board = from_url(career_url) if career_url else None
    if board:
        board["name"] = name or board["name"]
    elif not name:
        if career_url:
            return {"found": False, "note": "That address is not on one of the five supported job board systems."}
        raise ValueError("give a company name or its career page address")

    for listed in boards.load_companies():
        same_board = board and all(listed.get(key, "") == board.get(key, "") for key in ("ats", "slug", "host"))
        if same_board or (not board and company_key(listed["name"]) == company_key(name)):
            return {"found": True, "listed": True, "company": listed}

    # the same slug on another host is another company's board
    key = (
        ":".join(filter(None, (board["ats"], board.get("host"), board["slug"])))
        if board
        else f"name:{company_key(name)}"
    )
    answer = _load().get(key)
    if answer is None:
        slug = _slug(name)
        candidates = [board] if board else [{"name": name, "ats": ats, "slug": slug} for ats in _BY_NAME if slug]
        answer, firm = _probe(candidates, accept_empty=board is not None)
        if firm:
            _remember(key, answer)
    answer = {k: v for k, v in answer.items() if k != "at"}
    if not answer["found"]:
        return answer
    answer["listed"] = False
    if board:  # the stored answer may hold the name from an earlier call
        answer["company"] = answer["company"] | {"name": board["name"]}
    else:
        answer["note"] = "A name can belong to another company: check a job link before you rely on this."
    if add:
        answer["added_to"] = _add(answer["company"])
    return answer
