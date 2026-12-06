"""Live demo for the presentation (support script): one tree, three commands.

    python experiments/demo.py dp     run.py map and run.py delay on the tree, side by
                                      side, then run.py draw of each; one page with both
                                      pictures is written to experiments/results/demo/
                                      and opened
    python experiments/demo.py lp     the LP relaxation solved by projected Adam on the
                                      augmented Lagrangian (dag_cover.adam), one line per
                                      iteration with the L2 change of the solution
    python experiments/demo.py sa     simulated annealing for 1 s from the greedy cover
                                      (sa.anneal), the temperature and the area at each
                                      temperature step

The default tree is experiments/demo/dmix.txt (the instructor's hidden timing case,
30 nodes, input e arriving at 2, so the area and timing covers differ);
experiments/demo/mixed.txt (15 nodes, every pattern used) is the other; --file
picks any tree.  lp and sa solve the tree's 0/1
covering program with the DP's own matches (tree_problem.TreeProblem), as run_trees.py
does, and end with the cover they found next to the DP's area.  dp runs the submitted
run.py unchanged, in a fresh process, as the grader does.
"""

import argparse
import os
import subprocess
import sys
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import numpy as np    # noqa: E402

import dag_cover      # noqa: E402
import dp_cover       # noqa: E402
import sa             # noqa: E402
import subject        # noqa: E402
import tree_problem   # noqa: E402

DEFAULT = os.path.join(HERE, "demo", "dmix.txt")
OUT = os.path.join(HERE, "results", "demo")


def run_py(*args):
    p = subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), *args],
                       capture_output=True, text=True, cwd=ROOT)
    if p.returncode != 0:
        raise SystemExit(f"run.py {' '.join(args)} failed:\n{p.stderr}")
    return p.stdout


def show_cover(prob, chosen, dp_area, label):
    gates, _ = prob.netlist(chosen)
    print(f"\n{label} cover: area {prob.area(chosen):g}   (the DP's area: {dp_area})")
    for gate, name, ins in sorted(gates, key=lambda g: g[1]):
        print(f"  {gate:<6} {name}  ({', '.join(ins)})")


def cmd_dp(args):
    """run.py map and run.py delay on the tree, the two outputs side by side, then
    run.py draw of each and one page showing both pictures side by side."""
    os.makedirs(OUT, exist_ok=True)
    base = os.path.splitext(os.path.basename(args.file))[0]
    rel = os.path.relpath(args.file, ROOT)
    cols, svgs = [], []
    for mode in ("map", "delay"):
        t0 = time.perf_counter()
        mapping = run_py(mode, args.file)
        secs = time.perf_counter() - t0
        path = os.path.join(OUT, f"{base}_{mode}.txt")
        with open(path, "w") as f:
            f.write(mapping)
        svg_path = os.path.join(OUT, f"{base}_{mode}.svg")
        with open(svg_path, "w") as f:
            f.write(run_py("draw", args.file, path))
        svgs.append((mode, os.path.basename(svg_path)))
        lines = mapping.splitlines()
        if mode == "map":
            lines = [""] + lines        # delay prints DELAY first: line up the AREA lines
        cols.append([f"$ python run.py {mode} {rel}", ""] + lines
                    + ["", f"({secs:.3f} s end to end)"])
    width = max(len(line) for line in cols[0]) + 4
    for i in range(max(len(c) for c in cols)):
        left = cols[0][i] if i < len(cols[0]) else ""
        right = cols[1][i] if i < len(cols[1]) else ""
        print(f"{left:<{width}}{right}")

    page = os.path.join(OUT, f"{base}_both.html")
    with open(page, "w") as f:
        f.write("<!DOCTYPE html><html><head><meta charset='utf-8'>"
                f"<title>{base}: area and timing covers</title><style>"
                "body{margin:16px;font-family:sans-serif}"
                ".row{display:flex;gap:16px;align-items:flex-start}"
                ".row figure{flex:1;margin:0;text-align:center}"
                ".row img{max-width:100%;max-height:calc(100vh - 70px)}"
                "</style></head><body><div class='row'>")
        for mode, name in svgs:
            label = "run.py map (area mode)" if mode == "map" else "run.py delay (timing mode)"
            f.write(f"<figure><img src='{name}' alt='{label}'>"
                    f"<figcaption>{label}</figcaption></figure>")
        f.write("</div></body></html>\n")
    print(f"\ndrawn trees: {os.path.relpath(page, ROOT)} "
          f"({', '.join(name for _, name in svgs)})")
    if not args.no_open:
        webbrowser.open("file:///" + os.path.abspath(page).replace(os.sep, "/"))
    return 0


