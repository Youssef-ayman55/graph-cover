"""Checks for the CMSA experiment (library, aig_io, dag_cover, yosys_abc).

    python -m unittest discover -s experiments -p "test_*.py" -v
"""

import os
import random
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import aig_io      # noqa: E402
import dag_cover   # noqa: E402
import yosys_abc   # noqa: E402

C17 = os.path.join(HERE, "benchmarks", "iscas85", "c17.bench")


def random_dag(seed, n_inputs=6, n_ands=40, n_outputs=4):
    """A random multi-output AIG with shared logic."""
    rng = random.Random(seed)
    dag = aig_io.Dag([f"x{i}" for i in range(n_inputs)], [f"y{i}" for i in range(n_outputs)])
    lits = [2 * (i + 1) for i in range(n_inputs)]
    for _ in range(n_ands):
        a, b = rng.sample(lits, 2)
        lits.append(dag.add_and(a ^ rng.getrandbits(1), b ^ rng.getrandbits(1)))
    dag.outputs = [lits[-1 - i] ^ rng.getrandbits(1) for i in range(n_outputs)]
    return dag.finish()


class Checks:
    """Checks shared by the test classes."""

    def check(self, dag, prob, result):
        gates, outs = prob.netlist(result["chosen"])
        ok, area, _ = aig_io.evaluate_netlist(dag, gates, outs)
        self.assertTrue(ok)
        self.assertEqual(area, result["area"])

    def check_start(self, ref, gates, outs):
        """A netlist rebuilt as a Dag is a feasible cover, no larger, and CMSA started
        from it is valid and never worse."""
        _, net_area, _ = aig_io.evaluate_netlist(ref, gates, outs)
        dag, cover = aig_io.dag_from_netlist(ref.inputs, ref.output_names, gates, outs)
        prob = dag_cover.DagProblem(dag, extra=cover)
        start = prob.cover_of(cover)
        self.assertEqual(dag_cover._max_violation(prob, prob.point(start)), 0.0)
        g2, o2 = prob.netlist(start)
        ok, area, _ = aig_io.evaluate_netlist(ref, g2, o2)
        self.assertTrue(ok)
        self.assertLessEqual(area, net_area)
        for solvers in ((), ("lp",), ("adam",)):
            r = dag_cover.cmsa(prob, solvers=solvers, start=[start], seeds=(0,), roundings=2,
                               budget=200, time_limit=10)
            self.check(ref, prob, r)
            self.assertLessEqual(r["area"], prob.area(start))
        return area


class Covering(Checks, unittest.TestCase):

    def test_every_solver_gives_the_circuit(self):
        for seed in range(6):
            dag = random_dag(seed)
            prob = dag_cover.DagProblem(dag)
            for r in (dag_cover.greedy(prob), dag_cover.adam(prob, budget=400),
                      dag_cover.lbfgsb(prob, budget=200), dag_cover.lp(prob),
                      dag_cover.ilp(prob, time_limit=20)):
                self.check(dag, prob, r)

    def test_tight_rows_keep_the_optimum_and_bounds_hold(self):
        for seed in range(6):
            dag = random_dag(seed, n_ands=18, n_outputs=3)
            tight = dag_cover.DagProblem(dag)
            weak = dag_cover.DagProblem(dag, tight=False)
            a, b = dag_cover.ilp(tight, time_limit=60), dag_cover.ilp(weak, time_limit=60)
            self.assertTrue(a["optimal"] and b["optimal"])
            self.assertEqual(a["area"], b["area"])
            self.assertLessEqual(dag_cover.lp(tight)["bound"], a["area"] + 1e-6)
            self.assertLessEqual(dag_cover.lp(weak)["bound"], dag_cover.lp(tight)["bound"] + 1e-6)
            for r in (dag_cover.greedy(tight), dag_cover.adam(tight, budget=300)):
                self.assertGreaterEqual(r["area"], a["area"])

    def test_randomized_rounding_gives_valid_covers(self):
        dag = random_dag(5)
        prob = dag_cover.DagProblem(dag)
        x = dag_cover.adam(prob, budget=300)["w"]
        rng = np.random.default_rng(0)
        for _ in range(10):
            chosen = prob.extract(x, rng=rng, temperature=0.25)
            self.check(dag, prob, {"chosen": chosen, "area": prob.area(chosen)})

    def test_cmsa_is_valid_and_never_worse_than_its_incumbents(self):
        for seed in range(3):
            dag = random_dag(seed, n_ands=40, n_outputs=4)
            prob = dag_cover.DagProblem(dag)
            for solvers in ((), ("adam",), ("lbfgsb",), ("lp",), ("adam", "lp")):
                for parallel in (True, False):
                    r = dag_cover.cmsa(prob, solvers=solvers, seeds=(0, 1), roundings=3,
                                       budget=300, time_limit=10, parallel=parallel)
                    self.check(dag, prob, r)
                    self.assertLessEqual(r["area"], r["incumbent_best"])
                    for s in r["subs"]:
                        self.assertLess(s["kept"], r["matches"] + 1)

    def test_netlist_as_a_starting_cover(self):
        # y = !(a&b), z = a&b, w = !(a&b) & !c; the netlist makes both phases of a&b
        # with two gates (NAND2 3 + AND2 4 + NOR2 3 = 10): the AND2 becomes an INV (2)
        ref = aig_io.Dag(["a", "b", "c"], ["y", "z", "w"])
        ab = ref.add_and(2, 4)
        ref.outputs = [ab ^ 1, ab, ref.add_and(ab ^ 1, 7)]
        ref.finish()
        gates = [("NAND2", "n1", ["a", "b"]), ("AND2", "n2", ["a", "b"]),
                 ("NOR2", "n3", ["n2", "c"])]
        self.assertEqual(self.check_start(ref, gates, ["n1", "n2", "n3"]), 8)

    def test_aiger_round_trip(self):
        dag = random_dag(3)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.aig")
            aig_io.write_aiger(dag, path)
            back = aig_io.read_aiger(path)
        self.assertEqual((back.inputs, back.output_names), (dag.inputs, dag.output_names))
        width, vals = aig_io.input_patterns(dag)
        self.assertEqual(aig_io.simulate(back, vals, width), aig_io.simulate(dag, vals, width))


class Yosys(Checks, unittest.TestCase):

    def test_parse_multi_output_blif(self):
        text = (".model t\n.inputs a b\n.outputs y z w v\n.gate NAND2 a=a b=b Y=y\n"
                ".gate INV a=y Y=t\n.names t z\n1 1\n.names w\n1\n.names b v\n1 1\n.end\n")
        gates, outs = yosys_abc.parse_mapped_blif(text)
        self.assertEqual(gates, [("NAND2", "y", ["a", "b"]), ("INV", "t", ["y"])])
        self.assertEqual(outs, {"y": "y", "z": "t", "w": 1, "v": "b"})

    @unittest.skipUnless(yosys_abc.available(), "yosys-abc not found")
    def test_yosys_netlist_on_c17_and_as_a_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.aig")
            yosys_abc.prepare(C17, path)
            ref = aig_io.read_aiger(path)
        gates, outs, _ = yosys_abc.map_yosys(C17)
        outs = [outs[o] for o in ref.output_names]
        ok, _, _ = aig_io.evaluate_netlist(ref, gates, outs)
        self.assertTrue(ok)
        self.check_start(ref, gates, outs)


if __name__ == "__main__":
    unittest.main()
