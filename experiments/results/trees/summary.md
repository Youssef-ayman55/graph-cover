# The alternatives against the DP on trees

DP = dp_cover.area_cover (run.py map), the minimum area under the handout's matching rules.  greedy, LP relaxation, SA and CMSA choose from the DP's own matches (every way pattern_lib.match fits each pattern at each node of the tree as given), so they solve the DP's problem: the DP's area is the optimum and they can at best equal it (100%).  SA: from the greedy cover, one seed; CMSA: no start, LP relaxation, 3, 5, 8 and 13 merged incumbents, restricted ILPs of 10 s in parallel.  Area and delay recomputed from pattern_lib, every input at 0; every netlist was simulated against the tree.  Times in seconds; DP: the median of 5 runs of area_cover alone.  All times are at the clock speed this laptop holds under sustained load (a short burst on an idle machine runs up to about 3.5 times faster); 'DP (run.py map)' is the whole program in a fresh process; greedy, LP, SA and CMSA include building the problem (the matches).

## Public cases: area (delay) seconds

| tree | nodes | DP | DP (run.py map) | greedy | LP relaxation | SA (1 s) | SA (10 s) | CMSA (lp) |
|---|---|---|---|---|---|---|---|---|
| aoi21.txt | 4 | 4 (2) 0.000 | 4 (2) 0.222 | 7 (4) 0.001 | 4 (2) 0.011 | 4 (2) 1.011 | 4 (2) 10.008 | 4 (2) 0.011 |
| late.txt | 10 | 11 (5) 0.001 | 11 (5) 0.218 | 18 (7) 0.001 | 11 (5) 0.005 | 11 (5) 1.006 | 11 (5) 10.006 | 11 (5) 0.013 |
| nand2.txt | 2 | 3 (1) 0.000 | 3 (1) 0.196 | 6 (3) 0.000 | 3 (1) 0.005 | 3 (1) 1.002 | 3 (1) 10.004 | 3 (1) 0.010 |
| nor2.txt | 3 | 3 (2) 0.000 | 3 (2) 0.202 | 3 (2) 0.001 | 3 (2) 0.005 | 3 (2) 1.012 | 3 (2) 10.010 | 3 (2) 0.011 |
| notxor.txt | 8 | 13 (3) 0.000 | 13 (3) 0.202 | 17 (6) 0.001 | 13 (3) 0.007 | 13 (3) 1.006 | 13 (3) 10.007 | 13 (3) 0.015 |
| xor2.txt | 8 | 8 (3) 0.000 | 8 (3) 0.202 | 17 (6) 0.001 | 8 (3) 0.006 | 8 (3) 1.007 | 8 (3) 10.007 | 8 (3) 0.009 |

## Generated trees, deep: median area as % of the DP, and median seconds

3 read-once trees per size (sizes are the asked node counts, the trees come out a few nodes larger).

| size | DP | DP (run.py map) | greedy | LP relaxation | SA (1 s) | SA (10 s) | CMSA (lp) |
|---|---|---|---|---|---|---|---|
| 50 | 100.0% 0.002s | 100.0% 0.207s | 147.4% 0.004s | 100.0% 0.011s | 100.0% 1.006s | 100.0% 10.005s | 100.0% 0.039s |
| 100 | 100.0% 0.004s | 100.0% 0.204s | 144.1% 0.006s | 100.0% 0.017s | 100.0% 1.010s | 100.0% 10.010s | 100.0% 0.062s |
| 200 | 100.0% 0.008s | 100.0% 0.205s | 149.9% 0.011s | 100.0% 0.029s | 100.0% 1.015s | 100.0% 10.015s | 100.0% 0.130s |
| 500 | 100.0% 0.021s | 100.0% 0.231s | 144.6% 0.025s | 100.0% 0.073s | 100.1% 1.030s | 100.0% 10.033s | 100.0% 0.273s |
| 1000 | 100.0% 0.040s | 100.0% 0.281s | 145.3% 0.050s | 100.0% 0.158s | 100.2% 1.058s | 100.1% 10.055s | 100.0% 0.601s |
| 2000 | 100.0% 0.091s | 100.0% 0.261s | 144.1% 0.106s | 100.0% 0.479s | 100.5% 1.116s | 100.0% 10.117s | 100.0% 1.311s |

## Generated trees, balanced: median area as % of the DP, and median seconds

3 read-once trees per size (sizes are the asked node counts, the trees come out a few nodes larger).

| size | DP | DP (run.py map) | greedy | LP relaxation | SA (1 s) | SA (10 s) | CMSA (lp) |
|---|---|---|---|---|---|---|---|
| 50 | 100.0% 0.001s | 100.0% 0.225s | 116.7% 0.004s | 100.0% 0.012s | 100.0% 1.007s | 100.0% 10.006s | 100.0% 0.041s |
| 100 | 100.0% 0.004s | 100.0% 0.206s | 127.0% 0.006s | 100.0% 0.020s | 100.0% 1.009s | 100.0% 10.009s | 100.0% 0.083s |
| 200 | 100.0% 0.008s | 100.0% 0.214s | 134.3% 0.012s | 100.0% 0.033s | 100.0% 1.017s | 100.0% 10.017s | 100.0% 0.143s |
| 500 | 100.0% 0.022s | 100.0% 0.231s | 131.1% 0.036s | 100.0% 0.076s | 100.3% 1.040s | 100.0% 10.042s | 100.0% 0.365s |
| 1000 | 100.0% 0.039s | 100.0% 0.244s | 129.8% 0.052s | 100.0% 0.120s | 100.4% 1.058s | 100.1% 10.058s | 100.0% 0.650s |
| 2000 | 100.0% 0.087s | 100.0% 0.269s | 128.5% 0.113s | 100.0% 0.266s | 100.5% 1.122s | 100.0% 10.123s | 100.0% 1.335s |

