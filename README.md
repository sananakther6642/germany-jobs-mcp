# germany-jobs-mcp

An MCP server for finding recent jobs in Germany.

Status: in development.

```
germany-jobs-mcp arbeitnow   # stdio MCP server: search_jobs, get_job
germany-jobs-mcp all         # all three search sources together, duplicates removed
germany-jobs-mcp boards      # the same tools over company career boards
germany-jobs-mcp englishjobs # search_jobs over englishjobs.de (snippets only)
germany-jobs-mcp tracker     # check_applied and list_applications over your own database
```

## Tracker

Set `GERMAN_JOBS_TRACKER_DB` to a SQLite file with a table `jobs(id, company, role, job_url, applied_date, status)`.
`all` also uses it to mark jobs you applied to. It is opened read-only, other columns are never selected, and nothing is sent anywhere by the server.
Your MCP client does pass tool results to its model.

## Sources

- Job listings from [Arbeitnow](https://www.arbeitnow.com), through its free job board API. Every result links back to the Arbeitnow page.
- Company career boards on Greenhouse, Ashby, Lever, Recruitee and Personio, for the companies in [companies.toml](src/germany_jobs_mcp/companies.toml).
- [englishjobs.de](https://englishjobs.de), through the markdown view its `llms.txt` documents. Result links are returned for you to open and are never fetched.
