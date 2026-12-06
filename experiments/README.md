# Experiments (alternatives study): improving Yosys's netlist on DAGs

The DP in `dp_cover.py` covers a *tree* optimally.  Real circuits are DAGs (shared logic,
several outputs), where minimum-area covering is NP-hard.  This folder states DAG
covering as a 0/1 program over the graph rebuilt from **Yosys's netlist mapped for area**,
and tries two alternatives that start from that answer:

1. **CMSA** (Construct, Merge, Solve & Adapt): continuous solvers, then exact search
   (restricted ILPs, in parallel) in a small region (`dag_cover.cmsa`, `run_cmsa.py`);
2. **Simulated annealing** on the cover (`sa.py`, `run_sa.py`).

Both are compared with area-oriented Yosys (the start), with Yosys's default script
(mapped for delay, a reference) and with the greedy cover on the same 20 standard
benchmark circuits.  A third script (`run_trees.py`) compares both with the DP itself,
on the DP's inputs: the public cases and generated trees of growing size; there they
start from the greedy cover, not from Yosys.

Earlier versions of this folder (the continuous relaxation on trees, a Python version of
ABC's mapper, run-time scaling to 10^6 nodes, RENS and the full ILP on 20 circuits) were
moved on 2026-12-04 to a backup folder outside the repository (`DD2_Project_2_backup/`,
next to the repository folder); `gen_trees.py` came back on 2026-12-05 for the comparison
with the DP on trees.  A lower bound on the area of the covers (`run_bound.py`: the LP
relaxation, and the full ILP's proven bound after a time limit) was tried on 2026-12-05
and moved to the same backup folder with its results: on c432 the LP bound was 97.6 and
the ILP's after 60 s 211, against a best cover of 334, too weak to say how close the
searches came (the full ILP's own cover after those 60 s, 347, was larger than
area-oriented Yosys's 345).

## Files

| File | What it does |
|---|---|
| `library.py` | The gate library (`pattern_lib`) as truth tables, and the 5-input cuts of an AIG |
| `aig_io.py` | Multi-output AIGs: read/write AIGER, simulate, check a mapped netlist; `dag_from_netlist` rebuilds the subject graph from a netlist |
| `yosys_abc.py` | Runs Yosys's ABC (`yosys-abc`, under WSL on Windows): `prepare` (AIGER for checking) and `map_yosys` (Yosys's default `abc` script, `YOSYS`, or the same script mapped for area, `YOSYS_AREA`), with `pattern_lib` as a genlib |
| `dag_cover.py` | The 0/1 program, the continuous solvers, the restricted ILP and `cmsa` |
| `run_cmsa.py` | Experiment 1: CMSA from area-oriented Yosys, against both Yosys scripts and greedy on the benchmark circuits |
| `sa.py` | Simulated annealing on a cover |
| `run_sa.py` | Experiment 2: simulated annealing from area-oriented Yosys, on the same circuits |
| `gen_trees.py` | Random subject trees in the Option 5 format (deep or balanced; `--read-once` gives every leaf inputs of its own) |
| `run_trees.py` | SA and CMSA against the DP on trees: public cases and generated trees of 50 to 2000 nodes |
| `report_items.py` | The handout's Report items from the submitted `run.py`, `dp_cover.py` and `pattern_lib.py`: late.txt's two covers and pictures, its area-delay curve, the one-order AND2 miss, run times of both modes |
| `demo.py` | Live demo on one tree (`demo/dmix.txt`, the instructor's hidden timing case; `demo/mixed.txt` with `--file`): `dp` runs `run.py map` and `run.py delay`, prints them side by side, draws both and opens one page with the two pictures side by side; `lp` prints Adam's iterations on the plain LP relaxation (`--l2 0` by default; `--l2 1` adds the 0/1 penalty the DAG experiments use) with the L2 change of the solution; `sa` prints the temperature and area during 1 s of annealing. `--file` picks another tree |
| `tree_problem.py` | The covering problem of one tree with the DP's own pattern matches (`pattern_lib.match`), for SA and CMSA |
| `test_cmsa.py`, `test_sa.py`, `test_trees.py` | Tests |
| `benchmarks/` | ISCAS'85 and EPFL circuits, unchanged from their public sources (see its README) |

## The method

**The problem** (`dag_cover.DagProblem`).  Matches are found as ABC's mapper finds them:
5-input cuts of every AND node, and every library gate matched to each cut's function in
both phases.  Variables `x_j` (match `j` is used) and `z_s` (signal `s`, a node in one
phase, is available); minimise the area `sum area_j x_j` such that every needed signal
has a producer, every used match has its inputs, an INV of a node reads a real gate of
the other phase, and every output is made.  Two kinds of rows tighten the relaxation
without losing an area-optimal cover (at most one gate per node; aggregated input
needs).  The idea is Rudell's: DAG covering as binate covering (a variable per match,
clauses for what must be made and for each used match's inputs); the linear rows with a
signal variable in between, the two phases, the INV row and the tightening rows are this
code's (the comment in `DagProblem.__init__` explains each row).

**Which Yosys.**  Yosys's default `abc` script ends in ABC's mapper `&nf` with its
defaults: it maps for the best delay and recovers area only where that keeps the delay.
`YOSYS_AREA` is the same script with `&nf -R 1000` (the delay relaxation ratio: the
required time is relaxed by 1000% for area recovery).  On the 20 circuits, `&nf -D 1000000`
gave exactly the default netlists and `&nf -R 1000 -a` exactly the `-R 1000` ones, so
`-R 1000` is the area setting used.  Both experiments start from the `YOSYS_AREA`
netlist, and every ratio in their summaries is against it; the default netlist is a
row of its own, for reference.

**The start.**  Yosys's mapper works on a choice network that ABC builds internally, so
its gates are usually not nodes of a graph we could build ourselves.  `aig_io.dag_from_netlist`
therefore rebuilds the subject graph from Yosys's netlist (each gate decomposed into its
pattern, with structural hashing); every Yosys gate is then a match (`DagProblem(extra=...)`)
and `cover_of` turns the netlist into a cover.  Where Yosys builds both phases of a node
with two gates (for speed), the "one gate per node" row turns the second into an INV, so
the start can already be smaller than Yosys's netlist, with more delay.  Where Yosys made
a complement with its own gate and then an INV of it, that INV is then read by nothing;
`cover_of` keeps only what the outputs need (on c6288, 49 such gates, 101 area units).

**CMSA** (`dag_cover.cmsa`; C. Blum et al., *Computers & Operations Research* 65, 2016),
one round:
1. *Construct*: the continuous solvers chosen (any of the three below, or none), each from
   3 seeds (the LP once), each solution extracted deterministically and by 10 randomized
   roundings (a match is picked with probability proportional to `x^(1/0.25)`).  The
   incumbents are these covers, the greedy cover and the start.
2. *Merge*: for each merge size `m` (3, 5, 8, 13), the matches of the `m` best incumbents,
   plus every INV.
3. *Solve*: the ILP restricted to each merged set, with HiGHS (`scipy.optimize.milp`),
   10 s each.  The restricted ILPs run **in parallel, one worker process each** (a pool
   kept between calls).  Threads were tried first: SciPy's HiGHS releases the GIL, and
   four restricted ILPs on c432 took 7.6 s in threads against 27.9 s one after another;
   but HiGHS solves running at the same time in one process share HiGHS's global
   scheduler, and one run hung for over 20 minutes on c880 (it did not hang again in 3
   repeats).  With processes, the ILP stage on c880 takes 10.0 s against 30.3 s one
   after another, with the same result.
4. Keep the best.  Every merged set contains the best incumbent, so the result is never
   larger than the start (or any incumbent).

**Continuous solvers** of the construct step:
* `adam`: projected Adam on an augmented Lagrangian of the relaxation (multipliers
  updated every 50 steps, costs scaled so the greedy cover costs 1);
* `lbfgsb`: SciPy's L-BFGS-B on the same augmented Lagrangian (inner runs of 100
  iterations with a multiplier update after each);
* `lp`: the LP relaxation itself, solved exactly by HiGHS (`scipy.optimize.linprog`).

The search is area-only: delay is reported, not optimised.

**Simulated annealing** (`sa.anneal`; S. Kirkpatrick, C. D. Gelatt and M. P. Vecchi,
*Science* 220, 1983).  The state is a cover: the match of every live signal and a
reference count per signal (how many live matches read it, plus one per output), as in
ABC's exact-area ref / deref.  A move gives one live signal, picked uniformly, another
of its matches (another gate or cut, or an INV from the other phase when that phase has
a real gate).  The new match's inputs are referenced and the old one's dereferenced: a
signal whose count reaches 0 is freed with everything only it needed, and a newly needed
signal gets a match by a fill rule (90%: the smallest area plus a guess of one median
gate per input that is not live yet; 10%: a random match).  So a move only touches the
logic it changes, about 150,000 moves per second on c432, and every state is a valid
cover.  A move that changes the area by `d` is kept if `d <= 0`, else with probability
`exp(-d/T)`; a rejected move is undone from a journal.  `T` falls geometrically over the
time budget, from `T0` (the average uphill move of a warm-up sample is accepted with
probability 1/2) to `T_end` (an uphill move of one INV's area is accepted with
probability 1/1000).  The best cover seen is returned, so the result is never larger
than the start.  With `max_moves` instead of a time budget a run is reproducible.

**Several chains** (`sa.parallel_anneal`): independent chains, each in its own worker
process, the best result kept.  "Yosys + 3 random": one chain from the start and three
from random covers (every needed signal takes a uniformly random match, about 1.5-2x
Yosys's area); "4x Yosys": four chains from the start with different seeds.  Processes,
not threads: the annealing is pure Python, so threads share the GIL and take turns (on
c432, four threads made 476k moves in 3 s together, one chain alone 489k).

## Against the DP on trees (`run_trees.py`)

The handout asks for the alternatives on the same inputs as the DP.  For each tree:
the DP (`dp_cover.area_cover`, timed alone, and `python run.py map FILE` end to end in a
fresh process); and the greedy cover, the LP relaxation, SA from the greedy cover (1 s
and 10 s, one seed) and CMSA with the LP relaxation and no start.  Yosys is not part of
this comparison, and nothing in it starts from Yosys's netlist.  Every netlist is
simulated against the tree.

**Which matches** greedy, LP, SA and CMSA choose from (`--matching`):

* `patterns` (default, `results/trees/`): the DP's own.  `tree_problem.TreeProblem`
  calls `pattern_lib.match` (unchanged) for each of the nine patterns at each node of
  the tree as given, and states the cover as the same kind of 0/1 program
  (`z_s <= ` the matches at `s`, one match per node, `z_t >=` the matches that read `t`,
  the root needed).  This is the DP's problem, so the DP's area is its optimum: the
  others can at best equal it, and the comparison is of the search methods alone.
* `cuts` (`results/trees_cuts/`): `dag_cover.DagProblem` on the tree as an AIG, as on
  the benchmark circuits: 5-input cuts matched by function in both phases, and an INV of
  an INV disappears (complemented edges).  A larger set of covers than the DP's, so
  these can come in below the DP's area; that run shows how much a richer match set is
  worth, not how good the DP's search is.

**Timing.**  The clock of this laptop drops within seconds of sustained load: in a trial
the DP took 21.5 ms on a 2000-node tree in a short burst on an idle machine, and 77-84 ms
after 15 s of busy work.  The sweep is sustained load, so all its times are at that
lower clock speed, the same for every method.  The DP's time is the median of 5 runs.

Trees: the six public cases, and read-once random trees (every leaf has inputs of its
own) of 50, 100, 200, 500, 1000 and 2000 nodes, 3 seeds, in two shapes: deep (depth
about n/2) and balanced (depth about log n).  Not trees with inputs shared between
leaves: a random one often computes a constant (a signal and its complement meet in
one AND cone), and a constant function says nothing about covering.

## Running

    python experiments/run_cmsa.py                                    (the 20 circuits)
    python experiments/run_cmsa.py --only c432 c880 --sub-time 5
    python experiments/run_cmsa.py --variants none lp adam+lbfgsb    (solver choices)
    python experiments/run_cmsa.py --sequential                       (ILPs one after another)
    python experiments/run_cmsa.py --resume
    python experiments/run_cmsa.py --replot                           (summary, chart from runs.csv)

    python experiments/run_sa.py                                      (the 20 circuits)
    python experiments/run_sa.py --only c432 c880 --times 1 5
    python experiments/run_sa.py --chains 8 --chain-time 5           (parallel runs)
    python experiments/run_sa.py --resume
    python experiments/run_sa.py --replot

    python experiments/run_trees.py --public <handout>/tests/cover/visible
    python experiments/run_trees.py --sizes 50 100 --seeds 1 --sub-time 2
    python experiments/run_trees.py --replot                         (summary, charts from runs.csv)
    python experiments/run_trees.py --public <handout>/tests/cover/visible --matching cuts

The 20 circuits are all 11 ISCAS'85 circuits and the EPFL circuits adder, arbiter, bar,
cavlc, ctrl, dec, div, i2c and int2float.  For each circuit the rows are `yosys (area)`
(area-oriented Yosys's netlist), `yosys (default)` (the default script's netlist, a
reference), `start` (the area netlist as a cover in this model), `greedy`, and
`CMSA (<solvers>)` for each `--variants` entry (default: none, adam, lbfgsb, lp); in
`run_sa.py`, `SA (<t> s)` for each time budget in `--times` (default 1, 10, 30 s; one
seed), then the two parallel runs, `SA 4x: Yosys + 3 random (10 s)` and
`SA 4x: Yosys (10 s)` (4 chains of 10 s each).  `--out DIR` writes the results to another folder.
Every netlist is simulated against the circuit (all input patterns up to 14 inputs,
else 2048 random ones), and area and delay are recomputed from `pattern_lib` with every
input at 0.  Times: Yosys's is ABC's own (its `time` command, 0.01 s steps); the others
add building the problem and solving to it.

`run_trees.py` writes `experiments/results/trees/` (with `--matching cuts`,
`experiments/results/trees_cuts/`, whose rows come from the run before the LP relaxation
row was added): `runs.csv`, `summary.md` (the public
cases, and per shape and size the median area as % of the DP and the median time),
`area.png` and `time.png`.

**Output** in `experiments/results/cmsa/` and `experiments/results/sa/`: `runs.csv` (one
row per circuit and method, written as each circuit finishes), `summary.md` (geometric
means against area-oriented Yosys, with columns against the default script too, a
per-circuit table, and CMSA's time split with the area of each
restricted ILP, or SA's moves and temperatures) and `area.png` (area relative to area-oriented Yosys per circuit; the default script's
netlist is in the tables, not on the chart).  `--replot` rebuilds `summary.md` and
`area.png` from `runs.csv` without running anything.  A time-limited SA run does as many moves as the machine allows, so its
result can change a little from run to run (and when other work shares the CPU).  In the
2026-12-05 run, a 60 s HiGHS solve (the lower-bound trial) ran while SA was on c2670 and
c3540.

    python experiments/report_items.py --cases <handout>/tests/cover/visible

writes `experiments/results/report/`: `late_map.txt`, `late_delay.txt` and their `.svg`
pictures (through `run.py map/delay/draw`); `late_curve.csv` and `late_curve.png` (every
cover of late.txt listed with `pattern_lib.match`, the smallest area for each root
arrival); `aoi21_swapped.txt` (aoi21 with t4's inputs swapped, mapped with a matcher that
tries each AND2 in the pattern's order only; the submitted matcher is restored
afterwards); `runtime.csv` and `runtime.png` (both modes on deep and balanced trees of 50
to 2000 nodes, input arrivals 0, 0..10 and 0..50, median of 3 runs, with the number of
arrival times kept per signal); and `summary.md`.  `--late-only` redoes items 1 and 2 only (without rerunning the
run-time measurements) and leaves `summary.md` as it is.  The slides (`slides/`, built with
`pdflatex`; `slides/make_figures.py` turns the SVG pictures into PDFs) take their numbers
and pictures from these files.

## Tests

    python -m unittest discover -s experiments -p "test_*.py" -v

These check that every solver's cover computes the circuit; that the tightening rows
keep the ILP optimum and that the LP bound is below it; that randomized rounding gives
valid covers; that CMSA is valid and never worse than its incumbents, in parallel and
one after another, for every choice of solvers; that a netlist rebuilt as a Dag is a feasible
cover no larger than the netlist, with CMSA from it never worse; the AIGER round trip
and the BLIF parser; and, when `yosys-abc` is installed, Yosys on c17 as a start.  For
SA: that random moves and undos keep the live set, reference counts and area equal to a
recount and the cover valid; that the start is rebuilt exactly; that a run is valid,
never worse than the start and reproducible with `max_moves`; that Yosys's start on
c6288 has no dead gates; and Yosys on c17.  For the trees: that read-once trees use
every input (once per leaf, twice in an XOR motif); that the reference AIG built from a
tree computes the tree; that the DP's cover, as a netlist, computes the tree with the
DP's area; that the problem built from the DP's patterns has exactly the
DP's matches, that its LP bound is at most the DP's area, that CMSA reaches the DP's area
and that every cover from greedy, LP, SA and CMSA is valid and none is smaller than the DP's.

## Sources

* C. Blum, P. Pinacho, M. López-Ibáñez and J. A. Lozano, "Construct, Merge, Solve &
  Adapt: A new general algorithm for combinatorial optimization," *Computers &
  Operations Research* 65, 2016.
* R. Rudell, "Logic Synthesis for VLSI Design," PhD thesis, UC Berkeley, 1989
  (UCB/ERL M89/49): DAG covering as binate covering; the 0/1 program here writes that
  idea as linear rows of its own (see `DagProblem.__init__`).
* S. Liao and S. Devadas, "Solving covering problems using LPR-based lower bounds,"
  DAC 1997: binate covering (technology mapping among the uses) with lower bounds from
  the LP relaxation.
* S. Kirkpatrick, C. D. Gelatt and M. P. Vecchi, "Optimization by simulated annealing,"
  *Science* 220(4598), 1983.
* J. Nocedal and S. J. Wright, *Numerical Optimization*, 2nd ed., Springer, 2006 (ch. 17).
* A. Mishchenko, S. Chatterjee and R. Brayton, "DAG-aware AIG rewriting" and the ABC
  system, https://github.com/berkeley-abc/abc (the cut-based mapper the matches follow).
* Benchmarks: see `benchmarks/README.md`.
