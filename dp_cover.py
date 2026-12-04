"""
This file performs technology mapping on a AND2/INV tree by performing 
level-order bottom-up DP to get the minimum area cover.
During the evaluation of each node, it is treated as a subtree. 
All patterns in the pattern library are checked to see if 
they can be used at the root. If the pattern can be used, 
the total cost is found using the DP table.

The cost of a subtree is then defined by the update rule

DP[node] = min_i cost(P_i) + sum_j(DP[subtree_j])

"""

import pattern_lib
import subject


def area_cover(tree):
    """Find the minimum-area cover of tree.
    Returns (total_area, cover, signature). cover is a SubjectTree whose nodes are the
    chosen library gates, and each signal is another gate of the cover or a primary input.
    A gate is named after the subject node where its pattern's root sits.

    signature describes the cover as PATTERN(child signatures, sorted, comma-separated),
    leaving out primary inputs, e.g. "INV(NOR2())".  When several covers have the minimum
    area, the one with the smallest signature (compared with <) is chosen.

    """
    order = tree.levelorder()
    order.reverse()                 # leaves first, root last: children are solved first

    dp = {}
    area = {}
    sig = {}                        # sig[node] = signature of the best cover of node
    for name in tree.inputs:        
        area[name] = 0

    for node in order:
        for pattern in pattern_lib.PATTERN_LIB:
            matched, ways = pattern_lib.match(tree, pattern, node)
            if not matched:
                continue
            for inputs in ways:     # a pattern may fit in several ways: try each
                cost = pattern_lib.PATTERN_AREA[pattern]
                for signal in inputs:
                    cost += area[signal]
                kids = sorted(sig[s] for s in inputs if tree.is_node(s))
                signature = pattern + "(" + ",".join(kids) + ")"
                # Smaller area wins; on equal area, the smaller signature wins.
                if node not in area or (cost, signature) < (area[node], sig[node]):
                    area[node] = cost
                    sig[node] = signature
                    dp[node] = (pattern, inputs)

    return area[tree.root], _trace(tree, dp), sig[tree.root]


def delay_cover(tree):
    """Find the cover of tree with the minimum critical path delay, and among those the
    one with the smallest area, then the smallest signature.

    Each node keeps a table with one entry per arrival time it can have:

    table[node][t] = (area, signature, pattern, inputs, input_times)

    the best (area, signature) of a cover of the subtree at node whose output arrives at
    t, the pattern at its root, the signals connected to that pattern, and the arrival
    time chosen for each of those signals.  A primary input has one entry, at its
    arrival time from the file, with area 0.

    For a pattern P at node and a target arrival t, every input of P only has to arrive
    by t - delay(P); each input takes its smallest (area, signature) entry among those
    that arrive in time.  The root's smallest arrival is the critical path delay.

    Returns (delay, area, cover, signature); cover and signature are as in area_cover.
    """
    order = tree.levelorder()
    order.reverse()                 # leaves first, root last: children are solved first

    table = {}
    for name in tree.inputs:
        table[name] = {tree.arrival[name]: (0, "", None, None, None)}

    for node in order:
        table[node] = {}
        for pattern in pattern_lib.PATTERN_LIB:
            matched, ways = pattern_lib.match(tree, pattern, node)
            if not matched:
                continue
            d = pattern_lib.PATTERN_DELAY[pattern]
            for inputs in ways:
                # The output can only arrive when an input arrives, plus d.  Try each
                # such time that every input can meet.
                earliest = d + max(min(table[s]) for s in inputs)
                targets = set()
                for s in inputs:
                    for a in table[s]:
                        if d + a >= earliest:
                            targets.add(d + a)

                for t in targets:
                    cost = pattern_lib.PATTERN_AREA[pattern]
                    kids = []
                    times = []
                    for s in inputs:
                        a = _best_in_time(table[s], t - d)
                        cost += table[s][a][0]
                        times.append(a)
                        if tree.is_node(s):
                            kids.append(table[s][a][1])
                    signature = pattern + "(" + ",".join(sorted(kids)) + ")"
                    actual = d + max(times)         # may be earlier than the target
                    old = table[node].get(actual)
                    if old is None or (cost, signature) < (old[0], old[1]):
                        table[node][actual] = (cost, signature, pattern, inputs, times)

    root = tree.root
    delay = min(table[root])
    area, signature = table[root][delay][0], table[root][delay][1]

    # Trace: follow each child at the arrival time its parent chose for it.
    gates = {}
    stack = [(root, delay)]
    while stack:
        node, t = stack.pop()
        _, _, pattern, inputs, times = table[node][t]
        gates[node] = (pattern, inputs)
        for s, a in zip(inputs, times):
            if tree.is_node(s):             # primary inputs need no gate
                stack.append((s, a))

    cover = subject.SubjectTree(inputs=list(tree.inputs), nodes=gates,
                                root=root, arrival=dict(tree.arrival))
    return delay, area, cover, signature


def _best_in_time(entries, deadline):
    """The arrival time of the smallest (area, signature) entry that arrives by deadline."""
    best = None
    for a, entry in entries.items():
        if a <= deadline and (best is None or entry[:2] < entries[best][:2]):
            best = a
    return best


def _trace(tree, dp):
    """Follow dp down from the root and return the chosen gates as a SubjectTree."""
    gates = {}
    stack = [tree.root]
    while stack:
        node = stack.pop()
        gates[node] = dp[node]
        pattern, inputs = dp[node]
        for signal in inputs:
            if tree.is_node(signal):        # primary inputs need no gate
                stack.append(signal)

    return subject.SubjectTree(inputs=list(tree.inputs), nodes=gates,
                               root=tree.root, arrival=dict(tree.arrival))


