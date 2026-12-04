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

    # Trace the final tree
    gates = {}
    stack = [tree.root]
    while stack:
        node = stack.pop()
        gates[node] = dp[node]
        pattern, inputs = dp[node]
        for signal in inputs:
            if tree.is_node(signal):        # primary inputs need no gate
                stack.append(signal)

    cover = subject.SubjectTree(inputs=list(tree.inputs), nodes=gates,
                                root=tree.root, arrival=dict(tree.arrival))
    return area[tree.root], cover, sig[tree.root]


