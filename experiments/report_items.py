"""The four "Report" items of the Option 5 handout, from the submitted code (support script).

Writes experiments/results/report/:

1. late_map.txt, late_delay.txt   `run.py map` / `run.py delay` on late.txt
   late_map.svg, late_delay.svg   `run.py draw` of each
   (summary.md gives each cover's area and root arrival)
2. late_curve.csv, late_curve.png  every cover of late.txt (listed exhaustively, as in
   tests/test_dp_cover.py, with pattern_lib.match), its area and root arrival; for each
   arrival some cover reaches, the minimum area; the area and timing covers marked
3. one_order.md                     the area DP with a matcher that tries an AND2 pattern's
   two inputs in one order only (a copy of pattern_lib._match without the swap), against
   the submitted matcher, on aoi21.txt, on aoi21 with the root's inputs swapped (a tree of
   our own) and on the public cases
4. runtime.csv, runtime.png         area_cover and delay_cover on generated trees
   (gen_trees.py, deep and balanced) of 50 to 2000 nodes, with input arrivals all 0 and
   random in 0..10 and 0..50, median of 3 runs; and how many arrival times the timing
   mode keeps per signal (counted by wrapping dp_cover._best_in_time, which is given each
   input's table)

Nothing in run.py, dp_cover.py or pattern_lib.py is changed; item 3 replaces
pattern_lib._match only inside one function call and puts it back.

    python experiments/report_items.py --cases <handout>/tests/cover/visible
"""

import argparse
import csv
import itertools
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import dp_cover     # noqa: E402
import gen_trees    # noqa: E402
import pattern_lib  # noqa: E402
import subject      # noqa: E402

OUT = os.path.join(HERE, "results", "report")


def run_py(*args):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), *args],
                       capture_output=True, text=True, cwd=ROOT)
    if r.returncode:
        raise RuntimeError(f"run.py {' '.join(args)} failed: {r.stderr}")
    return r.stdout


def arrival_of(tree, nodes):
    """Root arrival of a cover {gate: (pattern, inputs)}: inputs at their .arrival."""
    memo = {}

    def at(s):
        if tree.is_input(s):
            return tree.arrival.get(s, 0)
        if s not in memo:
            p, ins = nodes[s]
            memo[s] = pattern_lib.PATTERN_DELAY[p] + max(at(x) for x in ins)
        return memo[s]
    return at(tree.root)


def all_covers(tree, node, memo):
    """Every cover of the subtree at node: (area, arrival, {gate: (pattern, inputs)})."""
    if node in memo:
        return memo[node]
    res = []
    for p in pattern_lib.PATTERN_LIB:
        _, ways = pattern_lib.match(tree, p, node)
        for inputs in ways:
            subs = [all_covers(tree, s, memo) if tree.is_node(s)
                    else [(0, tree.arrival.get(s, 0), {})] for s in inputs]
            for combo in itertools.product(*subs):
                area = pattern_lib.PATTERN_AREA[p] + sum(c[0] for c in combo)
                arr = pattern_lib.PATTERN_DELAY[p] + max(c[1] for c in combo)
                gates = {node: (p, list(inputs))}
                for c in combo:
                    gates.update(c[2])
                res.append((area, arr, gates))
    memo[node] = res
    return res


# ---- item 1 and 2 --------------------------------------------------------------------

