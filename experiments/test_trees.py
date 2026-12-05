"""Checks for the tree comparison (run_trees.py, tree_problem.py) and the
read-once trees of gen_trees.py.

    python -m unittest discover -s experiments -p "test_*.py" -v
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import aig_io      # noqa: E402
import dag_cover   # noqa: E402
import dp_cover    # noqa: E402
import gen_trees   # noqa: E402
import pattern_lib  # noqa: E402
import run_trees   # noqa: E402
import sa          # noqa: E402
import subject     # noqa: E402
import tree_problem  # noqa: E402


def trees():
    for shape in ("deep", "balanced"):
        for seed in range(3):
            yield subject.parse_text(
                gen_trees.random_tree(60, 0, seed, shape=shape, read_once=True))


class Trees(unittest.TestCase):

    def test_read_once_trees_use_every_input_once(self):
        for tree in trees():
            uses = {}
            for kind, kids in tree.nodes.values():
                for k in kids:
                    if k in tree.inputs:
                        uses[k] = uses.get(k, 0) + 1
            # a leaf reads one input once, an XOR motif reads its two inputs twice each
            self.assertEqual(set(uses), set(tree.inputs))
            self.assertTrue(all(n in (1, 2) for n in uses.values()))
            # (so the function is not a constant; random vectors cannot show it, since a
            # deep AND chain is 1 on very few of them)

    def test_reference_dag_matches_the_tree(self):
        for tree in trees():
            ref = run_trees.dag_from_tree(tree)
            # the tree itself as a netlist of AND2 / INV must equal the reference
            gates = [(pattern_lib.INV if kind == pattern_lib.INV else "AND2", name, list(kids))
                     for name, (kind, kids) in ((n, tree.nodes[n]) for n in tree.postorder())]
            ok, _, _ = aig_io.evaluate_netlist(ref, gates, [tree.root])
            self.assertTrue(ok)

    def test_dp_netlist_is_correct_and_has_the_dp_area(self):
        for tree in trees():
            area, cover, _ = dp_cover.area_cover(tree)
            gates, outs = run_trees.dp_netlist(cover)
            ok, a, _ = aig_io.evaluate_netlist(run_trees.dag_from_tree(tree), gates, outs)
            self.assertTrue(ok)
            self.assertEqual(a, area)

    def test_tree_problem_has_the_dps_matches_and_optimum(self):
        texts = [gen_trees.random_tree(40, 5, seed) for seed in range(3)]    # shared inputs
        texts += [gen_trees.random_tree(60, 0, seed, shape=shape, read_once=True)
                  for seed in range(2) for shape in ("deep", "balanced")]
        for text in texts:
            tree = subject.parse_text(text)
            ref = run_trees.dag_from_tree(tree)
            prob = tree_problem.TreeProblem(tree)
            n_ways = sum(len(pattern_lib.match(tree, p, v)[1])
                         for v in tree.nodes for p in pattern_lib.PATTERN_LIB)
            self.assertEqual(prob.n_x, n_ways)
            dp = dp_cover.area_cover(tree)[0]
            covers = [dag_cover.greedy(prob)["chosen"]]
            lp = dag_cover.lp(prob)
            self.assertLessEqual(lp["bound"], dp + 1e-6)          # a lower bound
            covers.append(lp["chosen"])
            covers.append(sa.anneal(prob, covers[0], max_moves=3000)["chosen"])
            c = dag_cover.cmsa(prob, solvers=("lp",), time_limit=5, parallel=False)
            self.assertEqual(c["area"], dp)                       # LP + ILP reach the DP
            covers.append(c["chosen"])
            for chosen in covers:
                ok, area, _ = aig_io.evaluate_netlist(ref, *prob.netlist(chosen))
                self.assertTrue(ok)
                self.assertEqual(area, prob.area(chosen))
                self.assertGreaterEqual(area, dp)                 # nothing beats the DP



if __name__ == "__main__":
    unittest.main()
