"""Yosys's ABC on benchmark circuits (support code for run_cmsa.py), merged from the
earlier real_abc.py and abc_bench.py.

    prepare(src, dst)       ABC reads src (.aig, .bench, ...), strashes it and writes a
                            binary AIGER file that aig_io.read_aiger reads (the
                            reference the netlists are simulated against).
    map_yosys(src)          ABC maps src with Yosys's default `abc` script for a cell
                            library (YOSYS) and returns the netlist and ABC's time;
                            script=YOSYS_AREA for the area-oriented version.

The library is pattern_lib as a genlib file (gate functions from the pattern trees, areas,
delays; no fanout delay).  YOSYS is logic optimisation (fraig, scorr, dc2) and then the
&nf mapper on &dch's structural choices.  ABC runs under WSL on Windows
(`wsl -e yosys-abc`), or directly where yosys-abc is on the PATH.  ABC's own time is read
from its `time` command, so it leaves out starting ABC (and WSL) and file I/O.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pattern_lib  # noqa: E402
from library import GATE_VARS  # noqa: E402

YOSYS = ("strash; &get -n; &fraig -x; &put; scorr; dc2; dretime; strash; "
         "&get -n; &dch -f; &nf; &put")
# The same script mapped for area.  &nf with no options keeps ABC's best delay and recovers
# area only under it; -R 1000 lets the delay grow by up to 1000% over the best, so the
# area recovery is in effect unconstrained.  (On the 20 circuits, &nf -D 1000000 gave
# exactly the default netlists and &nf -R 1000 -a exactly the -R 1000 ones.)
YOSYS_AREA = YOSYS.replace("&nf", "&nf -R 1000")


class AbcError(RuntimeError):
    pass


def _genlib_expr(pat):
    if isinstance(pat, str):
        return pat
    if pat[0] == pattern_lib.INV:
        return "!(" + _genlib_expr(pat[1]) + ")"
    return "(" + _genlib_expr(pat[1]) + "*" + _genlib_expr(pat[2]) + ")"


def genlib_text():
    lines = []
    for g in pattern_lib.PATTERN_LIB:
        d = pattern_lib.PATTERN_DELAY[g]
        lines.append(f"GATE {g} {pattern_lib.PATTERN_AREA[g]} Y={_genlib_expr(pattern_lib.PATTERN_TREE[g])};")
        lines.append(f"  PIN * UNKNOWN 1 999 {d} 0 {d} 0")
    # &nf crashes without a buffer gate in the library (seen with Yosys 0.52's ABC), so
    # add one too large ever to be chosen, and the constants, as Yosys's own genlib does.
    lines += ["GATE BUF 1000000 Y=a;", "  PIN * NONINV 1 999 1 0 1 0",
              "GATE ZERO 0 Y=CONST0;", "GATE ONE 0 Y=CONST1;"]
    return "\n".join(lines) + "\n"


def _command():
    if shutil.which("yosys-abc"):
        return ["yosys-abc"], lambda p: p
    if os.name == "nt" and shutil.which("wsl"):
        def to_wsl(p):
            p = os.path.abspath(p).replace("\\", "/")
            return f"/mnt/{p[0].lower()}{p[2:]}"
        return ["wsl", "-e", "yosys-abc"], to_wsl
    raise AbcError("yosys-abc not found (install Yosys, or under Windows install it in WSL)")


def available():
    try:
        cmd, _ = _command()
        subprocess.run(cmd + ["-c", "quit"], capture_output=True, timeout=60, check=True)
        return True
    except (AbcError, OSError, subprocess.SubprocessError):
        return False


_ELAPSE = re.compile(r"elapse:\s*([0-9.]+)")


def _run(script, timeout):
    cmd, _ = _command()
    p = subprocess.run(cmd + ["-c", script], capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise AbcError(f"ABC failed: {(p.stdout + p.stderr).strip()[-600:]}")
    times = [float(t) for t in _ELAPSE.findall(p.stdout)]
    return p.stdout, times


def _stats(text):
    """(inputs, outputs, ANDs, levels) from the last print_stats line."""
    m = re.findall(r"i/o =\s*(\d+)/\s*(\d+).*?and =\s*(\d+).*?lev =\s*(\d+)", text)
    return tuple(int(x) for x in m[-1]) if m else None


def prepare(src, dst, timeout=3600):
    """Write src as a binary AIGER file dst (after strash); returns (ABC seconds, stats)."""
    _, path = _command()
    out, times = _run(f"read {path(src)}; strash; time; strash; time; print_stats; "
                      f"write_aiger -s {path(dst)}", timeout)
    if not os.path.exists(dst):
        raise AbcError(f"ABC wrote no AIG for {src}: {out[-400:]}")
    return times[-1], _stats(out)


def map_yosys(src, timeout=3600, script=YOSYS):
    """Map src with `script` (YOSYS, or YOSYS_AREA).  Returns (gates, {output name: signal
    or 0/1}, ABC seconds)."""
    cmd, path = _command()
    with tempfile.TemporaryDirectory() as tmp:
        lib, dst = os.path.join(tmp, "lib.genlib"), os.path.join(tmp, "out.blif")
        with open(lib, "w") as f:
            f.write(genlib_text())
        out, times = _run(f"read_genlib {path(lib)}; read {path(src)}; strash; time; "
                          f"{script}; time; "
                          f"write_blif {path(dst)}", timeout)
        if not os.path.exists(dst):
            raise AbcError(f"ABC wrote no netlist for {src}: {out[-400:]}")
        with open(dst) as f:
            gates, outs = parse_mapped_blif(f.read())
    return gates, outs, times[-1]


def parse_mapped_blif(text):
    """A mapped multi-output BLIF -> (gates in topological order, {output: signal or 0/1})."""
    lines, cur = [], ""
    for raw in text.splitlines():
        raw = raw.split("#", 1)[0].rstrip()
        if raw.endswith("\\"):
            cur += raw[:-1] + " "
            continue
        cur += raw
        if cur.strip():
            lines.append(cur.strip())
        cur = ""
    produced, alias, consts, outputs = {}, {}, {}, []
    i = 0
    while i < len(lines):
        tok = lines[i].split()
        if tok[0] == ".outputs":
            outputs += tok[1:]
        elif tok[0] == ".gate":
            gate = tok[1]
            pins = dict(p.split("=", 1) for p in tok[2:])
            out = pins.pop("Y")
            if gate in ("ZERO", "ONE"):
                consts[out] = int(gate == "ONE")
            elif gate == "BUF":
                # only to drive an output that copies an input or another output (the
                # BUF in the genlib is far too large to be used for logic): a wire
                alias[out] = pins["a"]
            else:
                produced[out] = (gate, out, [pins[v] for v in GATE_VARS[gate]])
        elif tok[0] == ".names":
            body = []
            while i + 1 < len(lines) and not lines[i + 1].startswith("."):
                i += 1
                body.append(lines[i].split())
            if len(tok) == 2:
                consts[tok[1]] = 1 if body and body[0][-1] == "1" else 0
            elif len(tok) == 3 and body == [["1", "1"]]:
                alias[tok[2]] = tok[1]
            elif len(tok) == 3 and body == [["0", "1"]]:
                produced[tok[2]] = ("INV", tok[2], [tok[1]])
            else:
                raise AbcError(f"unexpected .names in ABC output: {lines[i]}")
        i += 1

    def resolve(s):
        while s in alias:
            s = alias[s]
        return s
    for g in produced.values():
        g[2][:] = [resolve(s) for s in g[2]]
    order, seen = [], set()
    for o in outputs:
        stack = [(resolve(o), False)]
        while stack:
            s, done = stack.pop()
            if done:
                order.append(produced[s])
                continue
            if s in seen or s not in produced:
                continue
            seen.add(s)
            stack.append((s, True))
            stack.extend((x, False) for x in produced[s][2])
    result = {}
    for o in outputs:
        s = resolve(o)
        result[o] = consts[s] if s in consts else s
    return order, result
