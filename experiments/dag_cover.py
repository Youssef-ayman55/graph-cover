"""CMSA for area-mode DAG covering: continuous solvers first, then exact search in a
small region, started from Yosys's netlist.

On a tree, covering is an exact cover and the DP is optimal.  On a DAG (real circuits:
shared logic, several outputs) a node may be covered more than once and minimum-area
covering is NP-hard.  The problem is stated over the same kind of matches ABC's mapper
uses (library.py: 5-input cuts, Boolean matching of every library gate in both phases):

    variables   x_j in {0,1}   match j is used (a gate at signal (node, phase), whose
                               inputs are the cut's leaves in given phases);
                z_s in [0,1]   signal s (a node in one phase) is available
    minimise    sum_j area_j x_j
    subject to  z_s <= sum of x_j over the matches that produce s
                x_j <= z_s     for every input signal s of match j
                x_INV(v,p) <= sum of the non-INV matches of (v, 1-p)
                z_s >= 1       for every primary output s

A primary input is free in its positive phase; its negative phase needs an INV.  The
INV row stops two phases of a node from being made from each other.  With tight=True
(the default) two more kinds of rows tighten the relaxation without losing any
area-optimal cover: at most one gate per node over both phases (a second gate is never
cheaper than an INV from the first), and an input is needed by the sum of the node's
matches that read it, not by each one alone.  Any 0/1 solution is a netlist (follow the
outputs).  The idea is the binate-covering form of DAG covering (R. Rudell, "Logic
Synthesis for VLSI Design," PhD thesis, UC Berkeley, 1989), written here as linear rows
with signal variables; DagProblem.__init__ explains each row and what is not Rudell's.
Everything is written as G w >= b with w = (x, z) in [0,1].

Continuous solvers (the "construct" step of CMSA), each followed by extraction:
  * adam, lbfgsb: augmented Lagrangian.  With costs scaled so the greedy cover costs 1,
    minimise
        L(w, lam) = c'.x + sum_r  [ max(0, lam_r + rho g_r)^2 - lam_r^2 ] / (2 rho)
                    + l2 sum_j x_j^2 (1 - x_j)^2,         g = b - G w  (violation)
    and every `every` Adam steps (or after each inner L-BFGS-B run) update
    lam <- max(0, lam + rho g).  J. Nocedal and S. J. Wright, Numerical Optimization,
    2nd ed., ch. 17, 2006.
  * lp: the LP relaxation itself, solved exactly by HiGHS (scipy.optimize.linprog).
  * greedy: no solver, the extraction below with every x_j = 0 (cheapest match first).

Extraction: start from the outputs; for each needed signal take the match with the
largest x_j (ties: smaller area), then the signals it needs; with an rng, randomized
rounding instead.  Every signal has a match, so this always gives a valid netlist.

cmsa(): Construct, Merge, Solve & Adapt (C. Blum, P. Pinacho, M. Lopez-Ibanez and J. A.
Lozano, Computers & Operations Research 65, 2016), one merge-and-solve round: the
incumbents (greedy, the start covers such as Yosys's netlist, and the continuous
solutions with randomized roundings) are sorted by area; for each merge size m the ILP
restricted to the matches of the m best incumbents (plus every INV) is solved by HiGHS;
these restricted ILPs run in parallel, one worker process each, and the best result is
kept.  (SciPy's HiGHS releases the GIL, so threads also run in parallel, but HiGHS
instances solving at the same time in one process share HiGHS's global scheduler, and
in our runs this once hung for over 20 minutes on c880; separate processes avoid it.)  Every restricted ILP contains the best incumbent, so the result is
never worse than any incumbent, in particular never worse than the start.
"""

import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, linprog, minimize, milp

import library


