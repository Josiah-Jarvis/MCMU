"""Main helper script (python3 -m mcmu)"""

from .shared import CLI


def main() -> int:
    """The main function

    Raises:
        SystemExit: To exit

    Returns:
        The exit code
    """
    try:
        if __name__ == "__main__":
            return CLI().cli_easter_egg()  # Run CLI with easter eggs
        return CLI().cli()  # Run CLI
    except (KeyError, UserWarning) as e:
        print(e)
        raise SystemExit(1) from e


if __name__ == "__main__":
    raise SystemExit(main())
