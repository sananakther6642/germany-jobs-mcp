import argparse

from germany_jobs_mcp import __version__
from germany_jobs_mcp.servers import SERVERS


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="germany-jobs-mcp", description="Run one job-search MCP server on stdio.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("source", nargs="?", choices=sorted(SERVERS))
    args = parser.parse_args(argv)
    if args.source is None:
        parser.print_help()
        return
    SERVERS[args.source]().run("stdio")


if __name__ == "__main__":
    main()
