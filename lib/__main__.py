import sys

if sys.version_info < (3, 9):
    sys.exit("groundwork: needs Python 3.9 or newer")

from groundwork.cli import main  # noqa: E402

sys.exit(main())
