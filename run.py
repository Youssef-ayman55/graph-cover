"""Option 5: tree-covering technology mapper.

    python3 run.py map FILE            minimum-area cover
    python3 run.py delay FILE          minimum delay, then area recovery
    python3 run.py draw FILE MAPPING   SVG picture of a cover (MAPPING: output of map or delay)

The result goes to standard output.  A bad input file or a missing command prints a
message on standard error and exits non-zero.

This file only handles the commands and the output.  The cover itself is computed in
dp_cover.py, the input file is read by subject.py and the picture is drawn by draw.py.
"""

import argparse
import sys

import dp_cover
import draw
import output
import subject


def cmd_map(args):
    tree = subject.parse_file(args.file)
    area, cover, _signature = dp_cover.area_cover(tree)
    sys.stdout.write(output.format_cover(area, cover))
    return 0


def cmd_delay(args):
    tree = subject.parse_file(args.file)
    delay, area, cover, _signature = dp_cover.delay_cover(tree)
    sys.stdout.write(output.format_cover(area, cover, delay=delay))
    return 0


def cmd_draw(args):
    svg = draw.draw_files(args.file, args.mapping,
                          lambda m: print(f"run.py: warning: {m}", file=sys.stderr))
    sys.stdout.write(svg)
    return 0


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
    except draw.MappingError as e:
        print(f"run.py: {args.mapping}: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
