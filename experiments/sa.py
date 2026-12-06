"""Simulated annealing for area-mode DAG covering, started from Yosys's netlist.

The problem is dag_cover.DagProblem (the matches of the graph rebuilt from Yosys's
netlist); the start is Yosys's netlist as a cover (DagProblem.cover_of).

State: a cover, kept as the match of every live signal (a node in one phase that the
outputs need) and a reference count per signal: how many live matches read it, plus one
per output.  The area is the sum of the live matches' areas.  This is the reference
counting ABC's mapper uses for exact area (ref / deref of a match's inputs).

Move: pick a live signal s uniformly and give it another of its matches (a different
gate or cut, or an INV from the other phase when that phase has a real gate).  The new
match's inputs are referenced, then the old match's inputs dereferenced; a signal whose
count reaches 0 is freed with everything only it needed, and a newly needed signal is
given a match by the fill rule (with probability `greedy_fill` the match with the
smallest area + `fill_guess` per input that is not live yet, else a random one).  So a
move changes only the logic it touches, and every state is a valid cover: gate inputs
are lower nodes, and an INV from the other phase is allowed only when that phase has a
real gate, so no cycles.

Acceptance (Metropolis): a move that changes the area by d is kept if d <= 0, else with
probability exp(-d / T); a rejected move is undone from a journal.  T falls
geometrically from T0 to T_end over the time budget (or over max_moves when given):
T0 makes the average uphill move of a warm-up sample accepted with probability 1/2,
T_end makes an uphill move of the INV's area accepted with probability 1/1000.  The best
cover seen is returned, so the result is never larger than the start.

Several chains (parallel_anneal): independent chains, each in its own worker process,
from Yosys's cover or from random covers (each needed signal takes a uniformly random
match), with different seeds; the best result is kept.  Processes, not threads: the
annealing is pure Python, so threads share the GIL and take turns (four threads on c432
made 476k moves in 3 s together, one chain alone 489k).

S. Kirkpatrick, C. D. Gelatt and M. P. Vecchi, "Optimization by simulated annealing,"
Science 220(4598), 1983.
"""

import math
import random
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np


class _State:
    def __init__(self, prob, start, rng, greedy_fill, fill_guess):
        self.p = prob
        self.rng = rng
        self.greedy_fill = greedy_fill
        self.fill_guess = fill_guess
        self.match, self.refs = {}, {}
        self.live, self.pos = [], {}
        self.area = 0.0
        self.journal = None
        self.prefer = dict(start)            # the start's matches, used while building
        for lit in prob.outputs:
            if lit > 1 and lit not in prob.free:
                self.ref(lit)
        self.prefer = None

    # --- the cover, with the journal ----------------------------------------------
    def _set(self, s, j):
        old = self.match.get(s)
        if self.journal is not None:
            self.journal.append(("m", s, old))
        if old is None:
            self.pos[s] = len(self.live)
            self.live.append(s)
        else:
            self.area -= self.p.cost[old]
        self.match[s] = j
        self.area += self.p.cost[j]

    def _unset(self, s):
        old = self.match.pop(s)
        if self.journal is not None:
            self.journal.append(("m", s, old))
        self.area -= self.p.cost[old]
        i, last = self.pos.pop(s), self.live.pop()
        if last != s:
            self.live[i] = last
            self.pos[last] = i

    def _count(self, s, d):
        self.refs[s] = self.refs.get(s, 0) + d
        if self.journal is not None:
            self.journal.append(("r", s, d))
        return self.refs[s]

    def undo(self, area):
        for kind, s, v in reversed(self.journal):
            if kind == "r":
                self.refs[s] -= v
            elif v is None:                     # s was added: remove it
                del self.match[s]
                i, last = self.pos.pop(s), self.live.pop()
                if last != s:
                    self.live[i] = last
                    self.pos[last] = i
            else:                               # s had match v: put it back
                if s not in self.match:
                    self.pos[s] = len(self.live)
                    self.live.append(s)
                self.match[s] = v
        self.area = area

    # --- matches --------------------------------------------------------------------
    def options(self, s):
        p = self.p
        if s >> 1 < p.dag.first_and:            # a primary input's negative phase
            return [p.inv_of[s]]
        opts = list(p.by_signal[s])
        other = self.match.get(s ^ 1)
        if other is not None and not p.is_inv_pair[other]:
            opts.append(p.inv_of[s])
        return opts

    def pick(self, s):
        if self.prefer is not None and s in self.prefer:
            return self.prefer[s]
        opts = self.options(s)
        if self.rng.random() >= self.greedy_fill:
            return opts[self.rng.randrange(len(opts))]
        p, free, live = self.p, self.p.free, self.match

        def est(j):
            return p.cost[j] + self.fill_guess * sum(
                1 for t in p.inputs[j] if t not in free and t not in live)
        return min(opts, key=est)

    def ref(self, s):
        stack = [s]
        while stack:
            s = stack.pop()
            if self._count(s, 1) == 1:
                j = self.pick(s)
                self._set(s, j)
                stack.extend(t for t in self.p.inputs[j] if t not in self.p.free)

    def deref(self, s):
        stack = [s]
        while stack:
            s = stack.pop()
            if self._count(s, -1) == 0:
                j = self.match[s]
                self._unset(s)
                stack.extend(t for t in self.p.inputs[j] if t not in self.p.free)

    def move(self):
        """Apply a random move, recording it in a fresh journal; returns the area
        change, or None when the chosen signal has no other match."""
        s = self.live[self.rng.randrange(len(self.live))]
        old = self.match[s]
        opts = [j for j in self.options(s) if j != old]
        if not opts:
            return None
        new = opts[self.rng.randrange(len(opts))]
        area0 = self.area
        self.journal = []
        self._set(s, new)
        for t in self.p.inputs[new]:
            if t not in self.p.free:
                self.ref(t)
        for t in self.p.inputs[old]:
            if t not in self.p.free:
                self.deref(t)
        return self.area - area0