class DagProblem:
    """The matches and the constraint matrix of one Dag (aig_io.Dag)."""

    def __init__(self, dag, k=5, max_cuts=24, lib=None, tight=True, extra=None):
        """extra: gates that must be matches even if their cut was not enumerated, as
        (gate, output literal, input literals), e.g. a netlist's cover from
        aig_io.dag_from_netlist, so that the netlist is a feasible point (cover_of)."""
        t0 = time.perf_counter()
        self.dag = dag
        lib = lib or library.default_library()
        cuts = library.enumerate_cuts(dag, k, max_cuts)
        n_in = len(dag.inputs)
        self.free = {2 * i for i in range(1, n_in + 1)}           # inputs, positive phase
        target, gate, cost, inputs = [], [], [], []
        by_signal = {}                                             # signal -> non-INV matches
        inv_of = {}
        extra_at = {}
        for g, s, ins in extra or ():
            if g != "INV" and s >> 1 >= dag.first_and:
                extra_at.setdefault(s, []).append((g, tuple(ins)))

        def add(s, g, ins):
            target.append(s)
            gate.append(g)
            cost.append(lib.area[g])
            inputs.append(ins)
            return len(target) - 1

        for i in range(1, n_in + 1):
            inv_of[2 * i + 1] = add(2 * i + 1, "INV", (2 * i,))
        for v in range(dag.first_and, len(dag.fanins)):
            for p in (0, 1):
                s = 2 * v + p
                seen = set()
                own = []
                for leaves, tt in cuts[v][1:]:
                    m = len(leaves)
                    if m > lib.k:
                        continue
                    want = tt ^ ((1 << (1 << m)) - 1) if p else tt
                    for g, conns in lib.table[m].get(want, ()):
                        ins = tuple(2 * leaves[i] + ph for i, ph in conns)
                        key = (g, tuple(sorted(ins)))
                        if key not in seen:
                            seen.add(key)
                            own.append(add(s, g, ins))
                for g, ins in extra_at.get(s, ()):
                    key = (g, tuple(sorted(ins)))
                    if key not in seen:
                        seen.add(key)
                        own.append(add(s, g, ins))
                by_signal[s] = own
            for p in (0, 1):
                inv_of[2 * v + p] = add(2 * v + p, "INV", (2 * v + 1 - p,))
        self.target, self.gate, self.inputs = target, gate, inputs
        self.cost = np.array(cost, dtype=float)
        self.by_signal, self.inv_of = by_signal, inv_of
        # an INV that makes one phase of an AND node from its other phase (a primary
        # input's INV reads the free positive phase, so it is not one of these)
        self.is_inv_pair = np.array([g == "INV" and inputs[j][0] >> 1 == target[j] >> 1
                                     and target[j] >> 1 >= dag.first_and
                                     for j, g in enumerate(gate)])
        self.n_x = len(target)
        signals = sorted(set(target))
        self.z_of = {s: self.n_x + i for i, s in enumerate(signals)}
        self.n = self.n_x + len(signals)
        self.outputs = list(dag.outputs)

        # ---- The 0/1 program ----------------------------------------------------------
        # Signals.  s = 2v + p is node v of the Dag in phase p (p = 1: complemented), as
        # in AIGER literals.  A primary input's positive phase is free (self.free); every
        # other signal must be made by a gate.
        #
        # Matches.  Match j makes signal target[j] with gate[j] (area cost[j]) from the
        # signals inputs[j].  They come from three places: for each AND node v, phase p
        # and 5-input cut of v, every library gate whose function, under some order and
        # phases of its pins, equals the cut's function (complemented for p = 1); the
        # `extra` gates (Yosys's own gates, so its netlist is a feasible point); and,
        # for every signal, an INV that reads the other phase of the same node.  A
        # match reads only cut leaves, which lie below its node, so apart from the INVs
        # no set of matches can form a cycle.
        #
        # Variables.  w = (x, z):
        #     x_j in {0, 1}   match j is used (integer in the ILP)
        #     z_s in [0, 1]   signal s is available (continuous: the rows below
        #                     force it to 0 or 1 wherever it matters)
        # Objective.  minimise sum_j cost_j x_j: the area.  Delay is not in the program.
        #
        # Rows (each one is a row of G w >= b, built below with the same numbers):
        #  (1) producer      z_s <= sum of x_j over the matches that make s (its INV
        #                    included): a signal is available only if a used match
        #                    makes it.
        #  (2) input         x_j <= z_s for each input s of match j that is not free: a
        #                    used match needs its inputs.  With tight=True this row is
        #                    kept only for BUFs and the inputs' INVs; (5) replaces it for
        #                    the gates at AND nodes.
        #  (3) INV           x_INV(v,p) <= sum of x_j over the non-INV matches of (v, 1-p):
        #                    an INV reads a real gate.  (2) would only ask for z of the
        #                    other phase, which that phase's INV can supply, so the two
        #                    INVs of a node could "make" each other from nothing.
        #  (4) one gate      sum of x_j over the non-BUF, non-INV matches of v, both phases
        #      (tight)       together, <= 1.  This loses no area-optimal cover: if a cover
        #                    has gates at both phases of v, replacing one by an INV of the
        #                    other costs 2 (INV, the cheapest gate) instead of at least 3,
        #                    and only frees the replaced gate's inputs.  It can cost
        #                    delay (one more level), which the program does not see.
        #  (5) shared input  z_s >= sum of x_j over the gates at v that read s, for each
        #      (tight)       node v and signal s.  By (4) at most one of those x_j is 1, so
        #                    on 0/1 points this says the same as (2); in the relaxation it
        #                    is stronger (several fractional matches of one node reading s
        #                    need z_s >= their sum, not only >= the largest).
        #  (6) output        z_s >= 1 for each primary output s (not a constant or free).
        #
        # Any 0/1 point is a netlist: from each output take a used match that makes it
        # ((1), (6)), then a used match for each of its inputs ((2), (5)), and so on; (3)
        # stops the INV loops, and every other match goes down the Dag, so this ends.
        # Without (4) and (5) the LP can make each phase of a node half a gate, each half
        # feeding the other phase through an INV, so the gates' inputs are needed only at
        # 1/2 and the bound decays level by level (the comment at the rows says the same).
        #
        # Where it comes from: R. Rudell's thesis (1989) states DAG covering as binate
        # covering, with one variable per match, clauses saying what must be made, and
        # clauses saying a used match implies a used producer of each of its inputs.
        # Here the same idea is written as linear rows with a variable z_s per signal
        # in between (one row per producer set and one per input, instead of one clause
        # per match and input), over ABC-style matches (cuts, Boolean matching, both
        # phases).  Rows (3) to (5), the two phases and the extra matches are this
        # code's, not Rudell's.
        rows, cols, vals, b = [], [], [], []

        def row(entries, rhs):
            r = len(b)
            for col, val in entries:
                rows.append(r)
                cols.append(col)
                vals.append(val)
            b.append(rhs)

        avail = {s: list(by_signal.get(s, ())) + [inv_of[s]] for s in signals}
        for s in signals:                                   # (1) z_s <= sum of producers
            row([(j, 1.0) for j in avail[s]] + [(self.z_of[s], -1.0)], 0.0)
        for j in range(self.n_x):
            if self.is_inv_pair[j]:                         # (3) INV from the other phase
                other = inputs[j][0]
                row([(i, 1.0) for i in by_signal[other]] + [(j, -1.0)], 0.0)
            elif not tight or gate[j] == "BUF" or target[j] >> 1 < dag.first_and:
                for s in set(inputs[j]):
                    if s not in self.free:                  # (2) x_j <= z_s
                        row([(self.z_of[s], 1.0), (j, -1.0)], 0.0)
        if tight:
            # At most one gate per node, over both phases (BUF wires excepted): a second
            # gate is never cheaper than an INV from the first, so no area-optimal cover
            # is lost.  Then an input is needed by the sum of the node's matches that
            # read it.  Without these rows the LP makes each phase half a gate, each
            # half feeding the other phase through an INV, so every gate's inputs are
            # needed only at 1/2, and the bound decays level by level.
            for v in range(dag.first_and, len(dag.fanins)):
                gates_at = [j for p in (0, 1) for j in by_signal[2 * v + p] if gate[j] != "BUF"]
                row([(j, -1.0) for j in gates_at], -1.0)            # (4) one gate
                readers = {}
                for j in gates_at:
                    for s in set(inputs[j]):
                        if s not in self.free:
                            readers.setdefault(s, []).append(j)
                for s, js in readers.items():
                    row([(self.z_of[s], 1.0)] + [(j, -1.0) for j in js], 0.0)  # (5)
        for lit in set(self.outputs):
            if lit > 1 and lit not in self.free:            # (6) outputs must be made
                row([(self.z_of[lit], 1.0)], 1.0)
        self.G = sp.csr_matrix((vals, (rows, cols)), shape=(len(b), self.n))
        self.Gt = self.G.T.tocsr()
        self.b = np.array(b)
        self.build_time = time.perf_counter() - t0

    # --- extraction -----------------------------------------------------------------
    def extract(self, x, rng=None, eps=1e-3, temperature=1.0):
        """Follow the outputs, taking the match with the largest x (ties: less area).

        With rng (a numpy Generator) the choice is randomized rounding instead: each
        needed signal takes match j with probability proportional to
        (x_j + eps)^(1/temperature) among its options (sampled with Gumbel noise)."""
        x = np.asarray(x)[: self.n_x]
        if rng is None:
            def key(i):
                return (x[i], -self.cost[i])
        else:
            def key(i):
                return (np.log(x[i] + eps) / temperature
                        - np.log(-np.log(rng.uniform(1e-12, 1.0))))
        chosen, gate_only = {}, set()
        stack = [lit for lit in self.outputs if lit > 1 and lit not in self.free]
        while stack:
            s = stack.pop()
            if s in chosen:
                continue
            opts = list(self.by_signal.get(s, ()))
            other = s ^ 1
            inv = self.inv_of[s]
            pi = s >> 1 < self.dag.first_and
            if pi or (s not in gate_only and not (other in chosen and self.is_inv_pair[chosen[other]])):
                opts.append(inv)
            j = max(opts, key=key)
            chosen[s] = j
            if self.is_inv_pair[j]:
                gate_only.add(other)
                if other not in chosen:
                    stack.append(other)
            else:
                stack.extend(t for t in self.inputs[j] if t not in self.free and t not in chosen)
        return chosen

    def netlist(self, chosen):
        """(gates in topological order, outputs) from extract(); see aig_io.evaluate_netlist."""
        dag = self.dag

        def name(s):
            if s in self.free:
                return dag.inputs[(s >> 1) - 1]
            return f"s{s}"
        alias = {}
        order = sorted(chosen, key=lambda s: (s >> 1, bool(self.is_inv_pair[chosen[s]])))
        gates = []
        for s in order:
            j = chosen[s]
            ins = [alias.get(name(t), name(t)) for t in self.inputs[j]]
            if self.gate[j] == "BUF":
                alias[name(s)] = ins[0]
            else:
                gates.append((self.gate[j], name(s), ins))
        outs = [lit if lit <= 1 else alias.get(name(lit), name(lit)) for lit in self.outputs]
        return gates, outs

    def area(self, chosen):
        return float(sum(self.cost[j] for j in chosen.values()))

    def cover_of(self, cover):
        """A netlist's cover ({signal: match}, like extract()) from the (gate, output
        literal, input literals) list of aig_io.dag_from_netlist; the problem must have
        been built with extra=cover.  Two changes keep it feasible for the tight rows,
        neither adding area: a second gate at a node (the other phase already has one)
        becomes an INV from that gate, and a gate whose output folded into a primary
        input's negative phase becomes that input's INV.  The first change can leave a
        gate that nothing reads (Yosys made the complement with its own gate and then an
        INV of it), so only what the outputs need is kept."""
        chosen = {}
        for g, s, ins in cover:
            if s in chosen or s in self.free or s <= 1:
                continue
            other = chosen.get(s ^ 1)
            if (g == "INV" or s >> 1 < self.dag.first_and
                    or (other is not None and self.gate[other] != "INV")):
                chosen[s] = self.inv_of[s]
                continue
            want = sorted(ins)
            match = [j for j in self.by_signal[s]
                     if self.gate[j] == g and sorted(self.inputs[j]) == want]
            if not match:
                raise ValueError(f"no match for {g} at signal {s}")
            chosen[s] = match[0]
        live, stack = {}, [lit for lit in self.outputs if lit > 1 and lit not in self.free]
        while stack:
            s = stack.pop()
            if s not in live:
                live[s] = chosen[s]
                stack.extend(t for t in self.inputs[chosen[s]] if t not in self.free)
        return live

    def point(self, chosen):
        """The 0/1 vector w of a cover (x_j = 1 for its matches, z_s = 1 for its signals)."""
        w = np.zeros(self.n)
        for s, j in chosen.items():
            w[j] = 1.0
            w[self.z_of[s]] = 1.0
        return w