def cmd_lp(args):
    tree = subject.parse_file(args.file)
    prob = tree_problem.TreeProblem(tree)
    dp_area = dp_cover.area_cover(tree)[0]
    print(f"{os.path.basename(args.file)}: {len(tree.nodes)} nodes, {prob.n_x} placements, "
          f"{prob.n} variables, {len(prob.b)} rows")
    print("LP relaxation by projected Adam on the augmented Lagrangian (0 <= w <= 1);")
    print("the multipliers are updated every 50 iterations (marked *).")
    if args.l2:
        print(f"with the 0/1 penalty l2 * sum x^2 (1-x)^2, l2 = {args.l2:g} (not the plain LP)")
    else:
        print("no 0/1 penalty (l2 = 0): the plain LP relaxation, which is convex")
    print()
    print(f"{'iter':>5}  {'||w - w_prev||_2':>16}  {'area c.x':>9}  {'max violation':>13}")

    def trace(it, w, w_before):
        if it % args.every and it != 1:
            return
        step = float(np.linalg.norm(w - w_before))
        cost = float(prob.cost @ w[: prob.n_x])
        viol = float(np.max(prob.b - prob.G @ w, initial=0.0))
        mark = " *" if it % 50 == 0 else ""
        print(f"{it:>5}  {step:>16.3e}  {cost:>9.3f}  {viol:>13.3e}{mark}")

    r = dag_cover.adam(prob, seed=args.seed, l2=args.l2, callback=trace)
    state = "converged" if r["converged"] else "stopped at the iteration budget"
    print(f"\n{state} after {r['stopped_at']} iterations, {r['solve_time']:.2f} s; "
          f"integral: {r['integral']}")
    exact = dag_cover.lp(prob)
    print(f"for reference, the exact LP optimum (HiGHS): {exact['bound']:g}")
    show_cover(prob, r["chosen"], dp_area, "Adam (rounded from the root down)")
    return 0


def cmd_sa(args):
    tree = subject.parse_file(args.file)
    prob = tree_problem.TreeProblem(tree)
    dp_area = dp_cover.area_cover(tree)[0]
    start = dag_cover.greedy(prob)["chosen"]
    print(f"{os.path.basename(args.file)}: {len(tree.nodes)} nodes, {prob.n_x} placements")
    print(f"start: the greedy cover, area {prob.area(start):g}; {args.time:g} s of annealing,")
    print("the temperature falls geometrically; one step = 64 moves.\n")
    print(f"{'step':>6}  {'moves':>8}  {'temperature':>11}  {'area':>5}  {'best':>5}  "
          f"{'accepted':>8}")
    steps = []

    def trace(moves, temp, area, best, accepted):
        steps.append(1)
        k = len(steps)
        if k % args.every and k != 1:
            return
        print(f"{k:>6}  {moves:>8}  {temp:>11.4f}  {area:>5g}  {best:>5g}  {accepted:>8}")

    r = sa.anneal(prob, start, time_limit=args.time, seed=args.seed, callback=trace)
    print(f"\n{r['moves']} moves, {r['accepted']} accepted, temperature "
          f"{r['t_start']:.3f} -> {r['t_end']:.3f}")
    show_cover(prob, r["chosen"], dp_area, f"SA ({args.time:g} s)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, helptext in (("dp", "run.py map and draw"), ("lp", "LP relaxation by Adam"),
                           ("sa", "simulated annealing")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--file", default=DEFAULT, help="a subject tree (default: dmix.txt)")
    sub.choices["dp"].add_argument("--no-open", action="store_true",
                                   help="do not open the SVG in the browser")
    sub.choices["lp"].add_argument("--seed", type=int, default=0)
    sub.choices["lp"].add_argument("--l2", type=float, default=0.0,
                                   help="weight of the 0/1 penalty x^2 (1-x)^2 (default 0: "
                                        "the plain LP; the DAG experiments use 1)")
    sub.choices["lp"].add_argument("--every", type=int, default=1,
                                   help="print every N-th iteration (default 1: all)")
    sub.choices["sa"].add_argument("--seed", type=int, default=0)
    sub.choices["sa"].add_argument("--time", type=float, default=1.0, help="seconds")
    sub.choices["sa"].add_argument("--every", type=int, default=100,
                                   help="print every N-th temperature step (default 100)")
    args = ap.parse_args(argv)
    args.file = os.path.abspath(args.file)
    return {"dp": cmd_dp, "lp": cmd_lp, "sa": cmd_sa}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
