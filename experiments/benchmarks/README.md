# Benchmark circuits

Inputs of `experiments/run_cmsa.py` (which uses 20 of them), copied unchanged from their public sources on
2026-12-04.

| Folder | Suite | Files | Source |
|---|---|---|---|
| `iscas85/` | ISCAS'85 combinational benchmarks (F. Brglez and H. Fujiwara, "A Neutral Netlist of 10 Combinational Benchmark Circuits and a Target Translator in Fortran," ISCAS 1985), `.bench` format | c17, c432, c499, c880, c1355, c1908, c2670, c3540, c5315, c6288, c7552 | https://github.com/ispras/hdl-benchmarks (`iscas85/bench/`) |
| `epfl/` | EPFL combinational benchmark suite (L. Amarù, P.-E. Gaillardon and G. De Micheli, "The EPFL Combinational Benchmark Suite," IWLS 2015), AIGER format; MIT licence, see `epfl/LICENSE.txt` | arithmetic: adder, bar, div, hyp, log2, max, multiplier, sin, sqrt, square; random/control: arbiter, cavlc, ctrl, dec, i2c, int2float, mem_ctrl, priority, router, voter | https://github.com/lsils/benchmarks (`arithmetic/`, `random_control/`) |

ABC reads both formats directly (`read`).