# ---------------------------------------------------------------------------------
# Continuous solvers
# ---------------------------------------------------------------------------------

def _lagrangian(prob, w, lam, rho, l2, c):
    t = np.maximum(0.0, lam + rho * (prob.b - prob.G @ w))
    x = w[: prob.n_x]
    f = float(c @ x + (t @ t - lam @ lam) / (2 * rho) + l2 * np.sum(x * x * (1 - x) ** 2))
    g = -(prob.Gt @ t)
    g[: prob.n_x] += c + 2 * l2 * x * (1 - x) * (1 - 2 * x)
    return f, g


def _scaled_cost(prob):
    """Areas scaled so that the greedy cover costs 1."""
    return prob.cost / max(prob.area(prob.extract(np.zeros(prob.n))), 1.0)


def _max_violation(prob, w):
    return float(np.max(prob.b - prob.G @ w, initial=0.0))


def _result(prob, w, solve_time, **info):
    t0 = time.perf_counter()
    chosen = prob.extract(w)
    extract_time = time.perf_counter() - t0
    return dict(info, w=w, chosen=chosen, area=prob.area(chosen), solve_time=solve_time,
                extract_time=extract_time, max_violation=_max_violation(prob, w),
                integral=bool(np.all((w[: prob.n_x] < 1e-3) | (w[: prob.n_x] > 1 - 1e-3))))


