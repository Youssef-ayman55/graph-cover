"""Checks for the simulated-annealing experiment (sa.py).

    python -m unittest discover -s experiments -p "test_*.py" -v
"""

import os
import random
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import aig_io      # noqa: E402
import dag_cover   # noqa: E402
import sa          # noqa: E402
import yosys_abc   # noqa: E402
from test_cmsa import C17, Checks, random_dag   # noqa: E402


def recount(st):
    """True when the state's live set, reference counts and area match a recount."""
    p, refs = st.p, {}
    for lit in p.outputs:
        if lit > 1 and lit not in p.free:
            refs[lit] = refs.get(lit, 0) + 1
    for j in st.match.values():
        for t in p.inputs[j]:
            if t not in p.free:
                refs[t] = refs.get(t, 0) + 1
    same_refs = all(st.refs.get(s, 0) == refs.get(s, 0) for s in set(refs) | set(st.refs))
    same_live = set(refs) == set(st.match) and sorted(st.live) == sorted(st.match)
    area = sum(p.cost[j] for j in st.match.values())
    return same_refs and same_live and abs(area - st.area) < 1e-6


class Annealing(Checks, unittest.TestCase):

    def test_moves_and_undo_keep_a_consistent_valid_cover(self):
        for seed in range(10):
            dag = random_dag(seed, n_ands=60, n_outputs=5)
            prob = dag_cover.DagProblem(dag)
            st = sa._State(prob, dag_cover.greedy(prob)["chosen"], random.Random(seed), 0.9, 3.0)
            coin = random.Random(seed)
            for _ in range(2000):
                area = st.area
                if st.move() is not None and coin.random() < 0.5:
                    st.undo(area)
            st.journal = None
            self.assertTrue(recount(st))
            self.check(dag, prob, {"chosen": st.match, "area": st.area})

    @unittest.skipUnless(yosys_abc.available(), "yosys-abc not found")
    def test_yosys_start_has_no_dead_gates(self):
        # c6288: Yosys makes some complements with their own gate and an INV of it; once
        # the second gate becomes an INV, those INVs are read by nothing and are dropped
        src = os.path.join(HERE, "benchmarks", "iscas85", "c6288.bench")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.aig")
            yosys_abc.prepare(src, path)
            ref = aig_io.read_aiger(path)
        gates, outs, _ = yosys_abc.map_yosys(src)
        outs = [outs[o] for o in ref.output_names]
        dag, cover = aig_io.dag_from_netlist(ref.inputs, ref.output_names, gates, outs)
        prob = dag_cover.DagProblem(dag, extra=cover)
        start = prob.cover_of(cover)
        st = sa._State(prob, start, random.Random(0), 0.9, 3.0)
        self.assertEqual(st.match, start)
        self.check(ref, prob, {"chosen": start, "area": prob.area(start)})

    def test_start_is_rebuilt_exactly(self):
        dag = random_dag(7, n_ands=60, n_outputs=5)
        prob = dag_cover.DagProblem(dag)
        start = dag_cover.adam(prob, budget=300)["chosen"]
        st = sa._State(prob, start, random.Random(0), 0.9, 3.0)
        self.assertEqual(st.match, start)
        self.assertEqual(st.area, prob.area(start))

    def test_anneal_is_valid_never_worse_and_reproducible(self):
        for seed in range(5):
            dag = random_dag(seed, n_ands=60, n_outputs=5)
            prob = dag_cover.DagProblem(dag)
            start = dag_cover.greedy(prob)["chosen"]
            r = sa.anneal(prob, start, max_moves=5000, seed=seed)
            self.check(dag, prob, r)
            self.assertLessEqual(r["area"], prob.area(start))
            again = sa.anneal(prob, start, max_moves=5000, seed=seed)
            self.assertEqual(again["chosen"], r["chosen"])

    @unittest.skipUnless(yosys_abc.available(), "yosys-abc not found")
    def test_from_yosys_on_c17(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.aig")
            yosys_abc.prepare(C17, path)
            ref = aig_io.read_aiger(path)
        gates, outs, _ = yosys_abc.map_yosys(C17)
        outs = [outs[o] for o in ref.output_names]
        dag, cover = aig_io.dag_from_netlist(ref.inputs, ref.output_names, gates, outs)
        prob = dag_cover.DagProblem(dag, extra=cover)
        start = prob.cover_of(cover)
        r = sa.anneal(prob, start, max_moves=3000)
        self.check(ref, prob, r)
        self.assertLessEqual(r["area"], prob.area(start))


if __name__ == "__main__":
    unittest.main()
