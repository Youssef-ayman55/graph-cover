"""Read a subject tree file (Option 5 input format) into a SubjectTree.

Format (whitespace-separated tokens, '#' starts a comment to the end of the line):

    .inputs a b c ...
    .arrival a 3                 optional, default 0
    .node NAME INV CHILD
    .node NAME AND2 CHILD1 CHILD2
    .root NAME

Parsing reads the whole file first and only then checks references, so a node may
use a child that is defined later in the file.  Any malformed input raises
ParseError with the line number where the problem was found.
"""

from collections import deque
from dataclasses import dataclass, field

INV = "INV"
AND2 = "AND2"
ARITY = {INV: 1, AND2: 2}


class ParseError(ValueError):
    pass


@dataclass
class SubjectTree:
    inputs: list = field(default_factory=list)    # primary inputs, in file order
    nodes: dict = field(default_factory=dict)     # name -> (type, (child, ...))
    root: str = ""
    arrival: dict = field(default_factory=dict)   # input -> arrival time (every input present)

    def is_input(self, name):
        return name in self._input_set

    def is_node(self, name):
        return name in self.nodes

    def kind(self, name):
        """'INV' or 'AND2' for a node; None for a primary input."""
        return self.nodes[name][0] if name in self.nodes else None

    def children(self, name):
        """Child signals of a node; () for a primary input."""
        return self.nodes[name][1] if name in self.nodes else ()

    def postorder(self):
        """Every node name, children before parents, root last.

        Iterative, so a deep chain (e.g. 1000 INVs) does not hit Python's recursion limit.
        """
        order = []
        stack = [(self.root, False)]
        while stack:
            name, expanded = stack.pop()
            if expanded:
                order.append(name)
                continue
            stack.append((name, True))
            for c in reversed(self.children(name)):
                if c in self.nodes:
                    stack.append((c, False))
        return order

    def levelorder(self):
        """Every node name, level by level from the root (breadth-first).

        Within a level, nodes appear left to right: a node's children in the order the
        file lists them (CHILD1 before CHILD2).  Primary inputs are not nodes and are
        left out, as in postorder().  Example: root a with children b and c -> [a, b, c].
        """
        order = []
        queue = deque([self.root])
        while queue:
            name = queue.popleft()
            order.append(name)
            for c in self.children(name):
                if c in self.nodes:
                    queue.append(c)
        return order

    def __post_init__(self):
        self._input_set = set(self.inputs)


def _tokens(text):
    """Yield (token, line_number), with comments removed."""
    for lineno, line in enumerate(text.splitlines(), 1):
        for tok in line.split("#", 1)[0].split():
            yield tok, lineno


def parse_text(text):
    toks = list(_tokens(text))
    pos = 0

    def take(what, line):
        nonlocal pos
        if pos >= len(toks) or toks[pos][0].startswith("."):
            raise ParseError(f"line {line}: expected {what}")
        tok = toks[pos][0]
        pos += 1
        return tok

    inputs, input_set = [], set()
    nodes, node_line = {}, {}
    arrival, arrival_line = {}, {}
    root, root_line = None, 0

    while pos < len(toks):
        tok, line = toks[pos]
        pos += 1
        if tok == ".inputs":
            while pos < len(toks) and not toks[pos][0].startswith("."):
                name = toks[pos][0]
                pos += 1
                if name in input_set:
                    raise ParseError(f"line {line}: input '{name}' declared twice")
                inputs.append(name)
                input_set.add(name)
        elif tok == ".arrival":
            name = take("an input name after .arrival", line)
            value = take(f"an arrival time for '{name}'", line)
            try:
                t = int(value)
            except ValueError:
                raise ParseError(f"line {line}: arrival time '{value}' is not an integer") from None
            if name in arrival:
                raise ParseError(f"line {line}: arrival of '{name}' given twice")
            arrival[name], arrival_line[name] = t, line
        elif tok == ".node":
            name = take("a node name after .node", line)
            kind = take(f"a type (INV or AND2) for node '{name}'", line)
            if kind not in ARITY:
                raise ParseError(f"line {line}: node '{name}' has unknown type '{kind}'")
            kids = tuple(take(f"child {i + 1} of {kind} node '{name}'", line)
                         for i in range(ARITY[kind]))
            if name in nodes:
                raise ParseError(f"line {line}: node '{name}' defined twice "
                                 f"(first on line {node_line[name]})")
            nodes[name], node_line[name] = (kind, kids), line
        elif tok == ".root":
            name = take("a node name after .root", line)
            if root is not None:
                raise ParseError(f"line {line}: .root given twice (first on line {root_line})")
            root, root_line = name, line
        else:
            raise ParseError(f"line {line}: unexpected token '{tok}'")

        # Anything left before the next directive is a stray token (e.g. a third AND2 child).
        if pos < len(toks) and not toks[pos][0].startswith("."):
            raise ParseError(f"line {toks[pos][1]}: unexpected token '{toks[pos][0]}'")

    # ---- cross-reference checks (whole file is read) ----
    for name in nodes:
        if name in input_set:
            raise ParseError(f"line {node_line[name]}: '{name}' is both an input and a node")

    parent = {}
    for name, (kind, kids) in nodes.items():
        for c in kids:
            if c in nodes:
                if c in parent and parent[c] == name:
                    raise ParseError(f"line {node_line[name]}: node '{name}' uses node '{c}' "
                                     f"twice; the subject must be a tree")
                if c in parent:
                    raise ParseError(f"line {node_line[name]}: node '{c}' has two parents "
                                     f"('{parent[c]}' and '{name}'); the subject must be a tree")
                parent[c] = name
            elif c not in input_set:
                raise ParseError(f"line {node_line[name]}: '{c}' is neither an input nor a node")

    if root is None:
        raise ParseError("no .root given")
    if root not in nodes:
        raise ParseError(f"line {root_line}: root '{root}' is not a node")
    if root in parent:
        raise ParseError(f"line {root_line}: root '{root}' has a parent ('{parent[root]}')")

    for name in arrival:
        if name not in input_set:
            raise ParseError(f"line {arrival_line[name]}: .arrival for '{name}', "
                             f"which is not a primary input")

    tree = SubjectTree(inputs=inputs, nodes=nodes, root=root,
                       arrival={a: arrival.get(a, 0) for a in inputs})

    # Every node must hang below the root (this also rules out cycles).
    reached = tree.postorder()
    if len(reached) != len(nodes):
        stray = sorted(set(nodes) - set(reached))
        raise ParseError(f"node(s) not below the root: {', '.join(stray)}")
    return tree


def parse_file(path):
    with open(path) as f:
        return parse_text(f.read())


if __name__ == "__main__":
    # Quick look at a file: python3 subject.py FILE
    import sys
    t = parse_file(sys.argv[1])
    print(f"inputs  {' '.join(t.inputs)}")
    print(f"arrival {' '.join(f'{a}={v}' for a, v in t.arrival.items())}")
    print(f"root    {t.root}")
    for n in t.postorder():
        kind, kids = t.nodes[n]
        print(f"  {n:6s} {kind:4s} {' '.join(kids)}")
