import argparse
import sys

from germany_jobs_mcp import __version__
from germany_jobs_mcp.servers import build

_OLD = ("all", "arbeitnow", "boards", "englishjobs", "tracker")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="germany-jobs-mcp", description="Run the job-search MCP server on stdio.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("old_source", nargs="?", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.old_source == "all":  # what most 0.x settings say, and it means the same as nothing
        print("germany-jobs-mcp: 'all' is no longer needed; remove it from your settings.", file=sys.stderr)
    elif args.old_source in _OLD:
        parser.error(
            f"'{args.old_source}' was removed in 1.0. Start 'germany-jobs-mcp' with no argument; "
            "to search one source, pass sources to search_jobs."
        )
    elif args.old_source is not None:
        parser.error(f"unrecognised argument: {args.old_source}")
    build().run("stdio")


if __name__ == "__main__":
    main()