def anneal(prob, start, time_limit=10.0, seed=0, max_moves=None, warmup=300,
           greedy_fill=0.9, fill_guess=None, accept_end=1e-3, callback=None):
    """Simulated annealing from the cover `start`.  Stops after time_limit seconds, or
    after max_moves moves when given (then the schedule follows the moves, so a run is
    reproducible).  Returns a result dict like dag_cover's solvers.  callback, when
    given, is called at every temperature step (every 64 moves) as
    callback(moves, temperature, area, best_area, accepted) (used by demo.py)."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    if fill_guess is None:
        fill_guess = float(np.median(prob.cost))
    st = _State(prob, start, rng, greedy_fill, fill_guess)
    start_area = st.area
    if not st.live:              # every output is a constant or a primary input
        return {"chosen": dict(st.match), "area": start_area,
                "solve_time": time.perf_counter() - t0, "extract_time": 0.0,
                "start_area": start_area, "moves": 0, "accepted": 0, "t_start": 0.0,
                "t_end": 0.0}
    # warm-up: random moves, each undone, to scale the temperature
    ups = []
    for _ in range(warmup):
        a = st.area
        d = st.move()
        if d is not None:
            st.undo(a)
            if d > 0:
                ups.append(d)
    # an INV's area (the smallest match area when the problem has no INV matches of its
    # own, as tree_problem.TreeProblem)
    inv_area = min([prob.cost[j] for j in prob.inv_of.values()] or [float(prob.cost.min())])
    t_end = inv_area / math.log(1.0 / accept_end)
    t_start = max(float(np.mean(ups)) / math.log(2.0) if ups else 1.0, t_end)
    best, best_area = dict(st.match), st.area
    moves = accepted = 0
    temp = t_start
    begin = time.perf_counter()
    while True:
        if moves % 64 == 0:
            frac = (moves / max_moves if max_moves else
                    (time.perf_counter() - begin) / time_limit)
            if frac >= 1.0:
                break
            temp = t_start * (t_end / t_start) ** frac
            if callback is not None:
                callback(moves, temp, st.area, best_area, accepted)
        a = st.area
        d = st.move()
        moves += 1
        if d is None:
            continue
        if d <= 0 or rng.random() < math.exp(-d / temp):
            accepted += 1
            if st.area < best_area - 1e-9:
                best, best_area = dict(st.match), st.area
        else:
            st.undo(a)
    st.journal = None
    return {"chosen": best, "area": prob.area(best), "solve_time": time.perf_counter() - t0,
            "extract_time": 0.0, "start_area": start_area, "moves": moves,
            "accepted": accepted, "t_start": t_start, "t_end": t_end}


def random_cover(prob, seed):
    """A random cover: every needed signal takes a uniformly random match."""
    return prob.extract(np.random.default_rng(seed).random(prob.n))


def _chain(task):
    prob, start, kwargs = task
    r = anneal(prob, start, **kwargs)
    return {k: r[k] for k in ("chosen", "area", "solve_time", "start_area", "moves", "accepted")}


_POOL = {"pool": None, "size": 0}


def _pool(n):
    """A pool of n worker processes, kept for later calls."""
    if _POOL["pool"] is None or _POOL["size"] < n:
        if _POOL["pool"] is not None:
            _POOL["pool"].shutdown()
        _POOL["pool"], _POOL["size"] = ProcessPoolExecutor(max_workers=n), n
    return _POOL["pool"]


def parallel_anneal(prob, start, chains=4, random_starts=0, time_limit=10.0, seed=0,
                    max_moves=None, parallel=True):
    """`chains` independent annealing chains, the first chains - random_starts from
    `start` and the others from random covers, chain i with seed seed + i; each in a
    worker process (one after another with parallel=False).  Returns the best chain's
    cover, with every chain's start area, final area and moves."""
    t0 = time.perf_counter()
    starts = [start] * (chains - random_starts) + [
        random_cover(prob, seed + 1000 + i) for i in range(random_starts)]
    tasks = [(prob, st, {"time_limit": time_limit, "seed": seed + i, "max_moves": max_moves})
             for i, st in enumerate(starts)]
    if parallel and chains > 1:
        runs = list(_pool(chains).map(_chain, tasks))
    else:
        runs = [_chain(t) for t in tasks]
    best = min(runs, key=lambda r: r["area"])
    return {"chosen": best["chosen"], "area": best["area"],
            "solve_time": time.perf_counter() - t0, "extract_time": 0.0,
            "moves": sum(r["moves"] for r in runs),
            "accepted": sum(r["accepted"] for r in runs),
            "chains": [{"from": "start" if i < chains - random_starts else "random",
                        "start_area": r["start_area"], "area": r["area"], "moves": r["moves"]}
                       for i, r in enumerate(runs)]}
