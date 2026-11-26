"""Tests for subject.py, the subject-tree parser.

Run from the repository root:
    python3 -m unittest discover -s tests -v
or
    python3 tests/test_subject.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from subject import ParseError, parse_text  # noqa: E402

NAND2 = """\
.inputs a b
.node n1 AND2 a b
.node n2 INV n1
.root n2
"""

# XOR of two inputs: each input feeds two leaves.
XOR = """\
.inputs a b
.node i1 INV b
.node n1 AND2 a i1
.node i2 INV n1
.node i3 INV a
.node n2 AND2 i3 b
.node i4 INV n2
.node n3 AND2 i2 i4
.node r INV n3
.root r
"""


class GoodInputs(unittest.TestCase):

    def test_nand2(self):
        t = parse_text(NAND2)
        self.assertEqual(t.inputs, ["a", "b"])
        self.assertEqual(t.nodes, {"n1": ("AND2", ("a", "b")), "n2": ("INV", ("n1",))})
        self.assertEqual(t.root, "n2")
        self.assertEqual(t.arrival, {"a": 0, "b": 0})
        self.assertEqual(t.postorder(), ["n1", "n2"])

    def test_helpers(self):
        t = parse_text(NAND2)
        self.assertTrue(t.is_input("a"))
        self.assertFalse(t.is_input("n1"))
        self.assertTrue(t.is_node("n1"))
        self.assertFalse(t.is_node("a"))
        self.assertEqual(t.kind("n1"), "AND2")
        self.assertIsNone(t.kind("a"))
        self.assertEqual(t.children("n2"), ("n1",))
        self.assertEqual(t.children("a"), ())

    def test_input_feeds_several_leaves(self):
        t = parse_text(XOR)
        self.assertEqual(len(t.nodes), 8)
        order = t.postorder()
        self.assertEqual(order[-1], "r")
        self.assertEqual(sorted(order), sorted(t.nodes))
        for n in order:   # every child node comes before its parent
            for c in t.children(n):
                if t.is_node(c):
                    self.assertLess(order.index(c), order.index(n))

    def test_comments_and_blank_lines(self):
        text = "# header\n\n.inputs a b   # two inputs\n\t.node n1 AND2 a b#tight\n.root n1\n# end\n"
        t = parse_text(text)
        self.assertEqual(t.nodes, {"n1": ("AND2", ("a", "b"))})

    def test_child_defined_later(self):
        t = parse_text(".inputs a b\n.root n2\n.node n2 INV n1\n.node n1 AND2 a b\n")
        self.assertEqual(t.postorder(), ["n1", "n2"])

    def test_directive_over_several_lines(self):
        t = parse_text(".inputs a\n b\n.node n1\n AND2 a b\n.root n1")
        self.assertEqual(t.inputs, ["a", "b"])
        self.assertEqual(t.nodes, {"n1": ("AND2", ("a", "b"))})

    def test_several_inputs_lines(self):
        t = parse_text(".inputs a\n.inputs b\n.node n1 AND2 a b\n.root n1")
        self.assertEqual(t.inputs, ["a", "b"])

    def test_arrival(self):
        t = parse_text(NAND2 + ".arrival b 5\n.arrival a -1\n")
        self.assertEqual(t.arrival, {"a": -1, "b": 5})

    def test_arrival_before_inputs(self):
        t = parse_text(".arrival a 3\n" + NAND2)
        self.assertEqual(t.arrival, {"a": 3, "b": 0})

    def test_deep_chain(self):
        n = 5000   # deeper than Python's default recursion limit
        text = ".inputs a\n" + "".join(
            f".node n{i} INV {'a' if i == 0 else f'n{i - 1}'}\n" for i in range(n)) + f".root n{n - 1}\n"
        t = parse_text(text)
        self.assertEqual(t.postorder(), [f"n{i}" for i in range(n)])
        self.assertEqual(t.levelorder(), [f"n{i}" for i in reversed(range(n))])

    def test_levelorder_root_and_two_children(self):
        t = parse_text(".inputs x y\n.node b INV x\n.node c INV y\n.node a AND2 b c\n.root a\n")
        self.assertEqual(t.levelorder(), ["a", "b", "c"])

    def test_levelorder_follows_child_order(self):
        t = parse_text(".inputs x y\n.node b INV x\n.node c INV y\n.node a AND2 c b\n.root a\n")
        self.assertEqual(t.levelorder(), ["a", "c", "b"])

    def test_levelorder_leaves_out_inputs(self):
        self.assertEqual(parse_text(NAND2).levelorder(), ["n2", "n1"])

    def test_levelorder_xor(self):
        # r / n3 / i2 i4 / n1 n2 / i1 i3: one level after another, left to right.
        self.assertEqual(parse_text(XOR).levelorder(),
                         ["r", "n3", "i2", "i4", "n1", "n2", "i1", "i3"])


class BadInputs(unittest.TestCase):
    """Each text must raise ParseError whose message contains the given fragment."""

    CASES = {
        "unknown type":       (".inputs a\n.node n OR2 a a\n.root n", "unknown type 'OR2'"),
        "missing child":      (".inputs a\n.node n AND2 a\n.root n", "expected child 2"),
        "missing child, EOF": (".inputs a\n.root n\n.node n AND2 a", "expected child 2"),
        "extra child":        (".inputs a\n.node n INV a a\n.root n", "unexpected token 'a'"),
        "undefined child":    (".inputs a\n.node n INV z\n.root n", "'z' is neither"),
        "same child twice":   (".inputs a\n.node i INV a\n.node n AND2 i i\n.root n", "uses node 'i' twice"),
        "two parents":        (".inputs a\n.node i INV a\n.node m INV i\n.node n AND2 i m\n.root n",
                               "has two parents"),
        "no root":            (".inputs a\n.node n INV a", "no .root"),
        "two roots":          (NAND2 + ".root n1\n", ".root given twice"),
        "root is input":      (".inputs a\n.node n INV a\n.root a", "is not a node"),
        "root has parent":    (".inputs a\n.node i INV a\n.node n INV i\n.root i", "has a parent"),
        "node not below root": (NAND2 + ".node x INV a\n", "not below the root: x"),
        "duplicate node":     (NAND2 + ".node n1 INV a\n", "defined twice"),
        "duplicate input":    (".inputs a a\n.node n INV a\n.root n", "declared twice"),
        "input is a node":    (".inputs a n\n.node n INV a\n.root n", "both an input and a node"),
        "arrival not int":    (NAND2 + ".arrival a x\n", "not an integer"),
        "arrival not input":  (NAND2 + ".arrival n1 2\n", "not a primary input"),
        "arrival twice":      (NAND2 + ".arrival a 1\n.arrival a 2\n", "given twice"),
        "arrival no value":   (NAND2 + ".arrival a\n", "expected an arrival time"),
        "unknown directive":  (NAND2 + ".output n2\n", "unexpected token '.output'"),
        "token before directive": ("a\n" + NAND2, "unexpected token 'a'"),
    }

    def test_rejected(self):
        for name, (text, fragment) in self.CASES.items():
            with self.subTest(name):
                with self.assertRaises(ParseError) as cm:
                    parse_text(text)
                self.assertIn(fragment, str(cm.exception))

    def test_error_names_the_line(self):
        with self.assertRaises(ParseError) as cm:
            parse_text(".inputs a\n\n# c\n.node n INV z\n.root n")
        self.assertTrue(str(cm.exception).startswith("line 4:"), str(cm.exception))


if __name__ == "__main__":
    unittest.main()
