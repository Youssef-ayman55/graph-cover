"""Option 5: tree-covering technology mapper.

    python3 run.py map FILE            minimum-area cover
    python3 run.py delay FILE          minimum delay, then area recovery   (not written yet)
    python3 run.py draw FILE MAPPING   SVG picture of a cover              (not written yet)

The result goes to standard output.  A bad input file or a missing command prints a
message on standard error and exits non-zero.

This file only handles the commands and the output.  The cover itself is computed in
dp_cover.py and the input file is read by subject.py.
"""

import argparse
import sys

import dp_cover
import output
import subject


def cmd_map(args):
    tree = subject.parse_file(args.file)
    area, cover, _signature = dp_cover.area_cover(tree)
    sys.stdout.write(output.format_cover(area, cover))
    return 0


def cmd_delay(args):
    print("run.py: 'delay' is not implemented yet", file=sys.stderr)
    return 2


def cmd_draw(args):
    print("run.py: 'draw' is not implemented yet", file=sys.stderr)
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run.py", description="Tree-covering technology mapper.")
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser("map", help="minimum-area cover")
    p.add_argument("file", metavar="FILE")
    p.set_defaults(func=cmd_map)

    p = sub.add_parser("delay", help="minimum delay, then minimum area")
    p.add_argument("file", metavar="FILE")
    p.set_defaults(func=cmd_delay)

    p = sub.add_parser("draw", help="SVG picture of a cover")
    p.add_argument("file", metavar="FILE")
    p.add_argument("mapping", metavar="MAPPING", help="output of map or delay")
    p.set_defaults(func=cmd_draw)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except OSError as e:
        print(f"run.py: cannot read {e.filename}: {e.strerror}", file=sys.stderr)
    except subject.ParseError as e:
        print(f"run.py: {args.file}: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
