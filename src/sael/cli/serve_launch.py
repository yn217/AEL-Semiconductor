"""Direct `serve` launcher: forwards the shared CLI options to `sael serve` without opening a browser."""
import argparse
import sys

from sael.cli import main as sael
from sael.server import app


def main(argv=None):
    """Use the shared CLI options while keeping direct launch browser-free."""
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument('--project')
    common.add_argument('--profile')
    args, remaining = common.parse_known_args(argv)
    if any(arg in ('-h', '--help') for arg in remaining):
        common.print_help()
        sael.parse(['serve', '--help'])
    prefix = ['--project', args.project or str(app.PROJECT)]
    if args.profile:
        prefix += ['--profile', args.profile]
    return sael.main([*prefix, 'serve', '--no-open', *remaining])


if __name__ == "__main__":
    sys.exit(main())
