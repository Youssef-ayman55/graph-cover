"""Generate random subject trees in the Option 5 input format (input generator).

Two shapes:

* deep (default): grown bottom-up from a small pool of signals; each new gate usually
  takes one of the newest unused nodes, so the tree is long and thin (depth about n/2).
* balanced: first a layer of leaf gates on primary inputs only, then gates are taken
  first-in first-out from a queue, like a tournament, so the depth grows with log n
  (about 30 at a million nodes).

In both, primary inputs can feed any number of leaves (with --read-once each leaf gets
an input of its own, so the function cannot collapse to a constant), and a node is used once, so
every node has one parent.  With probability --motif a step adds a whole XOR or XNOR of
two primary inputs (8 nodes) instead of one gate, so the XOR2/XNOR2 patterns can match.
The tree may come out a few nodes larger than asked for.  Generation is linear in n.

    python experiments/gen_trees.py --nodes 500 --inputs 8 --seed 1 > tree.txt
    python experiments/gen_trees.py --nodes 1000000 --shape balanced > big.txt
    python experiments/gen_trees.py --nodes 500 --arrivals 10 ...   (random .arrival 0..10)
"""

import argparse
import random
import sys
from collections import deque


def random_tree(n_nodes, n_inputs, seed, p_inv=0.4, p_motif=0.05, max_arrival=0,
                shape="deep", read_once=False):
    """Return the text of a random tree with about n_nodes nodes.  With read_once, every
    leaf (and every XOR motif) gets primary inputs of its own and n_inputs is ignored, so
    the tree's function cannot collapse to a constant."""
    rng = random.Random(seed)
    inputs = [f"x{i}" for i in range(n_inputs)]
    if read_once:
        inputs, n_inputs = [], 2

    def leaf():
        if read_once:
            inputs.append(f"x{len(inputs)}")
            return inputs[-1]
        return rng.choice(inputs)

    def two_leaves():
        return (leaf(), leaf()) if read_once else rng.sample(inputs, 2)
    lines = []
    count = 0

    def new(kind, *kids):
        nonlocal count
        name = f"n{count}"
        count += 1
        lines.append(f".node {name} {kind} {' '.join(kids)}")
        return name

    def motif():
        a, b = two_leaves()
        # AND2(INV(AND2(a, INV b)), INV(AND2(INV a, b))) is XNOR; one more INV gives XOR.
        left = new("INV", new("AND2", a, new("INV", b)))
        right = new("INV", new("AND2", new("INV", a), b))
        top = new("AND2", left, right)
        return new("INV", top) if rng.random() < 0.5 else top

    if shape == "deep":
        pool = []                   # unused nodes

        def pick():
            # Prefer an unused node, so the tree grows instead of staying a forest.
            if pool and rng.random() < 0.75:
                i = rng.randrange(len(pool))
                pool[i], pool[-1] = pool[-1], pool[i]
                return pool.pop()
            return leaf()

        while count < n_nodes:
            if n_inputs >= 2 and rng.random() < p_motif:
                pool.append(motif())
            elif rng.random() < p_inv:
                pool.append(new("INV", pick()))
            else:
                pool.append(new("AND2", pick(), pick()))
        while len(pool) > 1:
            pool.append(new("AND2", pool.pop(rng.randrange(len(pool))),
                            pool.pop(rng.randrange(len(pool)))))
        root = pool[0]

    elif shape == "balanced":
        # Leaf layer of width w; each later AND2 merges two queue entries into one and
        # each later INV adds one node, so the total is about w (2 - p_inv) / (1 - p_inv).
        w = max(1, round(n_nodes * (1 - p_inv) / (2 - p_inv)))
        queue = deque()
        while len(queue) < w:
            if n_inputs >= 2 and rng.random() < p_motif:
                queue.append(motif())
            elif rng.random() < p_inv:
                queue.append(new("INV", leaf()))
            else:
                queue.append(new("AND2", leaf(), leaf()))
        while len(queue) > 1:
            if rng.random() < p_inv:
                queue.append(new("INV", queue.popleft()))
            else:
                a = queue.popleft()
                queue.append(new("AND2", a, queue.popleft()))
        root = queue[0]
    else:
        raise ValueError(f"unknown shape '{shape}'")

    head = [f"# random {shape} tree: seed {seed}, {count} nodes, {len(inputs)} inputs"
            + (" (read-once)" if read_once else ""),
            ".inputs " + " ".join(inputs)]
    if max_arrival:
        head += [f".arrival {x} {rng.randint(0, max_arrival)}" for x in inputs]
    return "\n".join(head + lines + [f".root {root}"]) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--nodes", type=int, required=True)
    ap.add_argument("--inputs", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--shape", choices=["deep", "balanced"], default="deep")
    ap.add_argument("--inv", type=float, default=0.4, help="share of single-gate steps that are INV")
    ap.add_argument("--motif", type=float, default=0.05, help="chance of an XOR/XNOR motif per step")
    ap.add_argument("--arrivals", type=int, default=0, help="random .arrival times 0..N (0: none)")
    ap.add_argument("--read-once", action="store_true", help="every leaf gets inputs of its own")
    a = ap.parse_args(argv)
    sys.stdout.write(random_tree(a.nodes, a.inputs, a.seed, a.inv, a.motif, a.arrivals, a.shape,
                                 a.read_once))
    return 0


if __name__ == "__main__":
    sys.exit(main())