def adam(prob, budget=2000, rho=10.0, every=50, l2=1.0, ramp=200, lr=0.05, beta1=0.9,
         beta2=0.999, eps=1e-8, seed=0, ftol=1e-6, viol_tol=0.02, callback=None):
    """Projected Adam on the augmented Lagrangian, multipliers updated every `every`
    steps; converged when, at an update after the ramp, no row is violated by more than
    viol_tol and the scaled cost c'.x changed by less than ftol relative.  callback, when
    given, is called after every step as callback(it, w, w_before) (used by demo.py)."""
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()
    c = _scaled_cost(prob)
    w = rng.uniform(0.0, 0.5, prob.n)
    m = np.zeros_like(w)
    v = np.zeros_like(w)
    lam = np.zeros(len(prob.b))
    cost_old, it, converged = None, 0, False
    for it in range(1, budget + 1):
        l2_now = l2 * min(1.0, it / ramp) if ramp else l2
        _, g = _lagrangian(prob, w, lam, rho, l2_now, c)
        m = beta1 * m + (1 - beta1) * g
        v = beta2 * v + (1 - beta2) * g * g
        w_before = w
        w = np.clip(w - lr * (m / (1 - beta1 ** it)) / (np.sqrt(v / (1 - beta2 ** it)) + eps),
                    0.0, 1.0)
        if callback is not None:
            callback(it, w, w_before)
        if it % every == 0:
            lam = np.maximum(0.0, lam + rho * (prob.b - prob.G @ w))
            cost = float(c @ w[: prob.n_x])
            if (it >= ramp and cost_old is not None and _max_violation(prob, w) <= viol_tol
                    and abs(cost - cost_old) <= ftol * max(abs(cost), 1.0) * every):
                converged = True
                break
            cost_old = cost
    return _result(prob, w, time.perf_counter() - t0, stopped_at=it, converged=converged)


