# Changelog

## 2.1.0 (2027-01-02)

- Teamtailor career sites can be searched, and `find_company` recognises them.
- 6 more company boards, 233 in all.

## 2.0.0 (2027-01-02)

- Breaking: removed the fit score, `sort="fit"` and the `semantic` extra. In the author's test of 50 ads the score ranked no
  better than picking at random. With a profile, each job now has `skills.matched` and `skills.missing`; other profile
  settings are ignored.
- More German requirements are found, such as "near-native German" and "Fluency in German & English" under a line that
  ends in "a plus". The second evaluation sample has been used for this, so its scores no longer count as unseen.
- Arbeitnow descriptions with encoded HTML tags are cleaned before they are read.
- Personio boards are read four at a time, and requests to Ashby and Greenhouse are half a second apart.
- 68 more company boards, 227 in all.
- Places such as "Manila", "US" and "CH-Zug" are no longer kept as German for Personio companies.

## 1.0.2 (2026-12-31)

- `search_jobs` leaves out the url of englishjobs results, which is about 2,000 characters long. `get_job` gives it.
- No job is dropped from a search for having a long link.
- Requires anyio 4.14.2 or later and mcp 2.2 or later, which fix published security advisories.
- ResearchGate is no longer searched: its job board returns "not found".
- The registry entry states the default and the allowed values of the on/off settings, and an example path for the files.
  The README says that every setting is optional.
- A search for "Berlin, Germany" finds ads that only say "Berlin".
- englishjobs finds a city by its German name too, such as "München".
- An englishjobs ad dated a day ahead of your clock is no longer read as a year old and dropped.
- "1.5 years", "in the next 5 years" and "limited for 3 years" are no longer read as years of experience asked.
  "mindestens 5 Jahren" now is.
- "Halbleiter" (semiconductor) in a title is no longer read as a leading role.
- `entry_level` also drops titles such as "Werkstudentin", "Bachelorarbeit", "Masterthesis" and "Pflichtpraktikum".
- "German is not mandatory", "not essential" and "not a must" are no longer flagged as requiring German.
- `find_company` tells apart boards with the same name on two hosts (Personio .de and .com, Lever and Lever EU), adds
  the company under the name you give, and accepts an address with capitals in the host.
- `get_job` no longer guesses job board addresses for an englishjobs ad that names a job category instead of a company.
- Searches running at the same time no longer lose each other's history of seen jobs.

## 1.0.1 (2026-12-11)

Bug fixes: fewer jobs are dropped or flagged by mistake.

- `find_company` reads the company from an embedded Greenhouse board address instead of answering "embed".
- "Member of Technical Staff" is no longer treated as a senior title.
- A job open in Germany or abroad, such as "Munich or London", is kept in a Germany search.
- A search for a city now finds ads that spell it the other way, such as "München" for "Munich".
- A company's age, an applicant's age and a contract length are no longer read as years of experience.
- Ads that ask for "C1-level German" or "B2 level German" are now flagged as requiring German.
- "No German required" and "you don't need to speak German" are no longer flagged as requiring German.
- More ways of asking for German are flagged, such as "Business-level German", "C1 in German" and "very good command of the German language".

## 1.0.0 (2026-12-09)

The first stable release. It holds everything in the three betas below and the changes listed here.

### Coming from 0.3.0
- One server replaces the five. Remove the argument after `germany-jobs-mcp` in your MCP client settings. `all` still
  starts, with a warning. `boards`, `arbeitnow`, `englishjobs` and `tracker` stop with an explanation.
- If you ran the tracker as its own server, delete that entry and set `GERMAN_JOBS_TRACKER_DB` on the main one.
- New: 94 more company boards (160 in all), `find_company`, an optional and experimental fit score, and full ad text
  for englishjobs ads that are on a company's board. The 1.0.0b1 notes list the rest.

### Changed
- `germany-jobs-mcp all`, the usual 0.x setting, starts the server again and prints a warning to remove `all`.

### Fixed
- Long englishjobs links no longer come back as second links in `also_on`, where they made large answers too big
  to show again. The entry now names the source only.
- `new_only` showed an englishjobs ad again when another of its towns came first. Every town is now remembered.
- A query with several roles could send 50 requests to englishjobs. It now sends at most 10 for a role and 25 in
  all, and `failures` says whether the page limit or the 100 ads stopped it.

## 1.0.0b3 (2026-12-09)

A beta of 1.0.0, published to TestPyPI only.

### Fixed
- `check_applied` found nothing for "Acme" when the tracker said "Acme Software GmbH". Names that start the same
  are now listed in `same_company`.
