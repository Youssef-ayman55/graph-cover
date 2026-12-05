"""The gate library as truth tables, and the k-feasible cuts of an AIG (support code for
dag_cover.py; taken unchanged from the earlier abc_map.py, which followed ABC's mapper).

Library: for m = 1..k leaves, every way a library gate (pattern_lib: functions from the
pattern trees, areas, delays) computes a truth table over m leaves, each leaf in either
phase.  A one-leaf BUF (area 0) stands for a wire, for nodes whose logic is redundant.

enumerate_cuts(dag, k, max_cuts): for every AND node of an aig_io.Dag, its k-feasible
cuts with their truth tables.  A cut whose function does not depend on a leaf is shrunk;
dominated cuts are dropped; at most max_cuts cuts, the smallest, are kept per node.
"""

import functools
import itertools
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pattern_lib  # noqa: E402


def _variables(pat, out=None):
    out = set() if out is None else out
    if isinstance(pat, str):
        out.add(pat)
    else:
        for p in pat[1:]:
            _variables(p, out)
    return out


def _evaluate(pat, env, full):
    """Value of a pattern tree, bit-parallel: env maps a variable to an int of bits."""
    if isinstance(pat, str):
        return env[pat]
    if pat[0] == pattern_lib.INV:
        return ~_evaluate(pat[1], env, full) & full
    return _evaluate(pat[1], env, full) & _evaluate(pat[2], env, full)


GATE_VARS = {g: sorted(_variables(pattern_lib.PATTERN_TREE[g])) for g in pattern_lib.PATTERN_LIB}


def gate_value(gate, ins, full):
    """Output of gate for input values ins (ints of bits, in GATE_VARS order)."""
    return _evaluate(pattern_lib.PATTERN_TREE[gate], dict(zip(GATE_VARS[gate], ins)), full)


def _var_masks(m):
    """Truth tables of the m variables over 2^m minterms (minterm bit j = variable j)."""
    return [sum(1 << t for t in range(1 << m) if (t >> j) & 1) for j in range(m)]


class Library:
    """For m = 1..k: truth table over m leaves -> every way a gate computes it.

    Each way is (gate, conns), conns[i] = (leaf position, phase) for gate input i;
    phase 1 means the gate input takes the complement of that leaf.
    """

    def __init__(self, area=None, delay=None):
        self.area = dict(pattern_lib.PATTERN_AREA if area is None else area)
        self.delay = dict(pattern_lib.PATTERN_DELAY if delay is None else delay)
        self.k = max(len(v) for v in GATE_VARS.values())
        self.table = {}
        for m in range(1, self.k + 1):
            full = (1 << (1 << m)) - 1
            masks = _var_masks(m)
            table, seen = {}, set()
            for gate in pattern_lib.PATTERN_LIB:
                if len(GATE_VARS[gate]) != m:
                    continue
                for perm in itertools.permutations(range(m)):
                    for neg in range(1 << m):
                        conns = tuple((perm[i], (neg >> i) & 1) for i in range(m))
                        ins = [masks[leaf] ^ (full if ph else 0) for leaf, ph in conns]
                        tt = gate_value(gate, ins, full)
                        key = (gate, tt, tuple(sorted(conns)))
                        if key in seen:            # same gate, same connections, reordered
                            continue
                        seen.add(key)
                        table.setdefault(tt, []).append((gate, conns))
            self.table[m] = table
        # A cut can have one leaf when the logic is redundant (e.g. a & !(!a & b) = a):
        # the node is then a wire to that leaf.  BUF is that wire, free and never output.
        self.area["BUF"], self.delay["BUF"] = 0, 0
        self.table[1].setdefault(0b10, []).insert(0, ("BUF", ((0, 0),)))




@functools.lru_cache(maxsize=None)
def _expand(tt, positions, m):
    """A truth table over len(positions) leaves, re-expressed over m leaves; leaf i of
    the old cut is leaf positions[i] of the new one."""
    out = 0
    for t in range(1 << m):
        idx = 0
        for i, p in enumerate(positions):
            idx |= ((t >> p) & 1) << i
        if (tt >> idx) & 1:
            out |= 1 << t
    return out


@functools.lru_cache(maxsize=None)
def _shrink(tt, m):
    """Drop the leaves the function does not depend on: (kept leaf positions, new tt)."""
    masks = _var_masks(m)
    keep = []
    for j in range(m):
        hi = (tt & masks[j]) >> (1 << j)
        lo = tt & ~masks[j] & ((1 << (1 << m)) - 1)
        if hi != lo:
            keep.append(j)
    if len(keep) == m:
        return tuple(keep), tt
    new = 0
    for t in range(1 << len(keep)):
        idx = sum(((t >> i) & 1) << p for i, p in enumerate(keep))
        if (tt >> idx) & 1:
            new |= 1 << t
    return tuple(keep), new


def enumerate_cuts(aig, k, max_cuts):
    """cuts[node] = list of (leaves, tt): leaves a sorted tuple of nodes, tt the node's
    function over them (leaf i is variable i).  The first cut is the trivial one."""
    cuts = [None] * len(aig.fanins)
    for v in range(1, aig.first_and):
        cuts[v] = [((v,), 0b10)]
    for v in range(aig.first_and, len(aig.fanins)):
        a, b = aig.fanins[v]
        found = {}
        for la, ta in cuts[a >> 1]:
            for lb, tb in cuts[b >> 1]:
                leaves = tuple(sorted(set(la) | set(lb)))
                m = len(leaves)
                if m > k:
                    continue
                full = (1 << (1 << m)) - 1
                fa = _expand(ta, tuple(leaves.index(x) for x in la), m) ^ (full if a & 1 else 0)
                fb = _expand(tb, tuple(leaves.index(x) for x in lb), m) ^ (full if b & 1 else 0)
                keep, tt = _shrink(fa & fb, m)
                if not keep:                       # constant: never matched
                    continue
                leaves = tuple(leaves[p] for p in keep)
                found.setdefault(leaves, tt)
        # drop dominated cuts (a superset of another cut's leaves)
        sets = sorted(found, key=len)
        kept = []
        for leaves in sets:
            s = set(leaves)
            if not any(set(o) <= s for o in kept):
                kept.append(leaves)
            if len(kept) == max_cuts:
                break
        cuts[v] = [((v,), 0b10)] + [(leaves, found[leaves]) for leaves in kept]
    return cuts


@functools.lru_cache(maxsize=1)
def default_library():
    return Library()

