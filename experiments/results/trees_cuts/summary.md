# The alternatives against the DP on trees

DP = dp_cover.area_cover (run.py map), the minimum area under the handout's matching rules.  greedy, LP relaxation, SA and CMSA cover the tree as an AIG (no logic optimisation) but match 5-input cuts by function in both phases and drop INV pairs (complemented edges), a larger set of covers than the DP's, so they can go below the DP's area (below 100%).  SA: from the greedy cover, one seed; CMSA: no start, LP relaxation, 3, 5, 8 and 13 merged incumbents, restricted ILPs of 10 s in parallel.  Area and delay recomputed from pattern_lib, every input at 0; every netlist was simulated against the tree.  Times in seconds; DP: the median of 5 runs of area_cover alone.  All times are at the clock speed this laptop holds under sustained load (a short burst on an idle machine runs up to about 3.5 times faster); 'DP (run.py map)' is the whole program in a fresh process; greedy, LP, SA and CMSA include building the problem (the matches).

## Public cases: area (delay) seconds

| tree | nodes | DP | DP (run.py map) | greedy | SA (1 s) | SA (10 s) | CMSA (lp) |
|---|---|---|---|---|---|---|---|
| aoi21.txt | 4 | 4 (2) 0.000 | 4 (2) 0.171 | 16 (6) 0.001 | 4 (2) 1.002 | 4 (2) 10.002 | 4 (2) 0.008 |
| late.txt | 10 | 11 (5) 0.000 | 11 (5) 0.183 | 26 (8) 0.001 | 11 (5) 1.003 | 11 (5) 10.002 | 14 (6) 1.021 |
| nand2.txt | 2 | 3 (1) 0.000 | 3 (1) 0.170 | 9 (4) 0.000 | 3 (1) 1.002 | 3 (1) 10.001 | 3 (1) 0.004 |
| nor2.txt | 3 | 3 (2) 0.000 | 3 (2) 0.189 | 9 (3) 0.001 | 3 (2) 1.004 | 3 (2) 10.002 | 3 (2) 0.005 |
| notxor.txt | 8 | 13 (3) 0.000 | 13 (3) 0.186 | 19 (6) 0.000 | 11 (4) 1.002 | 11 (4) 10.002 | 13 (6) 0.005 |
| xor2.txt | 8 | 8 (3) 0.000 | 8 (3) 0.172 | 19 (6) 0.000 | 8 (3) 1.004 | 8 (3) 10.002 | 8 (3) 0.004 |

## Generated trees, deep: median area as % of the DP, and median seconds

3 read-once trees per size (sizes are the asked node counts, the trees come out a few nodes larger).

| size | DP | DP (run.py map) | greedy | SA (1 s) | SA (10 s) | CMSA (lp) |
|---|---|---|---|---|---|---|
| 50 | 100.0% 0.001s | 100.0% 0.167s | 171.1% 0.003s | 74.2% 1.005s | 74.2% 10.004s | 85.5% 0.657s |
| 100 | 100.0% 0.001s | 100.0% 0.192s | 166.0% 0.006s | 71.5% 1.008s | 71.0% 10.007s | 77.1% 10.040s |
| 200 | 100.0% 0.002s | 100.0% 0.193s | 171.7% 0.007s | 73.9% 1.009s | 73.3% 10.009s | 79.0% 10.068s |
| 500 | 100.0% 0.005s | 100.0% 0.197s | 171.8% 0.015s | 75.1% 1.018s | 74.3% 10.018s | 79.8% 10.124s |
| 1000 | 100.0% 0.011s | 100.0% 0.215s | 176.1% 0.027s | 78.0% 1.030s | 77.4% 10.030s | 87.1% 10.232s |
| 2000 | 100.0% 0.022s | 100.0% 0.237s | 173.3% 0.052s | 77.9% 1.057s | 77.1% 10.057s | 90.8% 10.410s |

## Generated trees, balanced: median area as % of the DP, and median seconds

3 read-once trees per size (sizes are the asked node counts, the trees come out a few nodes larger).

| size | DP | DP (run.py map) | greedy | SA (1 s) | SA (10 s) | CMSA (lp) |
|---|---|---|---|---|---|---|
| 50 | 100.0% 0.001s | 100.0% 0.182s | 153.3% 0.002s | 67.5% 1.004s | 67.5% 10.004s | 73.3% 0.239s |
| 100 | 100.0% 0.001s | 100.0% 0.183s | 156.7% 0.006s | 68.7% 1.008s | 69.5% 10.008s | 74.0% 1.665s |
| 200 | 100.0% 0.002s | 100.0% 0.181s | 164.4% 0.011s | 70.5% 1.013s | 70.5% 10.013s | 75.9% 10.088s |
| 500 | 100.0% 0.005s | 100.0% 0.183s | 159.9% 0.027s | 71.7% 1.030s | 70.9% 10.030s | 76.3% 10.259s |
| 1000 | 100.0% 0.010s | 100.0% 0.213s | 159.3% 0.052s | 72.3% 1.056s | 71.0% 10.056s | 77.4% 10.929s |
| 2000 | 100.0% 0.021s | 100.0% 0.233s | 160.8% 0.109s | 72.2% 1.114s | 71.5% 10.114s | 79.7% 12.230s |