def lbfgsb(prob, budget=2000, rho=10.0, inner=100, l2=1.0, seed=0,
           ftol=2.220446049250313e-09, gtol=1e-5, viol_tol=0.02):
    """SciPy L-BFGS-B on the augmented Lagrangian: inner runs of at most `inner`
    iterations (`budget` in all) with a multiplier update after each; converged when an
    inner run converges with no row violated by more than viol_tol."""
    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()
    c = _scaled_cost(prob)
    w = rng.uniform(0.0, 0.5, prob.n)
    bounds = Bounds(np.zeros(prob.n), np.ones(prob.n))
    lam = np.zeros(len(prob.b))
    used, converged = 0, False
    while used < budget:
        res = minimize(lambda u: _lagrangian(prob, u, lam, rho, l2, c), w, jac=True,
                       method="L-BFGS-B", bounds=bounds,
                       options={"maxiter": min(inner, budget - used), "ftol": ftol, "gtol": gtol})
        if res.status not in (0, 1):
            raise RuntimeError(f"L-BFGS-B failed: {res.message}")
        used += max(int(res.nit), 1)
        w = res.x
        if res.status == 0 and _max_violation(prob, w) <= viol_tol:
            converged = True
            break
        lam = np.maximum(0.0, lam + rho * (prob.b - prob.G @ w))
    return _result(prob, w, time.perf_counter() - t0, stopped_at=used, converged=converged)


