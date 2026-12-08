# Design notes

## Goal

Let an assistant find recent jobs in Germany that an English-speaking, entry-level applicant can consider, with
results that are consistent between sources and honest about what was not checked.

## Shape

One Python package and one stdio server. `search_jobs` takes `sources` to narrow it. Removing duplicates is code
that can be tested; leaving it to the model is not. `build(extra_sources=...)` lets other code add a source with
its own `search()` and `get_job()`.

```
src/germany_jobs_mcp/
  __main__.py      start the server
  servers.py       the tools, resources and prompt
  http.py          the only way out to the network
  models.py        Job, SearchResult
  dedupe.py        same company, role and city
  seen.py          which jobs were already returned
  filters/         German requirement, language, years, seniority, permit, location, fit
  sources/         boards, arbeitnow, englishjobs, tracker, discover, combined
  companies.toml   company to job board mapping
  skills.toml      skills the fit score looks for
```

Sources fetch and parse. `sources/common.py` turns a raw ad into a `Job` and applies the text filters, so every
source behaves the same.

## Decisions

- **Rules, not a model, for the German requirement.** They are inspectable, run locally and can be measured.
- **Unknown stays visible.** A value that cannot be determined is `null` or `"unknown"` and the job is kept.
- **Failures are data.** A source or company that cannot be read is listed in the response, so that it never looks
  like "no jobs".
- **A reviewed company list.** Guessing board names at search time would mean hundreds of requests per search.
  Guessing happens only on request, in `find_company` and `get_job`, at most once per system, and is cached.
- **Warm the cache early.** The server reads outdated boards when it starts, in daemon threads so that closing it
  never waits. A lock per page keeps a search from downloading the same page again.
- **Rules first for the fit score.** They say which skills matched and what cost points. The optional embedding is
  a smaller share and runs on the user's machine.
- **Duplicates only across sources.** Two ads on one source are treated as two openings. Among copies the company's
  own board wins, then Arbeitnow, then englishjobs. If a full-text source rejects an ad for German, its snippet-only
  copy is removed too.

## Network safety

- HTTPS only, to a fixed list of hosts; redirects must stay on the same host.
- Paths blocked by englishjobs' `robots.txt` are refused in code and tested.
- Timeouts, a response size cap, a pause between requests to a host, one retry on 429 and server errors, and a disk
  cache.
- `get_job` takes an id and never fetches a URL supplied by the caller. `find_company` reads only a board name from
  an address.
- XML with a document type definition is rejected.
- Nothing but MCP messages goes to standard output.

## Privacy

The tracker is local and read-only, and selects a fixed set of columns. The search history holds hashed job keys
and dates. englishjobs results are kept for 14 days and board lookups for 30, all in the cache folder. The profile
is read from the file the user names and is not sent anywhere. Tests use invented ads and companies. Real ad text
collected for the evaluation stays outside version control.

## Evaluation

`scripts/collect_eval_ads.py` draws a seeded sample by source and ad language, at most 3 ads per company, without
using the detector. `scripts/label.py` shows one ad at a time and no detector output. `scripts/evaluate.py` scores
the 40 tuning ads with their disagreements; `--test` scores the other 80 with counts only and records each run.
`--round2` draws and scores 100 further ads with englishjobs included, and `--fit` measures the fit score as
precision at 10 against apply, maybe and no labels.

The results and their limits are in the [README](../README.md#how-good-is-the-german-detector). They describe the
detector at commit `c6fd068`. If the detector changes, the unseen ads are no longer unseen for the new version, and
any new score must say so. They were scored a second time at `7c2cec6`, after two patterns were added for wording seen
on live ads; the counts did not change.
