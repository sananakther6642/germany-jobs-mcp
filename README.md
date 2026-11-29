# germany-jobs-mcp

An MCP server for finding recent jobs in Germany.

Status: in development.

```
germany-jobs-mcp arbeitnow   # stdio MCP server: search_jobs, get_job
germany-jobs-mcp boards      # the same tools over company career boards
```

## Sources

- Job listings from [Arbeitnow](https://www.arbeitnow.com), through its free job board API. Every result links back to the Arbeitnow page.
- Company career boards on Greenhouse, Ashby, Lever, Recruitee and Personio, for the companies in [companies.toml](src/germany_jobs_mcp/companies.toml).
