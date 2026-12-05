"""The covering problem of one subject tree with the DP's own matches, for SA and CMSA.

dag_cover.DagProblem finds matches by function (5-input cuts of an AIG, both phases).
TreeProblem instead takes exactly the matches the DP considers: at every tree node, every
way pattern_lib.match (unchanged) fits each of the nine patterns, matched by shape on the
tree as given.  So SA and CMSA search the same set of covers as dp_cover.area_cover, whose
result is then the optimum of this problem; they can at best equal it.

Signals: one per tree node (literal 2 * index, nodes numbered after the primary inputs in
postorder, so a node's inputs have smaller literals); primary inputs are free.  Variables
x_j (match j used) and z_s (node s is an input of a used match, or the root).  Rows
(G w >= b): z_s <= sum of the matches at s; at most one match per node; z_t >= the sum
of the matches that read t (in a tree, one chosen match reads each needed node); the
root is needed.  The attributes are the ones dag_cover's solvers, cmsa and sa use.
"""

import time
from types import SimpleNamespace

import numpy as np
import scipy.sparse as sp

import pattern_lib


class TreeProblem:

    def __init__(self, tree):
        t0 = time.perf_counter()
        self.tree = tree
        n_in = len(tree.inputs)
        lit = {x: 2 * (i + 1) for i, x in enumerate(tree.inputs)}
        order = tree.postorder()
        for k, name in enumerate(order):
            lit[name] = 2 * (n_in + 1 + k)
        self.lit = lit
        self.name_of = {v: k for k, v in lit.items()}
        self.free = {lit[x] for x in tree.inputs}
        # what sa and dag_cover read from a Dag: node indices from first_and on
        self.dag = SimpleNamespace(inputs=list(tree.inputs), first_and=n_in + 1)
        target, gate, cost, inputs, by_signal = [], [], [], [], {}
        for name in order:
            s = lit[name]
            by_signal[s] = []
            for pat in pattern_lib.PATTERN_LIB:
                matched, ways = pattern_lib.match(tree, pat, name)
                for ins in ways if matched else ():
                    by_signal[s].append(len(target))
                    target.append(s)
                    gate.append(pat)
                    cost.append(pattern_lib.PATTERN_AREA[pat])
                    inputs.append(tuple(lit[x] for x in ins))
        self.target, self.gate, self.inputs = target, gate, inputs
        self.cost = np.array(cost, dtype=float)
        self.by_signal = by_signal
        self.inv_of = {}                        # no INV from another phase: one phase only
        self.is_inv_pair = np.zeros(len(target), dtype=bool)
        self.n_x = len(target)
        signals = [lit[name] for name in order]
        self.z_of = {s: self.n_x + i for i, s in enumerate(signals)}
        self.n = self.n_x + len(signals)
        self.outputs = [lit[tree.root]]

        rows, cols, vals, b = [], [], [], []

        def row(entries, rhs):
            r = len(b)
            for col, val in entries:
                rows.append(r)
                cols.append(col)
                vals.append(val)
            b.append(rhs)

        readers = {}
        for s in signals:
            js = by_signal[s]
            row([(j, 1.0) for j in js] + [(self.z_of[s], -1.0)], 0.0)   # z_s <= sum x_j
            row([(j, -1.0) for j in js], -1.0)                            # one match at s
            for j in js:
                for t in set(inputs[j]):
                    if t not in self.free:
                        readers.setdefault(t, []).append(j)
        for t, js in readers.items():                                     # z_t >= readers
            row([(self.z_of[t], 1.0)] + [(j, -1.0) for j in js], 0.0)
        row([(self.z_of[self.outputs[0]], 1.0)], 1.0)                     # the root
        self.G = sp.csr_matrix((vals, (rows, cols)), shape=(len(b), self.n))
        self.Gt = self.G.T.tocsr()
        self.b = np.array(b)
        self.build_time = time.perf_counter() - t0

    def extract(self, x, rng=None, eps=1e-3, temperature=1.0):
        """Follow the root down, taking the match with the largest x (ties: less area);
        with rng, randomized rounding as in DagProblem.extract."""
        x = np.asarray(x)[: self.n_x]
        if rng is None:
            def key(i):
                return (x[i], -self.cost[i])
        else:
            def key(i):
                return (np.log(x[i] + eps) / temperature
                        - np.log(-np.log(rng.uniform(1e-12, 1.0))))
        chosen, stack = {}, list(self.outputs)
        while stack:
            s = stack.pop()
            if s not in chosen:
                chosen[s] = max(self.by_signal[s], key=key)
                stack.extend(t for t in self.inputs[chosen[s]]
                             if t not in self.free and t not in chosen)
        return chosen

    def netlist(self, chosen):
        """(gates in topological order, outputs); see aig_io.evaluate_netlist."""
        gates = [(self.gate[chosen[s]], self.name_of[s],
                  [self.name_of[t] for t in self.inputs[chosen[s]]]) for s in sorted(chosen)]
        return gates, [self.name_of[self.outputs[0]]]

    def area(self, chosen):
        return float(sum(self.cost[j] for j in chosen.values()))
