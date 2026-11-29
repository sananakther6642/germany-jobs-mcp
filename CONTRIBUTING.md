# Contributing

Bug reports and small, focused pull requests are welcome. Open an issue before starting larger work.

## Set up

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and [gitleaks](https://github.com/gitleaks/gitleaks).

```
uv sync
uv run pre-commit install
```

## Check your change

```
uv run pytest
uv run ruff check
uv run ruff format --check
```

CI runs the tests and lint on Python 3.11 to 3.14.

## Rules

- Write the test first. Tests use made-up ads and companies, and never call a real service. Mark tests that do with `@pytest.mark.live`.
- Never commit real job ad text, names or contact details.
- A new source needs a public, documented endpoint. In the pull request, link its terms and `robots.txt` and give the date you checked them.
- Requests go through `germany_jobs_mcp.http.fetch`, which limits the hosts and the request rate.
- No logins, cookies, CAPTCHA bypassing, automated applications or messages.
- Add no runtime dependency without discussing it in an issue.

By contributing you agree that your work is released under the [MIT license](LICENSE).

Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).
