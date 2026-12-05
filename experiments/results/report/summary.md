# Report items (Option 5 handout), from the submitted code

## 1. late.txt: area and timing covers

Inputs and arrivals: c at 4, e at 4, f at 2

| cover | area | root arrival | gates |
|---|---|---|---|
| area mode (map) | 11 | 9 | XNOR2 n07(c, f), NOR2 n10(e, n07) |
| timing mode (delay) | 14 | 8 | INV n01(f), NAND2 n03(c, n01), INV n04(c), NAND2 n06(n04, f), AOI21 n10(e, n03, n06) |

## 2. late.txt: minimum area for each root arrival

25 covers listed exhaustively (pattern_lib.match).  'at' = the smallest area of the covers whose root arrives exactly then; 'by' = the smallest area of the covers arriving then or earlier (the trade-off curve).

| root arrival | min area at | min area by |
|---|---|---|
| 8 | 14 | 14 |
| 9 | 11 | 11 |
| 10 | 15 | 11 |
| 11 | 15 | 11 |
| 12 | 20 | 11 |
| 13 | 25 | 11 |

Check: the DP's area cover (11) is the smallest area of all (11); the timing cover's arrival (8) is the earliest (8) and its area (14) the smallest at it (14).

## 3. Matching an AND2's inputs in one order only

The submitted matcher tries both orders of every AND2 in a pattern; the variant tries the pattern's order only.

| tree | area, both orders | cover | area, one order | cover |
|---|---|---|---|---|
| aoi21.txt | 4 | AOI21 t4(a, b, c) | 4 | AOI21 t4(a, b, c) |
| aoi21.txt, t4's inputs swapped | 4 | AOI21 t4(a, b, c) | 7 | AND2 t1(b, c), NOR2 t4(t1, a) |
| late.txt | 11 | XNOR2 n07(c, f), NOR2 n10(e, n07) | 11 | XNOR2 n07(c, f), NOR2 n10(e, n07) |
| nand2.txt | 3 | NAND2 n2(a, b) | 3 | NAND2 n2(a, b) |
| nor2.txt | 3 | NOR2 n3(a, b) | 3 | NOR2 n3(a, b) |
| notxor.txt | 13 | INV i1(b), NAND2 i2(a, i1), INV i3(c), NAND2 i4(i3, d), NAND2 r(i2, i4) | 13 | INV i1(b), NAND2 i2(a, i1), INV i3(c), NAND2 i4(i3, d), NAND2 r(i2, i4) |
| xor2.txt | 8 | XOR2 r(a, b) | 8 | XOR2 r(a, b) |

## 4. Run time of both modes

gen_trees.py trees (16 inputs, seed 1), median of 3 runs, this laptop. 'kept' = arrival times in the table of a signal the timing mode reads (mean and max over every read).

| shape | input arrivals | nodes | area mode s | timing mode s | timing / area | kept mean | kept max |
|---|---|---|---|---|---|---|---|
| deep | 0..0 | 52 | 0.0019 | 0.0018 | 0.9 | 1.66 | 5 |
| deep | 0..0 | 103 | 0.0033 | 0.0020 | 0.6 | 1.56 | 5 |
| deep | 0..0 | 203 | 0.0023 | 0.0030 | 1.3 | 1.73 | 5 |
| deep | 0..0 | 500 | 0.0052 | 0.0092 | 1.8 | 2.91 | 12 |
| deep | 0..0 | 1000 | 0.0101 | 0.0302 | 3.0 | 5.37 | 17 |
| deep | 0..0 | 2003 | 0.0216 | 0.1325 | 6.1 | 9.66 | 32 |
| deep | 0..10 | 52 | 0.0006 | 0.0008 | 1.4 | 1.68 | 5 |
| deep | 0..10 | 103 | 0.0011 | 0.0015 | 1.4 | 1.81 | 6 |
| deep | 0..10 | 203 | 0.0022 | 0.0030 | 1.4 | 1.74 | 5 |
| deep | 0..10 | 500 | 0.0050 | 0.0087 | 1.7 | 2.91 | 12 |
| deep | 0..10 | 1000 | 0.0100 | 0.0289 | 2.9 | 5.34 | 17 |
| deep | 0..10 | 2003 | 0.0213 | 0.1244 | 5.8 | 9.62 | 32 |
| deep | 0..50 | 52 | 0.0007 | 0.0009 | 1.3 | 1.74 | 5 |
| deep | 0..50 | 103 | 0.0011 | 0.0015 | 1.3 | 1.58 | 5 |
| deep | 0..50 | 203 | 0.0022 | 0.0031 | 1.4 | 1.74 | 5 |
| deep | 0..50 | 500 | 0.0051 | 0.0078 | 1.5 | 2.14 | 10 |
| deep | 0..50 | 1000 | 0.0101 | 0.0288 | 2.8 | 5.35 | 17 |
| deep | 0..50 | 2003 | 0.0218 | 0.1214 | 5.6 | 9.63 | 32 |
| balanced | 0..0 | 52 | 0.0005 | 0.0006 | 1.2 | 1.16 | 3 |
| balanced | 0..0 | 108 | 0.0010 | 0.0014 | 1.3 | 1.38 | 4 |
| balanced | 0..0 | 228 | 0.0021 | 0.0027 | 1.3 | 1.38 | 4 |
| balanced | 0..0 | 571 | 0.0052 | 0.0067 | 1.3 | 1.35 | 5 |
| balanced | 0..0 | 1163 | 0.0110 | 0.0144 | 1.3 | 1.46 | 5 |
| balanced | 0..0 | 2257 | 0.0212 | 0.0274 | 1.3 | 1.38 | 5 |
| balanced | 0..10 | 52 | 0.0005 | 0.0006 | 1.2 | 1.16 | 4 |
| balanced | 0..10 | 108 | 0.0010 | 0.0013 | 1.3 | 1.44 | 4 |
| balanced | 0..10 | 228 | 0.0021 | 0.0027 | 1.3 | 1.43 | 5 |
| balanced | 0..10 | 571 | 0.0052 | 0.0067 | 1.3 | 1.38 | 4 |
| balanced | 0..10 | 1163 | 0.0107 | 0.0144 | 1.3 | 1.49 | 5 |
| balanced | 0..10 | 2257 | 0.0208 | 0.0276 | 1.3 | 1.43 | 5 |
| balanced | 0..50 | 52 | 0.0004 | 0.0006 | 1.2 | 1.17 | 3 |
| balanced | 0..50 | 108 | 0.0010 | 0.0013 | 1.3 | 1.45 | 4 |
| balanced | 0..50 | 228 | 0.0020 | 0.0027 | 1.3 | 1.45 | 4 |
| balanced | 0..50 | 571 | 0.0052 | 0.0067 | 1.3 | 1.42 | 4 |
| balanced | 0..50 | 1163 | 0.0108 | 0.0142 | 1.3 | 1.51 | 5 |
| balanced | 0..50 | 2257 | 0.0210 | 0.0270 | 1.3 | 1.44 | 5 |

