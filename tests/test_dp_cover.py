"""Check dp_cover.area_cover against an exhaustive search on random small trees.

The exhaustive search lists *every* cover of a tree (exponential, so trees are kept to
at most 9 nodes) and takes the minimum (area, signature).  It uses pattern_lib.match for
the matching, so it tests the DP step, not the matcher.  It is a test oracle only; it is
not used by run.py.

Run from the repository root:
    python3 -m unittest discover -s tests -v       (all tests)
    python3 tests/test_dp_cover.py                 (this file)
    python3 tests/test_dp_cover.py --show 3        (print up to 3 counterexamples as tree files)
    python3 tests/test_dp_cover.py --trials 10000 --seed 7

Expects area_cover(tree) -> (total_area, cover, signature), where cover is a SubjectTree
with cover.nodes[gate] = (pattern, [input signals]) and signature is the cover's signature.
"""

import itertools
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dp_cover      # noqa: E402
import pattern_lib   # noqa: E402
import subject       # noqa: E402

TRIALS = 3000
SEED = 1


def all_covers(tree, node, memo):
    """Every (area, signature) a cover of the subtree at node can have."""
    if node in memo:
        return memo[node]
    res = []
    for p in pattern_lib.PATTERN_LIB:
        _, ways = pattern_lib.match(tree, p, node)
        for inputs in ways:
            subs = [all_covers(tree, s, memo) for s in inputs if tree.is_node(s)]
            for combo in itertools.product(*subs):
                area = pattern_lib.PATTERN_AREA[p] + sum(c[0] for c in combo)
                sig = p + "(" + ",".join(sorted(c[1] for c in combo)) + ")"
                res.append((area, sig))
    memo[node] = res
    return res


def best_cover(tree):
    """Minimum area, then smallest signature, over every cover of the tree."""
    return min(all_covers(tree, tree.root, {}))


def dp_signature(tree, dp, node):
    """Signature of the cover that dp chose, following it down from node."""
    pattern, inputs = dp[node]
    kids = sorted(dp_signature(tree, dp, s) for s in inputs if tree.is_node(s))
    return pattern + "(" + ",".join(kids) + ")"


def random_tree_text(rng, n_nodes, n_inputs):
    """A random AND2/INV tree in the input-file format.  Inputs may repeat, so XOR
    shapes on repeated inputs and AND2 nodes with the same input twice do occur."""
    ins = [f"x{i}" for i in range(n_inputs)]
    lines = []
    count = [0]

    def build(budget):
        if budget <= 0:
            return rng.choice(ins)
        name = f"n{count[0]}"
        count[0] += 1
        if rng.random() < 0.45:
            child = build(budget - 1)
            lines.append(f".node {name} INV {child}")
        else:
            k = rng.randint(0, budget - 1)
            a, b = build(k), build(budget - 1 - k)
            lines.append(f".node {name} AND2 {a} {b}")
        return name

    root = build(n_nodes)
    if root in ins:     # budget 0 gave a bare input; wrap it so there is a node
        lines.append(f".node n{count[0]} INV {root}")
        root = f"n{count[0]}"
    return ".inputs " + " ".join(ins) + "\n" + "\n".join(lines) + f"\n.root {root}\n"


def run_trials(trials, seed):
    """Return (area_failures, signature_failures), each a list of
    (tree_text, (dp_area, dp_signature), (best_area, best_signature))."""
    rng = random.Random(seed)
    bad_area, bad_sig = [], []
    for _ in range(trials):
        text = random_tree_text(rng, rng.randint(1, 9), rng.randint(1, 3))
        tree = subject.parse_text(text)
        total, cover, signature = dp_cover.area_cover(tree)
        assert signature == dp_signature(tree, cover.nodes, tree.root), text
        got = (total, signature)
        want = best_cover(tree)
        if got[0] != want[0]:
            bad_area.append((text, got, want))
        elif got[1] != want[1]:
            bad_sig.append((text, got, want))
    return bad_area, bad_sig


def describe(failures, limit=1):
    out = []
    for text, got, want in failures[:limit]:
        out.append(f"\n# dp_cover:   area {got[0]}  {got[1]}\n"
                   f"# exhaustive: area {want[0]}  {want[1]}\n{text}")
    return "".join(out)


class AgainstExhaustiveSearch(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.bad_area, cls.bad_sig = run_trials(TRIALS, SEED)

    def test_minimum_area(self):
        self.assertEqual(len(self.bad_area), 0,
                         f"{len(self.bad_area)}/{TRIALS} trees with a wrong area"
                         + describe(self.bad_area))

    def test_signature_tie_break(self):
        self.assertEqual(len(self.bad_sig), 0,
                         f"{len(self.bad_sig)}/{TRIALS} trees with the right area but not the "
                         f"smallest signature" + describe(self.bad_sig))


class KnownTies(unittest.TestCase):
    """Small trees where two covers have the same area."""

    def test_nand3_either_and2(self):
        # NAND3 at n1 can put AND2(a,b) on n3 or on n4; both give area 12 in total.
        tree = subject.parse_text(
            ".inputs x0 x1\n.node n3 AND2 x1 x1\n.node n5 INV x1\n.node n4 AND2 x0 n5\n"
            ".node n2 AND2 n3 n4\n.node n1 INV n2\n.node n0 INV n1\n.root n0\n")
        total, cover, signature = dp_cover.area_cover(tree)
        self.assertEqual(total, 12)
        self.assertEqual(signature, "INV(NAND3(AND2(),INV()))")
        self.assertEqual(dp_signature(tree, cover.nodes, tree.root), signature)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--trials", type=int, default=TRIALS)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--show", type=int, default=0, metavar="N",
                    help="print up to N counterexamples of each kind instead of running unittest")
    a = ap.parse_args()
    TRIALS, SEED = a.trials, a.seed
    if a.show:
        bad_area, bad_sig = run_trials(TRIALS, SEED)
        print(f"{TRIALS} trees (seed {SEED}): wrong area {len(bad_area)}, "
              f"right area but wrong signature {len(bad_sig)}")
        print(describe(bad_area, a.show) + describe(bad_sig, a.show))
        sys.exit(1 if bad_area or bad_sig else 0)
    unittest.main(argv=sys.argv[:1], verbosity=2)