def lp(prob, time_limit=600.0, seed=0, **_):
    """The LP relaxation (0 <= w <= 1), solved exactly by HiGHS.  Deterministic: seed is
    ignored.  'bound' is the LP optimum, a lower bound on the area of any cover."""
    t0 = time.perf_counter()
    c = np.concatenate([prob.cost, np.zeros(prob.n - prob.n_x)])
    res = linprog(c, A_ub=-prob.G, b_ub=-prob.b, bounds=(0, 1), method="highs",
                  options={"time_limit": time_limit})
    if res.x is None:
        raise RuntimeError(f"LP failed: {res.message}")
    return _result(prob, np.clip(res.x, 0.0, 1.0), time.perf_counter() - t0,
                   converged=res.status == 0, bound=float(res.fun))


def greedy(prob):
    return _result(prob, np.zeros(prob.n), 0.0)


SOLVERS = {"adam": adam, "lbfgsb": lbfgsb, "lp": lp}


# ---------------------------------------------------------------------------------
# The restricted ILP and CMSA
# ---------------------------------------------------------------------------------

def _milp_task(task):
    """One restricted ILP, in a form a worker process can take: (c, G, b, ub,
    integrality, time_limit) -> (x or None, status, message, bound, seconds)."""
    c, G, b, ub, integrality, time_limit = task
    t0 = time.perf_counter()
    res = milp(c, constraints=LinearConstraint(G, lb=b, ub=np.inf),
               integrality=integrality, bounds=Bounds(0, ub),
               options={"time_limit": time_limit, "disp": False})
    return (res.x, res.status, res.message, getattr(res, "mip_dual_bound", None),
            time.perf_counter() - t0)


def _ilp_task(prob, time_limit, keep):
    c = np.concatenate([prob.cost, np.zeros(prob.n - prob.n_x)])
    integrality = np.concatenate([np.ones(prob.n_x), np.zeros(prob.n - prob.n_x)])
    ub = np.ones(prob.n)
    if keep is not None:
        ub[: prob.n_x][~np.asarray(keep)] = 0.0
    return c, prob.G, prob.b, ub, integrality, time_limit


def _ilp_result(prob, out):
    x, status, message, bound, solve_time = out
    if x is None:
        return {"chosen": None, "area": None, "solve_time": solve_time, "extract_time": 0.0,
                "status": message, "optimal": False, "bound": bound}
    return _result(prob, np.round(x), solve_time, status=message, optimal=status == 0,
                   bound=bound)


def ilp(prob, time_limit=60.0, keep=None):
    """The 0/1 program with HiGHS, restricted to the matches in `keep` (a boolean mask;
    the others are fixed to 0).  'bound' is HiGHS's proven lower bound for the
    restriction; 'optimal' means it proved the restricted optimum."""
    return _ilp_result(prob, _milp_task(_ilp_task(prob, time_limit, keep)))


_POOL = {"pool": None, "size": 0}


