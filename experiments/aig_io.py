"""Multi-output AND-inverter graphs for the benchmark experiment: reading, simulating,
checking a mapped netlist.

A benchmark (EPFL .aig, ISCAS'85 .bench, ...) is first turned into a binary AIGER file by
ABC (yosys_abc.prepare).  This file reads that AIGER file into a Dag that
library.enumerate_cuts works on: node 0 is constant 0, nodes
1..len(inputs) are the primary inputs, then the AND nodes in topological order; a
literal is 2 * node + complement.

AIGER format: http://fmv.jku.at/aiger (binary "aig M I L O A"; combinational only here).
"""

import random

import pattern_lib
from library import GATE_VARS, gate_value


class Dag:
    """A combinational AIG with several outputs."""

    def __init__(self, input_names, output_names):
        self.inputs = list(input_names)
        self.output_names = list(output_names)
        self.outputs = []                      # one literal per output
        self.fanins = [None] * (1 + len(self.inputs))
        self.names = [None] + self.inputs
        self.arrival = [0] * len(self.fanins)
        self.first_and = 1 + len(self.inputs)
        self._hash = {}

    def add_and(self, a, b):
        """The literal of a & b, folding constants and merging identical nodes."""
        if a > b:
            a, b = b, a
        if a == 0:
            return 0
        if a == 1:
            return b
        if a == b:
            return a
        if a == b ^ 1:
            return 0
        if (a, b) in self._hash:
            return self._hash[(a, b)]
        self.fanins.append((a, b))
        self.names.append(f"n{len(self.fanins) - 1}")
        self.arrival.append(0)
        lit = 2 * (len(self.fanins) - 1)
        self._hash[(a, b)] = lit
        return lit

    def finish(self):
        self.fanout = [0] * len(self.fanins)
        for f in self.fanins[self.first_and:]:
            self.fanout[f[0] >> 1] += 1
            self.fanout[f[1] >> 1] += 1
        for lit in self.outputs:
            self.fanout[lit >> 1] += 1
        return self

    def n_ands(self):
        return len(self.fanins) - self.first_and

    def depth(self):
        level = [0] * len(self.fanins)
        for v in range(self.first_and, len(self.fanins)):
            a, b = self.fanins[v]
            level[v] = 1 + max(level[a >> 1], level[b >> 1])
        return max((level[lit >> 1] for lit in self.outputs), default=0)


def _varint(data, pos):
    x, shift = 0, 0
    while True:
        byte = data[pos]
        pos += 1
        x |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return x, pos
        shift += 7


def read_aiger(path):
    """Read a binary, combinational AIGER file (as written by ABC's write_aiger -s)."""
    with open(path, "rb") as f:
        data = f.read()
    pos = data.index(b"\n") + 1
    head = data[:pos].split()
    if head[0] != b"aig":
        raise ValueError(f"{path}: not a binary AIGER file")
    m, n_in, n_latch, n_out, n_and = (int(x) for x in head[1:6])
    if n_latch:
        raise ValueError(f"{path}: has latches; only combinational circuits are handled")
    outs = []
    for _ in range(n_out):
        end = data.index(b"\n", pos)
        outs.append(int(data[pos:end]))
        pos = end + 1
    ands = []
    for i in range(n_and):
        lhs = 2 * (n_in + i + 1)
        d0, pos = _varint(data, pos)
        d1, pos = _varint(data, pos)
        r0 = lhs - d0
        ands.append((r0, r0 - d1))
    in_names = [f"i{k}" for k in range(n_in)]
    out_names = [f"o{k}" for k in range(n_out)]
    for line in data[pos:].split(b"\n"):
        if line.startswith(b"c") or not line:
            if line.startswith(b"c"):
                break
            continue
        kind, rest = line[:1], line[1:].decode(errors="replace")
        idx, _, name = rest.partition(" ")
        if kind == b"i" and idx.isdigit():
            in_names[int(idx)] = name
        elif kind == b"o" and idx.isdigit():
            out_names[int(idx)] = name
    dag = Dag(in_names, out_names)
    # AIGER numbers the ANDs densely; rebuild through add_and so that constants are
    # folded and the numbering stays topological.
    lit_of = list(range(2 * (n_in + 1)))
    lit_of += [None] * (2 * n_and)
    for i, (a, b) in enumerate(ands):
        lhs = 2 * (n_in + i + 1)
        new = dag.add_and(lit_of[a], lit_of[b])
        lit_of[lhs], lit_of[lhs + 1] = new, new ^ 1
    dag.outputs = [lit_of[o] for o in outs]
    return dag.finish()


# ---------------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------------

