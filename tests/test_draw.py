"""Tests for draw.py and `run.py draw`.

The SVG checks follow what the handout asks of the picture: well-formed SVG with a size,
at least one shape per node, every node name in a <text>, the pattern name at each gate's
root and the total area in the title.

Run from the repository root:
    python3 -m unittest discover -s tests -v
"""

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import draw      # noqa: E402
import subject   # noqa: E402

SHAPES = ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text")

XOR = (".inputs a b\n.node i1 INV b\n.node n1 AND2 a i1\n.node i2 INV n1\n.node i3 INV a\n"
       ".node n2 AND2 i3 b\n.node i4 INV n2\n.node n3 AND2 i2 i4\n.node r INV n3\n.root r\n")
NOTXOR = XOR.replace(".inputs a b", ".inputs a b c d").replace(
    ".node i3 INV a", ".node i3 INV c").replace(".node n2 AND2 i3 b", ".node n2 AND2 i3 d")
NOTXOR_MAP = "AREA 13\nINV i1\nINV i3\nNAND2 i2\nNAND2 i4\nNAND2 r\n"


def texts(svg):
    """Every word shown in a <text> or <title>, split as a grader would split labels."""
    root = ET.fromstring(svg)
    words = set()
    for e in root.iter():
        if e.tag.split("}")[-1] in ("text", "tspan", "title"):
            words.update(re.split(r"[\s(),:;=]+", "".join(e.itertext())))
    return root, words


class Picture(unittest.TestCase):

    def check(self, tree_text, mapping, patterns):
        tree = subject.parse_text(tree_text)
        warnings = []
        svg = draw.draw_svg(tree, mapping, "t.txt", warnings.append)
        root, words = texts(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("viewBox", root.attrib)
        shapes = sum(1 for e in root.iter() if e.tag.split("}")[-1] in SHAPES)
        self.assertGreaterEqual(shapes, len(tree.nodes))
        self.assertLessEqual(set(tree.nodes) | set(tree.inputs), words)    # every name shown
        self.assertLessEqual(set(patterns), words)                         # every pattern shown
        return svg, root, warnings

    def test_notxor(self):
        svg, root, warnings = self.check(NOTXOR, NOTXOR_MAP, ["INV", "NAND2"])
        self.assertEqual(warnings, [])
        title = root.find("{http://www.w3.org/2000/svg}title").text
        self.assertIn("Total area 13", title)
        self.assertIn("area mode", title)

    def test_xor2_covers_everything(self):
        svg, _, warnings = self.check(XOR, "AREA 8\nXOR2 r\n", ["XOR2"])
        self.assertEqual(warnings, [])
        self.assertEqual(svg.count("XOR2 t=3"), 1)    # one header, at the root, arrival 3

    def test_timing_mode_and_input_times(self):
        text = ".inputs a b\n.arrival a 5\n.node n1 AND2 a b\n.node n2 INV n1\n.root n2\n"
        svg, root, warnings = self.check(text, "DELAY 6\nAREA 3\nNAND2 n2\n", ["NAND2"])
        self.assertEqual(warnings, [])
        title = root.find("{http://www.w3.org/2000/svg}title").text
        self.assertIn("Total area 3, root arrival 6 (timing mode)", title)
        self.assertIn(">t=5<", svg)                    # input a's arrival shown

    def test_names_are_escaped(self):
        text = ".inputs a&b c\n.node x<1 AND2 a&b c\n.node y INV x<1\n.root y\n"
        svg, _, _ = self.check(text, "AREA 3\nNAND2 y\n", ["NAND2"])
        self.assertIn("x&lt;1", svg)

    def test_deep_chain_is_fast(self):
        n = 2000
        text = ".inputs a\n" + "".join(
            f".node n{i} INV {'a' if i == 0 else f'n{i - 1}'}\n" for i in range(n)) + f".root n{n - 1}\n"
        mapping = f"AREA {2 * n}\n" + "".join(f"INV n{i}\n" for i in range(n))
        t0 = time.time()
        self.check(text, mapping, ["INV"])
        self.assertLess(time.time() - t0, 10)


class Warnings(unittest.TestCase):

    def warnings(self, tree_text, mapping):
        out = []
        draw.draw_svg(subject.parse_text(tree_text), mapping, "", out.append)
        return out

    def test_wrong_area(self):
        self.assertTrue(any("differs" in w for w in self.warnings(XOR, "AREA 9\nXOR2 r\n")))

    def test_wrong_delay(self):
        self.assertTrue(any("DELAY" in w for w in self.warnings(XOR, "DELAY 2\nAREA 8\nXOR2 r\n")))

    def test_pattern_does_not_fit(self):
        # XOR2 cannot cover the notxor tree: its repeated inputs are different signals.
        w = self.warnings(NOTXOR, "AREA 8\nXOR2 r\n")
        self.assertTrue(any("does not match" in m for m in w), w)


class BadMappings(unittest.TestCase):

    CASES = {
        "root not a gate":  ("AREA 3\nNAND2 i2\n", "root 'r' is not a gate"),
        "unknown node":     ("AREA 8\nXOR2 zz\n", "not a node"),
        "unknown pattern":  ("AREA 8\nXOR3 r\n", "unknown pattern"),
        "listed twice":     ("AREA 8\nXOR2 r\nINV r\n", "listed twice"),
        "no area":          ("XOR2 r\n", "no AREA"),
        "area not number":  ("AREA x\nXOR2 r\n", "not an integer"),
        "extra field":      ("AREA 8\nXOR2 r r\n", "two fields"),
        "no gates":         ("AREA 8\n", "no gates"),
    }

    def test_rejected(self):
        tree = subject.parse_text(XOR)
        for name, (mapping, fragment) in self.CASES.items():
            with self.subTest(name):
                with self.assertRaises(draw.MappingError) as cm:
                    draw.draw_svg(tree, mapping)
                self.assertIn(fragment, str(cm.exception))


def run(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "run.py")] + list(args),
                          capture_output=True, text=True, cwd=ROOT, timeout=60)


class Command(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_map_then_draw(self):
        tree = self.write("t.txt", NOTXOR)
        p = run("map", tree)
        self.assertEqual(p.returncode, 0, p.stderr)
        p = run("draw", tree, self.write("m.txt", p.stdout))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        root, words = texts(p.stdout)
        self.assertLessEqual({"i1", "i2", "i3", "i4", "n1", "n2", "n3", "r"}, words)

    def test_delay_then_draw(self):
        tree = self.write("t.txt", XOR + ".arrival a 2\n")
        p = run("delay", tree)
        self.assertEqual(p.returncode, 0, p.stderr)
        p = run("draw", tree, self.write("m.txt", p.stdout))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("timing mode", p.stdout)

    def test_bad_mapping(self):
        p = run("draw", self.write("t.txt", XOR), self.write("m.txt", "AREA 8\nXOR3 r\n"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("unknown pattern", p.stderr)

    def test_missing_mapping(self):
        p = run("draw", self.write("t.txt", XOR), os.path.join(self.tmp.name, "nope.txt"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("cannot read", p.stderr)


if __name__ == "__main__":
    unittest.main()
