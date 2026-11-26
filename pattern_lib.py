"""
This file provides the pattern library used in this project.
It also provides utilities that can be used to check whether the 
root of a subject tree can be matched with one of the patterns
while returning the remaining nodes that should be connected to 
the pattern used. The utility returns all possible ways of matching
a pattern to the root of the tree.

"""

import subject


PATTERN_LIB = ["INV", "NAND2", "AND2", "NOR2", "NAND3",
               "AOI21", "OAI21", "XNOR2", "XOR2"]

PATTERN_AREA = {
    "INV":   2,
    "NAND2": 3,
    "AND2":  4,
    "NOR2":  3,
    "NAND3": 4,
    "AOI21": 4,
    "OAI21": 4,
    "XNOR2": 8,
    "XOR2":  8,
}

PATTERN_DELAY = {
    "INV":   1,
    "NAND2": 1,
    "AND2":  2,
    "NOR2":  2,
    "NAND3": 2,
    "AOI21": 2,
    "OAI21": 2,
    "XNOR2": 3,
    "XOR2":  3,
}


INV, AND = subject.INV, subject.AND2

PATTERN_TREE = {
    "INV":   (INV, "a"),
    "NAND2": (INV, (AND, "a", "b")),
    "AND2":  (AND, "a", "b"),
    "NOR2":  (AND, (INV, "a"), (INV, "b")),
    "NAND3": (INV, (AND, (AND, "a", "b"), "c")),
    "AOI21": (AND, (INV, "a"), (INV, (AND, "b", "c"))),
    "OAI21": (INV, (AND, (INV, (AND, (INV, "a"), (INV, "b"))), "c")),
    "XNOR2": (AND, (INV, (AND, "a", (INV, "b"))),
                    (INV, (AND, (INV, "a"), "b"))),
    "XOR2":  (INV, (AND, (INV, (AND, "a", (INV, "b"))),
                           (INV, (AND, (INV, "a"), "b")))),
}


def _match(tree, pat, sig, binding):
    """Return a list of every binding (pattern input -> subject signal) that extends
    binding and makes pat match the subject tree rooted at sig.
    An empty list means no match."""
    if isinstance(pat, str):                      
        if pat not in binding:
            return [{**binding, pat: sig}]
        if binding[pat] == sig and tree.is_input(sig):
            return [binding]                     
        return []
    if tree.kind(sig) != pat[0]:                 
        return []
    kids = tree.children(sig)
    if pat[0] == INV:
        return _match(tree, pat[1], kids[0], binding)
    results = []
    for p0, p1 in ((pat[1], pat[2]), (pat[2], pat[1])):
        for b in _match(tree, p0, kids[0], binding):
            results += _match(tree, p1, kids[1], b)
    return results


def match(tree, pattern, node=None):
    """Can pattern replace the subject tree at node?
    Returns a tuple (matched, ways). ways has one entry per way the pattern fits, and each
    entry lists the subject signals (nodes or primary inputs) that connect to the
    pattern's inputs, ordered a, b, c. ways is empty when matched is False.
    """
    if node is None:
        node = tree.root
    ways = []
    for binding in _match(tree, PATTERN_TREE[pattern], node, {}):
        inputs = [binding[v] for v in sorted(binding)]
        if sorted(inputs) not in [sorted(w) for w in ways]:
            ways.append(inputs)
    return len(ways) > 0, ways


