<div align="center">

# germany-jobs-mcp

[![Germany Jobs MCP server](https://mcprush.com/badge/germany-jobs-mcp/card.svg)](https://mcprush.com/to/germany-jobs-mcp?ref=badge)

**Recent jobs in Germany. Searched in English. Run on your own machine.**

[![PyPI](https://img.shields.io/pypi/v/germany-jobs-mcp)](https://pypi.org/project/germany-jobs-mcp/)
[![CI](https://github.com/sananakther6642/germany-jobs-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/sananakther6642/germany-jobs-mcp/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://python.org)
[![MCP](https://img.shields.io/badge/MCP-stdio-green.svg)](https://modelcontextprotocol.io)
[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/LICENSE)

*Search company career boards · Filter ads that require German · Remove duplicates · Check your tracker · No accounts, no API keys*

</div>

<!-- mcp-name: io.github.sananakther6642/germany-jobs-mcp -->

---

An MCP server that lets an assistant search recent jobs in Germany on 160 company career boards, Arbeitnow and
englishjobs.de, filtered for English-friendly and entry-level roles.

Searching job sites by hand, or with one-off scripts, gives uneven results. This server returns the same
fields for every source, says what its filters dropped, and says what it could not check.

## Example

A real run of version 1.0.0 on 2026-12-09 with `search_jobs(query="robotics", days=14, limit=8)`.
The company column is left out here.

| Posted | Title | Location | Source | German required |
|---|---|---|---|---|
| 2026-12-08 | Robotics Software Engineer - Grasping | Munich | englishjobs | unknown |
| 2026-12-07 | Robotics Software Engineer (m/f/d) AI Tools & Integration | Munich, Bavaria | arbeitnow | no |
| 2026-12-07 | Robotics Data Engineer (m/f/d) Data Generation & Curation | Munich, Bavaria | arbeitnow | no |
| 2026-12-06 | Forward Deployed Robotics Application Engineer | Munich | arbeitnow | no |
| 2026-12-05 | Software Engineer – Robotics Swarming (All Genders) | Munich, Bavaria | arbeitnow | no |
| 2026-12-05 | Robotics Software Engineer (m/f/d) – Mobile Robotic Platform & Infrastructure | Munich, Bavaria | arbeitnow | no |
| 2026-12-09 | PhD - Embodiment-Aware Transfer of Human Skills to Robots | Baden-Baden | englishjobs | unknown |
| 2026-12-08 | Postdoc: Agentic Ai For Self-Driving Labs In Materials Science | Schwarzenbek | englishjobs | unknown |

The same answer reported 12,249 ads read and how many each filter dropped: 6,493 by date, 3,337 by location,
2,320 by query, 73 as not entry level, 3 as needing German and 1 duplicate. It also reported one limit: Arbeitnow's
page cap was reached, so older ads were not checked.

## Install

Coming from 0.x? Remove the argument after `germany-jobs-mcp` in your settings. `all` still starts, with a warning.
The other old arguments stop with an explanation.

You need [uv](https://docs.astral.sh/uv/). It runs the package from PyPI:

```
uvx germany-jobs-mcp --help
```

### Claude Code

```
claude mcp add germany-jobs -- uvx germany-jobs-mcp
```

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "germany-jobs": {
      "command": "uvx",
      "args": ["germany-jobs-mcp"]
    }
  }
}
```

No environment variable is needed. The `GERMAN_JOBS_...` ones below are all optional. Some directories generate an `env`
block with values such as `your-german-jobs-profile-here`: delete every line you have not filled in yourself, because a
made-up path is reported as a file that cannot be read.

Then ask, for example: "Find entry-level English software jobs in Germany posted this week."

## Tools

One stdio server, started with `germany-jobs-mcp`.

| Tool | What it does |
|---|---|
| `search_jobs` | search all sources, or the ones named in `sources`, with duplicates removed |
| `get_job` | one job by its id, with the full text where the source gives it |
| `find_company` | find a company's job board from its career page address or name, and add it to your list |
| `check_applied`, `list_applications` | read your own tracker (only when `GERMAN_JOBS_TRACKER_DB` is set) |

It also has the resources `germany-jobs://companies` (the boards searched) and `germany-jobs://profile` (the TOML
file named by `GERMAN_JOBS_PROFILE`), and a `daily_search` prompt that shows the jobs new since your last search.

```mermaid
flowchart LR
    client[MCP client] --> server[germany-jobs]
    server --> boards & arbeitnow & englishjobs
    boards & arbeitnow & englishjobs --> filters[filters]
    filters --> dedupe[remove duplicates]
    tracker[(your tracker, read-only)] -.-> dedupe
    dedupe --> client
```

## search_jobs

| Argument | Default | Meaning |
|---|---|---|
| `query` | `""` | one word may appear anywhere in the title or text. Several words must all be in the title, or stand together as a phrase in the text. Words match whole (in German ads, words of 5 or more letters also match inside longer words). `QA OR test automation` searches several roles. Title matches come first. For englishjobs the text is its snippet |
| `location` | `"Germany"` | Germany, or a city |
| `days` | `14` | 1 to 60 |
| `english_only` | `true` | drop ads written in German or requiring German (see `GERMAN_JOBS_GOOD_GERMAN`) |
| `entry_level` | `true` | drop senior, lead, management and professor titles, level II and up (such as "Engineer II"), internships, student and thesis posts, and ads asking 3 or more years |
| `limit` | `25` | 1 to 50 |
| `new_only` | `false` | only jobs that no earlier search returned |
| `sources` | all | any of `boards`, `arbeitnow`, `englishjobs` |
| `sort` | `title` | `title`: title matches first, then newest. `newest`. `fit`: best score first (needs a profile) |

Each job carries its id, title, company, location, posting date and where the date came from, source, URL, ad
language, `german_required` with the matched phrase, years asked, seniority, any work-permit phrase and `salary`
(pay in euros, quoted from the ad text; monthly and hourly pay end in "per month" or "per hour", and most ads
state none). Unknown
values are `null` or `"unknown"`, and such jobs are kept. englishjobs lists one ad once for every town nearby, so
copies with the same title, company and date become one job, and `also_in` names the other towns. Its links are about
2,000 characters each, so a search leaves `url` empty for these jobs and `get_job` gives the link.

`new` is `false` for a job that an earlier search already returned. The history is a file of hashed job keys in the
cache folder (`~/.cache/germany-jobs-mcp/seen.json`), kept for 90 days. Delete it to start over. `new_only` looks
past jobs already seen (up to 1,000 matches), and counts the ones it hid under `seen`.

The response also lists the number of ads read, how many each filter dropped, the cache age, and `failures`.
**A failure does not mean there are no jobs.**

## Good German (optional)

Set `GERMAN_JOBS_GOOD_GERMAN=1` and `english_only` also keeps ads that ask for good German and no more, such as
"good German skills" or "gute Deutschkenntnisse". Ads asking for very good, fluent, native or a certified level
(B1 to C2) stay hidden. Such an ad loses no fit points for German, but it is always listed after the other jobs,
whatever the sort.

## Fit score (optional, experimental)

**Do not rely on the order yet.** On 2026-12-08 the author marked 50 English ads from company boards and Arbeitnow as
apply, maybe or no, without seeing the score. The ads were drawn at random from those with a wanted role in the title,
leaving out titles above entry level. Of the 10 best-scored ads the author would apply to 7. Across all 50 it was 34,
so 10 ads picked at random would give about the same. Apply and no ads had the same average score, 41. This is one
person's answers on the rules score without the embedding, at commit `02e86d7` (`scripts/evaluate.py --fit`).

Set `GERMAN_JOBS_PROFILE` to a TOML file and every job gets a `fit` score out of 100:

```toml
skills = ["Python", "Docker", "CI/CD", "C++"]
german = "A2"            # A1 to C2
years = 1                # years of experience
roles = ["test", "developer"]   # words you want in a title
avoid = ["SAP"]
```

The score is 60 points times the share of the ad's skills that you have, plus 25 for a role in the title. It loses
40 if the ad requires German and yours is below B2, 20 if it asks for more than your years plus one, 20 for a
senior title and 30 for a word in `avoid`. `matched`, `missing` and `penalties` show why. Only skills in
[skills.toml](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/src/germany_jobs_mcp/skills.toml) are
counted, and englishjobs ads are scored on their snippet.

Installing `germany-jobs-mcp[semantic]` and setting `GERMAN_JOBS_SEMANTIC=1` adds a text embedding that runs on
your machine (the model is downloaded once). The score is then 70% rules and 30% embedding.

## Your own companies (optional)

Ask for `find_company` with a career page address or a name, and add the result. Or write the list yourself, in
`~/.config/germany-jobs-mcp/companies.toml` or in the file named by `GERMAN_JOBS_COMPANIES`:

```toml
# only = true   # search just these, not the built-in list

[[company]]
name = "Example GmbH"
ats = "personio"   # greenhouse, ashby, lever, recruitee or personio
slug = "example"   # the company's part of its job board address
# host = "com"     # personio on .com, or "eu" for lever in the EU
```

Only these five job board systems can be named, so the file cannot send requests to other sites. If the file
cannot be read, `failures` says so and the built-in list is searched.

## Tracker (optional)

Set `GERMAN_JOBS_TRACKER_DB` to a SQLite file with a table
`jobs(id, company, role, job_url, applied_date, status)`.

- The file is opened read-only and no other column is selected.
- `search_jobs` marks jobs you already applied to, matched by URL, or by company and a similar title. It never drops them.
- `check_applied` also lists applications under a name that starts the same, such as "Acme Mobility" when you ask for
  "Acme". These go in `same_company` and never count as applied.
- The server sends the database nowhere, but your MCP client passes tool results to its model.

For Claude Code, add `-e GERMAN_JOBS_TRACKER_DB=/path/to/jobs.db` before the `--` in the `claude mcp add` command.

## Federal Employment Agency

This package does not search the Bundesagentur für Arbeit: its terms of use appear not to allow it. If you decide to
use it anyway, a separate community server, [jobsuche-mcp-server](https://lib.rs/crates/jobsuche-mcp-server), can run
next to this one. It is not part of this project and I have not reviewed it.

## Limits

- **The first search is slow.** With an empty cache the company boards took 45 s on 2026-12-08 (3.7 s once cached),
  and some clients may time out. Boards not read within 50 s are listed in `failures`.
  Results are cached (company boards for 6 hours, the others for 1 hour), so searching again is much faster.
  The server also reads outdated company boards when it starts; `GERMAN_JOBS_WARMUP=0` turns this off.
- **Arbeitnow may cover less than `days`.** Reading stops after 20 pages, which on 2026-11-29 reached back about
  7 days. `failures` says when this happens.
- **englishjobs shows only snippets.** `german_required` and `years_asked` stay `null` unless the snippet shows
  them. It needs a query or a city. `get_job` finds the full ad only when the company's own board is on one of
  the five systems; in a test of 20 Berlin engineering ads that was 1.
- **Company boards cover only the [listed companies](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/src/germany_jobs_mcp/companies.toml).** For employers that do
  not use Personio, a job in a small town with no country name can be missed.
- **Elsewhere the location filter drops only places it knows are abroad**, so an unlisted foreign town can pass.
- **The German detector makes mistakes** (see the scores below). Read the ad before relying on the flag.
- Ad text is written by third parties. The tools tell the model to treat it as data, not instructions, which lowers
  the risk of prompt injection but does not remove it.

## How good is the German detector?

Two samples have been scored. The newer one, [below](#second-sample-2026-12-08), came out lower.

### First sample (2026-11-30)

Measured on 80 ads that played no part in tuning, first scored on 2026-11-30 with the detector at commit `c6fd068`.
Later changes before release (a guard against hostile text, and two wording patterns found on live ads outside the
tuning set) gave the same flag on all 120 sampled ads. The 80 ads were scored again at commit `7c2cec6`, with the same
counts. The scores cover the ad text only, not the rule that reads the job title.

| | Ad requires German | Ad does not |
|---|---|---|
| **Flagged** | 33 | 0 |
| **Not flagged** | 3 | 36 |

| Measure | Result | 95% interval |
|---|---|---|
| Precision: flagged ads that really require German | 1.00 (33 of 33) | 0.90 to 1.00 |
| Recall: requiring ads that were flagged | 0.92 (33 of 36) | 0.78 to 0.97 |

A further 8 ads were labelled "unclear" and are left out of both measures.

**Method:** 120 ads were drawn at random with a fixed seed from the company boards and Arbeitnow (80 written in
English, 40 in German, at most 3 per company), and split into 40 for tuning and 80 unseen before labelling. They were
labelled by hand under a [written rule](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/docs/labelling_rule.md) without seeing the detector's answer.

### Second sample (2026-12-08)

95 new ads, none from the first sample and none used for tuning, scored once at commit `02e86d7`.

| Ads | Precision | 95% interval | Recall | 95% interval |
|---|---|---|---|---|
| All that could be judged | 0.93 (25 of 27) | 0.77 to 0.98 | 0.81 (25 of 31) | 0.64 to 0.91 |
| Company boards | 0.92 (12 of 13) | 0.67 to 0.99 | 1.00 (12 of 12) | 0.76 to 1.00 |
| Arbeitnow | 0.93 (13 of 14) | 0.69 to 0.99 | 0.68 (13 of 19) | 0.46 to 0.85 |

So on Arbeitnow, about one ad in three that requires German was not flagged.

25 ads were labelled "unclear" and are left out. 22 of them are englishjobs snippets, which is every snippet in the
sample, because the text is cut off. Do not read a missing flag on a snippet as "no German needed". 3 englishjobs ads
were found in full on the company's board; none required German and none was flagged.

**Limits of both samples**
- The sample is small, so read the intervals (Wilson), not only the point values.
- One person labelled, so the labels have not been cross-checked.
- The mix of English and German ads was fixed in advance, so it need not match what a search returns.
- The scores do not apply to englishjobs snippets.
- One detector fix made before sampling was prompted by live Arbeitnow ads, some of which may be in the sample.
- One tuning label was corrected after the detector's disagreement pointed to a slip. No unseen label was changed.
- The ad texts are not published, so others cannot rerun the same sample.

## Sources and their terms

Checked on 2026-12-08. This is not legal advice. Check the terms yourself before you rely on a source, in particular
for anything commercial.

| Source | What is used | Notes |
|---|---|---|
| [Arbeitnow](https://www.arbeitnow.com) | free job board API | Asks for a link back, which every result gives. Its [terms](https://www.arbeitnow.com/terms) limit site materials to personal, non-commercial use, and it asks commercial users to arrange a fee. |
| [englishjobs.de](https://englishjobs.de) | markdown view described in its `llms.txt` | Result links are paths its `robots.txt` blocks. They are given to you to open and are never fetched. Its [terms](https://englishjobs.de/terms) say nothing about automated access. |
| Greenhouse, Ashby, Lever, Recruitee | public job posting endpoints of each company | Their full legal terms were not reviewed. Lever's [API notes](https://github.com/lever/postings-api) say published jobs may be scraped by third parties. Ashby documents its endpoint for the employer's own careers page. |
| Personio | public XML feed that an employer switches on | Documented for the employer's own website; third-party use is not explicitly granted. |

The server sends an identifying User-Agent, pauses between requests to one host, caches results, and refuses any host
that is not listed. It never logs in, applies or sends messages. It writes its cache and search history, and your
company list when you call `find_company` with `add`. The optional semantic extra downloads its model once.

## Development

See [CONTRIBUTING.md](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/CONTRIBUTING.md) and the [design notes](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/docs/design.md).

## Credits

- Job listings from [Arbeitnow](https://www.arbeitnow.com), [englishjobs.de](https://englishjobs.de) and the
  employers' own career boards.
- The German-requirement detector started from [jobpilot-ai](https://github.com/Hithesh18/jobpilot-ai) (MIT); see
  [NOTICE](https://github.com/sananakther6642/germany-jobs-mcp/blob/main/NOTICE).

MIT license.