def _pool(n):
    """A pool of n worker processes, kept for later calls (starting Python with NumPy
    and SciPy takes about a second on Windows)."""
    if _POOL["pool"] is None or _POOL["size"] < n:
        if _POOL["pool"] is not None:
            _POOL["pool"].shutdown()
        _POOL["pool"], _POOL["size"] = ProcessPoolExecutor(max_workers=n), n
    return _POOL["pool"]


def _mask(prob, covers):
    """The matches used by any of the covers, plus every INV (so the restricted ILP can
    always turn a second gate at a node into an INV and stays feasible)."""
    keep = np.array([g == "INV" for g in prob.gate])
    for chosen in covers:
        keep[list(chosen.values())] = True
    return keep


def incumbents(prob, solvers=("adam", "lbfgsb"), seeds=(0, 1, 2), roundings=10,
               budget=2000, rng_seed=0, temperature=0.25):
    """The construct step: each solver from each seed (lp once, being deterministic),
    each solution extracted deterministically and by `roundings` randomized roundings
    (probability proportional to x^(1/temperature); lp gets roundings * len(seeds) so
    every solver contributes as many covers).  Returns (covers, runs, seconds)."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(rng_seed)
    covers, runs = [], []
    for name in solvers:
        for seed in (seeds[:1] if name == "lp" else seeds):
            r = SOLVERS[name](prob, budget=budget, seed=seed)
            r["solver"] = name
            runs.append(r)
            n = roundings * (len(seeds) if name == "lp" else 1)
            covers.append(r["chosen"])
            covers += [prob.extract(r["w"], rng=rng, temperature=temperature) for _ in range(n)]
    return covers, runs, time.perf_counter() - t0


def cmsa(prob, solvers=("adam", "lbfgsb"), start=(), seeds=(0, 1, 2), roundings=10,
         budget=2000, time_limit=10.0, merges=(3, 5, 8, 13), parallel=True):
    """One round of CMSA (see the module docstring).

    solvers: the continuous solvers of the construct step (any of SOLVERS; () for none:
        then the incumbents are greedy and the start covers only).
    start: covers to begin from (e.g. Yosys's netlist, DagProblem.cover_of).
    merges: one restricted ILP per merge size m, over the m best incumbents; sizes that
        give the same set of matches are solved once.
    parallel: run the restricted ILPs in worker processes (else one after another).
    Returns a result dict like the solvers, with the stages' areas and times."""
    t0 = time.perf_counter()
    covers, runs, cont_s = incumbents(prob, solvers, seeds, roundings, budget) if solvers \
        else ([], [], 0.0)
    covers = [greedy(prob)["chosen"]] + list(start) + covers
    areas = [prob.area(c) for c in covers]
    order = [int(i) for i in np.argsort(areas, kind="stable")]
    masks = []
    for m in merges:
        keep = _mask(prob, [covers[i] for i in order[:m]])
        if not any(np.array_equal(keep, k) for _, k in masks):
            masks.append((m, keep))
    t1 = time.perf_counter()
    if parallel and len(masks) > 1:
        outs = list(_pool(len(masks)).map(_milp_task,
                                          [_ilp_task(prob, time_limit, k) for _, k in masks]))
        subs = [_ilp_result(prob, out) for out in outs]
    else:
        subs = [ilp(prob, time_limit, k) for _, k in masks]
    sub_s = time.perf_counter() - t1
    best = covers[order[0]]
    for r in subs:
        if r["chosen"] is not None and r["area"] < prob.area(best):
            best = r["chosen"]
    return {"chosen": best, "area": prob.area(best), "solve_time": time.perf_counter() - t0,
            "extract_time": 0.0, "continuous_s": cont_s, "sub_ilp_s": sub_s,
            "continuous_best": min((r["area"] for r in runs), default=None),
            "incumbent_best": min(areas), "start_best": min((prob.area(c) for c in start),
                                                            default=None),
            "n_incumbents": len(covers), "matches": prob.n_x,
            "subs": [{"merge": m, "kept": int(k.sum()), "area": r["area"],
                      "optimal": bool(r.get("optimal")), "seconds": round(r["solve_time"], 2)}
                     for (m, k), r in zip(masks, subs)]}