- The copies englishjobs lists for nearby towns no longer use up the search. It now looks at up to 100 different
  ads in at most 10 requests, jumps over long runs of copies, and says so in `failures`.
- A large answer was too big for Claude Code to show, because each englishjobs link is about 2,000 characters.
  One answer now holds about ten englishjobs jobs and says how many it left out.

## 1.0.0b2 (2026-12-09)

A beta of 1.0.0, published to TestPyPI only.

### Changed
- A query of several words, such as `test engineer`, needs all of them in the title or the whole phrase in the
  text. Before, they could be anywhere, so unrelated ads matched.

### Fixed
- A failing `get_job`, `find_company` or tracker tool now says what is wrong, such as "unknown job id".
- `entry_level` now drops professor titles and level II and up, such as "Engineer II".
- An englishjobs ad listed for many towns is now one job, with the other towns in `also_in`. One ad filled the
  results 61 times before.

## 1.0.0b1 (2026-12-09)

A beta of 1.0.0, published to TestPyPI only.

### Added
- `GERMAN_JOBS_GOOD_GERMAN=1` keeps ads that ask for good German and no more, which `english_only` would drop. They are listed after the other jobs.
- 94 more company boards, 160 in all.
- Fit scoring: with a profile named by `GERMAN_JOBS_PROFILE`, each job gets `fit` with a score out of 100, the
  skills matched and missing, and the penalties. `search_jobs` takes `sort` (`title`, `newest` or `fit`). The score is experimental: on 50 hand-marked ads its top
  10 did no better than a random pick (see the README).
- Optional extra `germany-jobs-mcp[semantic]` mixes a local text embedding into the score
  (`GERMAN_JOBS_SEMANTIC=1`).
- `get_job` shows the full text of an englishjobs ad when the company's own board has it, in `full_text_from`.
  englishjobs ids now keep working for 14 days, also after a restart.
- `find_company` finds a company's job board from a career page address or a name. With `add=true` it appends the
  company to your list, which is now also read from `~/.config/germany-jobs-mcp/companies.toml`.
- `search_jobs` reports progress for each company board it reads.
- The server reads outdated company boards in the background when it starts. Set `GERMAN_JOBS_WARMUP=0` to turn
  this off.
- Resources `germany-jobs://companies` and `germany-jobs://profile`, and the prompt `daily_search(roles, city)`.

### Fixed
- Requests that run side by side keep the one second gap per host, and two of them never download one page twice.

### Changed (breaking)
- One server replaces the five. Start `germany-jobs-mcp` with no argument.
- `search_jobs` takes `sources` to limit the search, and the response lists `sources_checked`.
- The tracker tools appear in the same server when `GERMAN_JOBS_TRACKER_DB` is set.
- The default `limit` is 25 for every source.

### Moving from 0.x
Remove the old argument (`all`, `boards`, `arbeitnow`, `englishjobs` or `tracker`) from your MCP client settings.
If you ran the tracker as its own server, delete that entry and set `GERMAN_JOBS_TRACKER_DB` on the main one.

## 0.3.0 (2026-12-08)

### Added
- `new` on every job, and `new_only` to see only jobs not returned before.
- `salary`: pay in euros (yearly, monthly or hourly) when the ad text states it.
- Your own company list, through `GERMAN_JOBS_COMPANIES` (#10).

### Changed
- englishjobs: results without all query words in the title, or the phrase in the snippet, are dropped and counted under `query`.

## 0.2.0 (2026-12-06)

### Added
- Several roles in one search: `QA OR test automation`.
- Title matches are listed first.

### Changed
- `query` matches whole words, so `test` no longer matches "latest".

### Fixed
- englishjobs: a job category listed as the company ("... Karriere") is now reported as an unknown employer.

## 0.1.2 (2026-11-30)

First release on PyPI.

### Fixed
- Ads saying that calls, conversations or outreach are in German are flagged as requiring German.
- Titles naming a German speaker, such as "German-speaking", are flagged as requiring German.
- "Chief ... Officer" titles count as senior, so the entry-level filter drops them.

## 0.1.1 (2026-11-30)

Published to TestPyPI only.

### Fixed
- Certificates are checked against the operating system's trust store. Under some Python builds, company boards on
  Recruitee failed with a certificate error.

## 0.1.0 (2026-11-30)

Published to TestPyPI only.

### Added
- `all`, `boards`, `arbeitnow`, `englishjobs` and `tracker` MCP servers
- Filters for German requirement, ad language, years of experience, seniority, location and work-permit phrases
- Duplicate removal across sources and marking of jobs already applied to
- Scripts to sample, label and score ads for the German-requirement detector
- Measured detector scores on 80 unseen ads: precision 33 of 33, recall 33 of 36
