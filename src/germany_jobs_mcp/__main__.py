import argparse

from germany_jobs_mcp import __version__


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="germany-jobs-mcp")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.parse_args(argv)


if __name__ == "__main__":
    main()
