"""Tests for output.py (the output format) and run.py (the commands).

Run from the repository root:
    python3 -m unittest discover -s tests -v
"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import output    # noqa: E402
import subject   # noqa: E402


def fake_cover(gates):
    """A cover with the given {gate: (pattern, inputs)}; only .nodes is used by output."""
    return subject.SubjectTree(nodes=gates)


class Format(unittest.TestCase):

    def test_area_mode(self):
        cover = fake_cover({"n2": ("NAND2", ["a", "b"])})
        self.assertEqual(output.format_cover(3, cover), "AREA 3\nNAND2 n2\n")

    def test_timing_mode(self):
        cover = fake_cover({"n2": ("NAND2", ["a", "b"])})
        self.assertEqual(output.format_cover(3, cover, delay=1), "DELAY 1\nAREA 3\nNAND2 n2\n")

    def test_delay_zero_is_printed(self):
        cover = fake_cover({"n2": ("NAND2", ["a", "b"])})
        self.assertTrue(output.format_cover(3, cover, delay=0).startswith("DELAY 0\n"))

    def test_plain_string_order(self):
        # Whole lines in plain string order: pattern name first, and 'n10' < 'n9'.
        cover = fake_cover({"n9": ("NAND2", []), "n10": ("NAND2", []),
                            "z": ("INV", []), "a": ("NOR2", []), "B": ("INV", [])})
        self.assertEqual(output.cover_lines(cover),
                         ["INV B", "INV z", "NAND2 n10", "NAND2 n9", "NOR2 a"])


def run(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "run.py")] + list(args),
                          capture_output=True, text=True, cwd=ROOT, timeout=60)


class Commands(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        path = os.path.join(self.tmp.name, "tree.txt")
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_map_nand2(self):
        p = run("map", self.write(".inputs a b\n.node n1 AND2 a b\n.node n2 INV n1\n.root n2\n"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "AREA 3\nNAND2 n2\n")

    def test_map_several_gates(self):
        # Two NAND2s into a NOR2-shaped root: INV(n1) and INV(n2) are separate INVs only
        # if nothing bigger fits; the area must equal the sum of the printed gates.
        text = (".inputs a b c d\n.node n1 AND2 a b\n.node n2 AND2 c d\n"
                ".node i1 INV n1\n.node i2 INV n2\n.node r AND2 i1 i2\n.root r\n")
        p = run("map", self.write(text))
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.splitlines()
        self.assertTrue(lines[0].startswith("AREA "))
        self.assertEqual(lines[1:], sorted(lines[1:]))
        area = {"INV": 2, "NAND2": 3, "AND2": 4, "NOR2": 3, "NAND3": 4,
                "AOI21": 4, "OAI21": 4, "XNOR2": 8, "XOR2": 8}
        self.assertEqual(int(lines[0].split()[1]), sum(area[l.split()[0]] for l in lines[1:]))
        self.assertIn("r", [l.split()[1] for l in lines[1:]])   # the root is always a gate

    def test_bad_file(self):
        p = run("map", self.write(".inputs a\n.node n OR2 a a\n.root n\n"))
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, "")
        self.assertIn("unknown type 'OR2'", p.stderr)

    def test_missing_file(self):
        p = run("map", os.path.join(self.tmp.name, "nope.txt"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("cannot read", p.stderr)

    def test_unknown_command(self):
        self.assertNotEqual(run("cover", "x").returncode, 0)

    def test_delay_nand2(self):
        p = run("delay", self.write(".inputs a b\n.node n1 AND2 a b\n.node n2 INV n1\n.root n2\n"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "DELAY 1\nAREA 3\nNAND2 n2\n")

    def test_delay_uses_arrival(self):
        p = run("delay", self.write(".inputs a b\n.arrival a 5\n"
                                    ".node n1 AND2 a b\n.node n2 INV n1\n.root n2\n"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "DELAY 6\nAREA 3\nNAND2 n2\n")

    def test_delay_recovers_area_off_the_critical_path(self):
        # x1 is late, so n1 (through n2) is critical and n3 has slack: the slower, smaller
        # NAND3 at n3 keeps delay 9 and gives area 18 (the fastest cover there gives 21).
        text = (".inputs x0 x1\n.arrival x1 3\n"
                ".node n2 AND2 x1 x1\n.node n1 AND2 x0 n2\n.node n5 AND2 x0 x0\n"
                ".node n6 INV x1\n.node n4 AND2 n5 n6\n.node n3 INV n4\n"
                ".node n0 AND2 n1 n3\n.root n0\n")
        p = run("delay", self.write(text))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "DELAY 9\nAREA 18\n"
                                   "AND2 n0\nAND2 n1\nAND2 n2\nINV n6\nNAND3 n3\n")

    def test_delay_bad_file(self):
        p = run("delay", self.write(".inputs a\n.node n INV a\n.root n\n.arrival n 2\n"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("not a primary input", p.stderr)


if __name__ == "__main__":
    unittest.main()
