"""Turn the draw SVGs into PDFs for the slides (support script).

Uses rsvg-convert (librsvg; set RSVG to its path if it is not on PATH).  The results go
to slides/figures/, one PDF per SVG with the same name.

    python slides/make_figures.py experiments/results/report/late_map.svg ...
"""

import os
import shutil
import subprocess
import sys

RSVG = os.environ.get("RSVG") or shutil.which("rsvg-convert") or "rsvg-convert"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")


def svg_to_pdf(svg_path):
    name = os.path.splitext(os.path.basename(svg_path))[0]
    dst = os.path.join(OUT, name + ".pdf")
    subprocess.run([RSVG, "-f", "pdf", "-o", dst, svg_path], check=True, timeout=120)
    return dst


def main(argv=None):
    os.makedirs(OUT, exist_ok=True)
    for p in (argv or sys.argv[1:]):
        print(svg_to_pdf(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