def input_patterns(dag, n_random=2048, seed=1):
    """Values per input name: all patterns up to 14 inputs, else n_random random ones."""
    k = len(dag.inputs)
    if k <= 14:
        width = 1 << k
        vals = {x: sum(1 << t for t in range(width) if (t >> i) & 1)
                for i, x in enumerate(dag.inputs)}
        return width, vals
    rng = random.Random(seed)
    return n_random, {x: rng.getrandbits(n_random) for x in dag.inputs}


def simulate(dag, values, width):
    """Value of every output (list, in output order)."""
    full = (1 << width) - 1
    val = [0] * len(dag.fanins)
    for i, x in enumerate(dag.inputs):
        val[i + 1] = values[x]

    def lit(l):
        v = val[l >> 1]
        return v ^ full if l & 1 else v
    for v in range(dag.first_and, len(dag.fanins)):
        a, b = dag.fanins[v]
        val[v] = lit(a) & lit(b)
    return [lit(o) for o in dag.outputs]


def evaluate_netlist(dag, gates, outputs):
    """Check a mapped netlist against the Dag.

    gates: [(gate, output signal, [input signals])] in topological order; outputs: one
    entry per Dag output, either a signal name or the constant 0 / 1.  Input signals are
    the Dag's input names.  Returns (same function, area, delay), with area and delay
    from pattern_lib and every input arriving at 0.
    """
    width, values = input_patterns(dag)
    full = (1 << width) - 1
    want = simulate(dag, values, width)
    val = dict(values)
    arr = {x: 0 for x in dag.inputs}
    area = 0
    for gate, out, ins in gates:
        val[out] = gate_value(gate, [val[s] for s in ins], full)
        arr[out] = max(arr[s] for s in ins) + pattern_lib.PATTERN_DELAY[gate]
        area += pattern_lib.PATTERN_AREA[gate]
    ok, delay = True, 0
    for o, w in zip(outputs, want):
        if o in (0, 1):
            got = full if o else 0
        else:
            got = val[o]
            delay = max(delay, arr[o])
        ok = ok and got == w
    return ok, area, delay


# ---------------------------------------------------------------------------------
# Writing (used by the tests), and netlists as Dags
# ---------------------------------------------------------------------------------

def _put_varint(x, out):
    while x >= 0x80:
        out.append((x & 0x7F) | 0x80)
        x >>= 7
    out.append(x)


def write_aiger(dag, path):
    """Write a Dag as binary AIGER with a symbol table (the inverse of read_aiger)."""
    n_in, n_and = len(dag.inputs), dag.n_ands()
    m = n_in + n_and
    out = bytearray(f"aig {m} {n_in} 0 {len(dag.outputs)} {n_and}\n".encode())
    for lit in dag.outputs:
        out += f"{lit}\n".encode()
    for v in range(dag.first_and, len(dag.fanins)):
        a, b = dag.fanins[v]
        hi, lo = max(a, b), min(a, b)
        _put_varint(2 * v - hi, out)
        _put_varint(hi - lo, out)
    for i, x in enumerate(dag.inputs):
        out += f"i{i} {x}\n".encode()
    for i, x in enumerate(dag.output_names):
        out += f"o{i} {x}\n".encode()
    out += b"c\nwritten by aig_io.py\n"
    with open(path, "wb") as f:
        f.write(out)


def dag_from_netlist(input_names, output_names, gates, outputs):
    """A mapped netlist (as abc_bench.map_circuit returns it) as a Dag: each gate is
    decomposed into its pattern (pattern_lib.PATTERN_TREE) with structural hashing.

    Returns (dag, cover).  cover lists (gate, output literal, input literals) for every
    gate, in the netlist's (topological) order, so the netlist is one cover of the Dag:
    dag_cover.DagProblem(dag, extra=cover) has a match for every gate, and
    DagProblem.cover_of(cover) turns it into a cover that the solvers can start from.
    outputs: one entry per output, a signal name or the constant 0 / 1."""
    dag = Dag(input_names, output_names)
    lit = {x: 2 * (i + 1) for i, x in enumerate(dag.inputs)}

    def build(pat, env):
        if isinstance(pat, str):
            return env[pat]
        if pat[0] == pattern_lib.INV:
            return build(pat[1], env) ^ 1
        return dag.add_and(build(pat[1], env), build(pat[2], env))
    cover = []
    for gate, out, ins in gates:
        in_lits = tuple(lit[s] for s in ins)
        lit[out] = build(pattern_lib.PATTERN_TREE[gate], dict(zip(GATE_VARS[gate], in_lits)))
        cover.append((gate, lit[out], in_lits))
    dag.outputs = [o if o in (0, 1) else lit[o] for o in outputs]
    return dag.finish(), cover
