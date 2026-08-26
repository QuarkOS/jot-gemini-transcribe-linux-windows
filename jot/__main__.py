"""Entry point for `python -m jot` and `jot` CLI."""

from jot.app import run_app


def main() -> None:
    raise SystemExit(run_app())


if __name__ == "__main__":
    main()