def late_items(cases, lines):
    path = os.path.join(cases, "late.txt")
    tree = subject.parse_file(path)
    covers = {}
    for mode in ("map", "delay"):
        text = run_py(mode, path)
        with open(os.path.join(OUT, f"late_{mode}.txt"), "w") as f:
            f.write(text)
        svg = run_py("draw", path, os.path.join(OUT, f"late_{mode}.txt"))
        with open(os.path.join(OUT, f"late_{mode}.svg"), "w") as f:
            f.write(svg)
    area_a, cover_a, _ = dp_cover.area_cover(tree)
    delay_d, area_d, cover_d, _ = dp_cover.delay_cover(tree)
    covers["area mode (map)"] = (area_a, arrival_of(tree, cover_a.nodes), cover_a.nodes)
    covers["timing mode (delay)"] = (area_d, arrival_of(tree, cover_d.nodes), cover_d.nodes)
    assert covers["timing mode (delay)"][1] == delay_d
    lines += ["## 1. late.txt: area and timing covers", "",
              "Inputs and arrivals: " + ", ".join(
                  f"{x} at {tree.arrival.get(x, 0)}" for x in tree.inputs), "",
              "| cover | area | root arrival | gates |", "|---|---|---|---|"]
    for k, (a, t, nodes) in covers.items():
        gates = ", ".join(f"{p} {g}({', '.join(ins)})" for g, (p, ins) in sorted(nodes.items()))
        lines.append(f"| {k} | {a} | {t} | {gates} |")
    lines.append("")

    every = all_covers(tree, tree.root, {})
    best = {}
    for a, t, _ in every:
        best[t] = min(a, best.get(t, a))
    with open(os.path.join(OUT, "late_curve.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["arrival", "min_area_at_this_arrival", "min_area_by_this_arrival"])
        run = None
        for t in sorted(best):
            run = best[t] if run is None else min(run, best[t])
            w.writerow([t, best[t], run])
    lines += ["## 2. late.txt: minimum area for each root arrival", "",
              f"{len(every)} covers listed exhaustively (pattern_lib.match).  'at' = the "
              "smallest area of the covers whose root arrives exactly then; 'by' = the "
              "smallest area of the covers arriving then or earlier (the trade-off curve).", "",
              "| root arrival | min area at | min area by |", "|---|---|---|"]
    run = None
    for t in sorted(best):
        run = best[t] if run is None else min(run, best[t])
        lines.append(f"| {t} | {best[t]} | {run} |")
    lines += ["", f"Check: the DP's area cover ({area_a}) is the smallest area of all "
              f"({min(best.values())}); the timing cover's arrival ({delay_d}) is the "
              f"earliest ({min(best)}) and its area ({area_d}) the smallest at it "
              f"({best[min(best)]}).", ""]
    assert area_a == min(best.values()) and delay_d == min(best) and area_d == best[min(best)]

    plot_curve(every, best, covers)


def plot_curve(every, best, covers):
    """late_curve.png: every cover as a grey dot (with a count where several coincide),
    the minimum area at each root arrival as a line, the two modes' covers labelled."""
    import collections
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MultipleLocator
    ts = sorted(best)
    count = collections.Counter((t, a) for a, t, _ in every)
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    ax.scatter([t for t, _ in count], [a for _, a in count], s=22, color="#bdbdbd",
               label=f"a cover ({len(every)} in all)", zorder=2)
    for (t, a), n in count.items():
        if n > 1:
            ax.annotate(f"×{n}", (t, a), xytext=(5, -3), textcoords="offset points",
                        fontsize=7, color="#6b6b6b")
    ax.plot(ts, [best[t] for t in ts], "-o", color="#257de0", linewidth=2, ms=5,
            label="minimum area at each root arrival", zorder=3)
    for name, mk, col, off in (("area mode (map)", "s", "#f47230", (10, -16)),
                               ("timing mode (delay)", "D", "#00b894", (8, 8))):
        a, t, _ = covers[name]
        ax.scatter([t], [a], s=120, marker=mk, color=col, edgecolors="white",
                   linewidths=1.5, zorder=5)
        ax.annotate(f"{name}\narea {a}, arrival {t}", (t, a), xytext=off,
                    textcoords="offset points", fontsize=8, color="#222222", zorder=6)
    ax.set_xlabel("root arrival time")
    ax.set_ylabel("area")
    ax.set_title("late.txt: area against root arrival", loc="left", fontsize=11)
    ax.xaxis.set_major_locator(MultipleLocator(1))
    ax.yaxis.set_major_locator(MultipleLocator(2))
    ax.set_xlim(min(ts) - 0.4, max(ts) + 0.5)
    ax.set_ylim(min(best.values()) - 3, max(a for a, _, _ in every) + 1)
    ax.grid(color="#e5e5e5", linewidth=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "late_curve.png"), dpi=200)
    plt.close(fig)


# ---- item 3 --------------------------------------------------------------------------

def _match_one_order(tree, pat, sig, binding):
    """pattern_lib._match, but an AND2 pattern's inputs are tried in one order only."""
    if isinstance(pat, str):
        if pat not in binding:
            return [{**binding, pat: sig}]
        if binding[pat] == sig and tree.is_input(sig):
            return [binding]
        return []
    if tree.kind(sig) != pat[0]:
        return []
    kids = tree.children(sig)
    if pat[0] == pattern_lib.INV:
        return _match_one_order(tree, pat[1], kids[0], binding)
    results = []
    for b in _match_one_order(tree, pat[1], kids[0], binding):
        results += _match_one_order(tree, pat[2], kids[1], b)
    return results


def area_one_order(tree):
    saved = pattern_lib._match
    pattern_lib._match = _match_one_order
    try:
        return dp_cover.area_cover(tree)
    finally:
        pattern_lib._match = saved


def one_order(cases, lines):
    with open(os.path.join(cases, "aoi21.txt")) as f:
        aoi = f.read()
    swapped = aoi.replace(".node t4 AND2 t3 t2", ".node t4 AND2 t2 t3")
    assert swapped != aoi
    with open(os.path.join(OUT, "aoi21_swapped.txt"), "w") as f:
        f.write(swapped.replace("# AOI21 tree", "# aoi21.txt with t4's inputs swapped (our own)"))
    rows = [("aoi21.txt", aoi), ("aoi21.txt, t4's inputs swapped", swapped)]
    for name in sorted(os.listdir(cases)):
        if name.endswith(".txt") and name != "aoi21.txt":
            with open(os.path.join(cases, name)) as f:
                rows.append((name, f.read()))
    lines += ["## 3. Matching an AND2's inputs in one order only", "",
              "The submitted matcher tries both orders of every AND2 in a pattern; the "
              "variant tries the pattern's order only.", "",
              "| tree | area, both orders | cover | area, one order | cover |",
              "|---|---|---|---|---|"]
    for name, text in rows:
        tree = subject.parse_text(text)
        a2, c2, _ = dp_cover.area_cover(tree)
        a1, c1, _ = area_one_order(tree)
        fmt = lambda c: ", ".join(f"{p} {g}({', '.join(i)})" for g, (p, i) in sorted(c.nodes.items()))
        lines.append(f"| {name} | {a2} | {fmt(c2)} | {a1} | {fmt(c1)} |")
    lines.append("")


# ---- item 4 --------------------------------------------------------------------------

def runtime(lines, sizes, reps):
    rows = []
    kept = []
    saved = dp_cover._best_in_time

    def counting(entries, deadline):
        kept.append(len(entries))
        return saved(entries, deadline)
    for shape in ("deep", "balanced"):
        for max_arr in (0, 10, 50):
            for n in sizes:
                text = gen_trees.random_tree(n, 16, seed=1, max_arrival=max_arr, shape=shape)
                tree = subject.parse_text(text)
                n_nodes = len(tree.nodes)
                ta, td = [], []
                for _ in range(reps):
                    t0 = time.perf_counter()
                    dp_cover.area_cover(tree)
                    ta.append(time.perf_counter() - t0)
                    t0 = time.perf_counter()
                    dp_cover.delay_cover(tree)
                    td.append(time.perf_counter() - t0)
                kept.clear()
                dp_cover._best_in_time = counting
                try:
                    dp_cover.delay_cover(tree)
                finally:
                    dp_cover._best_in_time = saved
                rows.append(dict(shape=shape, max_arrival=max_arr, nodes=n_nodes,
                                 area_s=round(statistics.median(ta), 5),
                                 delay_s=round(statistics.median(td), 5),
                                 times_kept_mean=round(statistics.mean(kept), 2),
                                 times_kept_max=max(kept)))
                print(f"  {shape} arrivals 0..{max_arr} {n_nodes} nodes: area "
                      f"{rows[-1]['area_s']} s, delay {rows[-1]['delay_s']} s, "
                      f"kept {rows[-1]['times_kept_mean']} / {rows[-1]['times_kept_max']}",
                      file=sys.stderr)
    with open(os.path.join(OUT, "runtime.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    lines += ["## 4. Run time of both modes", "",
              f"gen_trees.py trees (16 inputs, seed 1), median of {reps} runs, this laptop. "
              "'kept' = arrival times in the table of a signal the timing mode reads (mean "
              "and max over every read).", "",
              "| shape | input arrivals | nodes | area mode s | timing mode s | timing / area | kept mean | kept max |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['shape']} | 0..{r['max_arrival']} | {r['nodes']} | {r['area_s']:.4f} | "
                     f"{r['delay_s']:.4f} | {r['delay_s'] / r['area_s']:.1f} | "
                     f"{r['times_kept_mean']} | {r['times_kept_max']} |")
    lines.append("")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    colors = {0: "#257de0", 10: "#f47230", 50: "#00b894"}
    for ax, shape in zip(axes, ("deep", "balanced")):
        sel = [r for r in rows if r["shape"] == shape]
        first = True
        for m in (0, 10, 50):
            rr = [r for r in sel if r["max_arrival"] == m]
            ax.plot([r["nodes"] for r in rr], [r["delay_s"] for r in rr], "-o", ms=4,
                    color=colors[m], label=f"timing mode, arrivals 0..{m}")
            if first:
                ax.plot([r["nodes"] for r in rr], [r["area_s"] for r in rr], "--s", ms=4,
                        color="#555555", label="area mode")
                first = False
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlabel("tree nodes")
        ax.set_title(f"{shape} trees", loc="left", fontsize=11)
        ax.grid(color="#e5e5e5", linewidth=0.8)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_ylabel("seconds (median of runs)")
    axes[1].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "runtime.png"), dpi=200)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cases", required=True, help="the handout's tests/cover/visible folder")
    ap.add_argument("--sizes", type=int, nargs="+", default=[50, 100, 200, 500, 1000, 2000])
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--late-only", action="store_true",
                    help="redo items 1 and 2 only (late.txt files and late_curve.png); "
                         "summary.md is left as it is")
    args = ap.parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    lines = ["# Report items (Option 5 handout), from the submitted code", ""]
    late_items(args.cases, lines)
    if args.late_only:
        print(f"wrote items 1 and 2 in {OUT}", file=sys.stderr)
        return 0
    one_order(args.cases, lines)
    runtime(lines, args.sizes, args.reps)
    with open(os.path.join(OUT, "summary.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
