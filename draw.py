"""Draw a cover as an SVG picture (support code: `run.py draw FILE MAPPING`).

FILE is the subject tree and MAPPING is the output of `run.py map` or `run.py delay`.
The picture shows:

  * the subject tree with the root at the top; every node is a box labelled with its
    name and type (INV/AND2), and every primary-input leaf is an oval with its name
    (an input that feeds several leaves is drawn once per leaf) and, when any input
    has an .arrival, its arrival time;
  * the cover: each gate's nodes are filled in its pattern's colour and joined by thick
    edges; thin grey edges connect a gate to its inputs; the gate's root node carries a
    header with the pattern name and the gate's output arrival time t;
  * a title with the total area and the root arrival, and a legend of the patterns used.

The cover is recovered from MAPPING alone: each listed node is a gate root, and every
other node belongs to the gate of its nearest listed ancestor.  Each gate is checked
against its pattern with pattern_lib.match; a gate that does not fit, or an AREA line
that disagrees with the gates, gives a warning on standard error (the picture is still
drawn).  The layout gives each leaf its own column, left to right in file order, and
centres each node over its children; it is iterative, so deep trees are fine.
"""

import os
import sys
from xml.sax.saxutils import escape

import pattern_lib

SLOT = 80          # horizontal space per leaf
LEVEL = 92         # vertical space per tree level
BOX_W, BOX_H = 64, 34
HEAD_H = 16        # pattern header above a gate's root box
MARGIN = 30

COLOURS = {        # one colour per library pattern
    "INV":   "#4e79a7",
    "NAND2": "#f28e2b",
    "AND2":  "#e15759",
    "NOR2":  "#76b7b2",
    "NAND3": "#59a14f",
    "AOI21": "#edc948",
    "OAI21": "#b07aa1",
    "XNOR2": "#ff9da7",
    "XOR2":  "#9c755f",
}
EDGE = "#8a8a8a"
INK = "#1f1f1f"
MUTED = "#5f5f5f"


class MappingError(ValueError):
    pass


def parse_mapping(text):
    """Read the output of map/delay: returns (delay or None, area, [(pattern, node)])."""
    delay, area, gates = None, None, []
    for lineno, line in enumerate(text.splitlines(), 1):
        tok = line.split()
        if not tok:
            continue
        if len(tok) != 2:
            raise MappingError(f"line {lineno}: expected two fields, got '{line.strip()}'")
        key, value = tok
        if key in ("DELAY", "AREA"):
            try:
                number = int(value)
            except ValueError:
                raise MappingError(f"line {lineno}: {key} '{value}' is not an integer") from None
            if key == "DELAY":
                delay = number
            else:
                area = number
        elif key in pattern_lib.PATTERN_AREA:
            gates.append((key, value))
        else:
            raise MappingError(f"line {lineno}: unknown pattern '{key}'")
    if area is None:
        raise MappingError("no AREA line")
    if not gates:
        raise MappingError("no gates listed")
    return delay, area, gates


def _layout(tree):
    """Preorder list of drawn items, left to right.  Each item is a dict with
    id, signal, kind ('node' or 'input'), parent (item id or None), depth, children, x, y."""
    items, order = {}, []
    leaf = 0
    stack = [(tree.root, None, 0)]
    while stack:
        sig, parent, depth = stack.pop()
        kind = "node" if tree.is_node(sig) else "input"
        iid = sig if kind == "node" else f"{sig}@{len(order)}"
        item = {"id": iid, "signal": sig, "kind": kind, "parent": parent,
                "depth": depth, "children": [], "x": 0.0, "y": depth * LEVEL}
        items[iid] = item
        order.append(iid)
        if parent is not None:
            items[parent]["children"].append(iid)
        if kind == "input":
            item["x"] = leaf * SLOT
            leaf += 1
        else:
            for c in reversed(tree.children(sig)):
                stack.append((c, iid, depth + 1))
    for iid in reversed(order):                     # children before parents
        it = items[iid]
        if it["children"]:
            xs = [items[c]["x"] for c in it["children"]]
            it["x"] = (min(xs) + max(xs)) / 2
    return items, order, leaf


def _text_colour(hex_colour):
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return INK if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55 else "#ffffff"


def draw_svg(tree, mapping_text, title_name="", warn=None):
    """The SVG text for a cover.  warn(message) is called for each consistency problem."""
    warn = warn or (lambda m: None)
    delay_line, area, gate_list = parse_mapping(mapping_text)

    gates = {}
    for pattern, node in gate_list:
        if not tree.is_node(node):
            raise MappingError(f"gate '{node}' is not a node of the subject tree")
        if node in gates:
            raise MappingError(f"node '{node}' is listed twice")
        gates[node] = pattern
    if tree.root not in gates:
        raise MappingError(f"the root '{tree.root}' is not a gate")

    items, order, n_leaves = _layout(tree)

    # Which gate covers each node: the nearest listed node at or above it.
    group = {}
    for iid in order:
        it = items[iid]
        if it["kind"] == "node":
            group[iid] = iid if iid in gates else group[it["parent"]]

    # Inputs of each gate: the signals just below its nodes that are not in it.
    gate_inputs = {g: [] for g in gates}
    for iid in order:
        it = items[iid]
        if it["kind"] == "node":
            for c in it["children"]:
                ci = items[c]
                if ci["kind"] == "input" or group[c] != group[iid]:
                    gate_inputs[group[iid]].append(ci["signal"])

    for g, pattern in gates.items():
        _, ways = pattern_lib.match(tree, pattern, g)
        if not any(set(w) == set(gate_inputs[g]) for w in ways):
            warn(f"gate {pattern} at {g} does not match its pattern up to the next gates")
    total = sum(pattern_lib.PATTERN_AREA[p] for p in gates.values())
    if total != area:
        warn(f"AREA {area} differs from the sum of the gate areas, {total}")

    # Output arrival of every gate.
    arrival = {}
    for iid in reversed(order):
        if iid in gates:
            ins = [arrival[s] if s in gates else tree.arrival[s] for s in gate_inputs[iid]]
            arrival[iid] = pattern_lib.PATTERN_DELAY[gates[iid]] + max(ins)
    root_arrival = arrival[tree.root]
    if delay_line is not None and delay_line != root_arrival:
        warn(f"DELAY {delay_line} differs from the root arrival of the gates, {root_arrival}")

    # ---- header: title and legend ----
    tree_w = max(1, n_leaves) * SLOT
    mode = "timing mode" if delay_line is not None else "area mode"
    title = (f"Total area {area}, root arrival {root_arrival} ({mode})"
             + (f": {title_name}" if title_name else ""))
    used = sorted(set(gates.values()), key=list(pattern_lib.PATTERN_LIB).index)
    count = {p: sum(1 for q in gates.values() if q == p) for p in used}
    entries = [(p, f"{p} x{count[p]}  (area {pattern_lib.PATTERN_AREA[p]}, "
                   f"delay {pattern_lib.PATTERN_DELAY[p]})") for p in used]
    entries.append(("input", "primary input"))
    entries.append(("thick", "inside one pattern"))
    entries.append(("thin", "gate input"))

    width = max(tree_w, 640) + 2 * MARGIN
    legend, x, row = [], 0, 0
    for kind, label in entries:
        w = 30 + 7 * len(label) + 24
        if x and x + w > width - 2 * MARGIN:
            x, row = 0, row + 1
        legend.append((kind, label, x, row))
        x += w
    top = MARGIN + 34 + (row + 1) * 24 + 20 + HEAD_H
    depth = max(it["depth"] for it in items.values())
    height = top + depth * LEVEL + BOX_H + 14 + MARGIN
    ox = MARGIN + (width - 2 * MARGIN - tree_w) / 2 + SLOT / 2

    def pos(it):
        return ox + it["x"], top + it["y"]

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
           f'viewBox="0 0 {width:.0f} {height:.0f}" font-family="Helvetica, Arial, sans-serif">',
           f"<title>{escape(title)}</title>",
           f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="#ffffff"/>',
           f'<text x="{MARGIN}" y="{MARGIN + 16}" font-size="18" font-weight="bold" '
           f'fill="{INK}">{escape(title)}</text>']

    ly = MARGIN + 34
    for kind, label, lx, row in legend:
        x0, y0 = MARGIN + lx, ly + row * 24
        if kind in COLOURS:
            out.append(f'<rect x="{x0}" y="{y0}" width="22" height="14" rx="3" '
                       f'fill="{COLOURS[kind]}" fill-opacity="0.25" stroke="{COLOURS[kind]}" '
                       f'stroke-width="2"/>')
        elif kind == "input":
            out.append(f'<ellipse cx="{x0 + 11}" cy="{y0 + 7}" rx="11" ry="7" fill="#f2f2f2" '
                       f'stroke="{EDGE}"/>')
        elif kind == "thick":
            out.append(f'<line x1="{x0}" y1="{y0 + 7}" x2="{x0 + 22}" y2="{y0 + 7}" '
                       f'stroke="{INK}" stroke-width="4"/>')
        else:
            out.append(f'<line x1="{x0}" y1="{y0 + 7}" x2="{x0 + 22}" y2="{y0 + 7}" '
                       f'stroke="{EDGE}" stroke-width="1.3"/>')
        out.append(f'<text x="{x0 + 30}" y="{y0 + 12}" font-size="12" '
                   f'fill="{MUTED}">{escape(label)}</text>')

    # ---- edges (drawn first, under the boxes) ----
    for iid in order:
        it = items[iid]
        if it["kind"] != "node":
            continue
        px, py = pos(it)
        for c in it["children"]:
            ci = items[c]
            cx, cy = pos(ci)
            if ci["kind"] == "input":
                cy -= 13
            else:
                cy -= BOX_H / 2 + (HEAD_H if c in gates else 0)
            if ci["kind"] == "node" and group[c] == group[iid]:
                colour = COLOURS[gates[group[iid]]]
                out.append(f'<line x1="{px:.1f}" y1="{py + BOX_H / 2:.1f}" x2="{cx:.1f}" '
                           f'y2="{cy:.1f}" stroke="{colour}" stroke-width="5" '
                           f'stroke-linecap="round"/>')
            else:
                out.append(f'<line x1="{px:.1f}" y1="{py + BOX_H / 2:.1f}" x2="{cx:.1f}" '
                           f'y2="{cy:.1f}" stroke="{EDGE}" stroke-width="1.3"/>')

    # ---- nodes and leaves ----
    show_input_times = any(tree.arrival.values())   # only when some input arrives late
    for iid in order:
        it = items[iid]
        x, y = pos(it)
        name = escape(it["signal"])
        if it["kind"] == "input":
            out.append(f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="24" ry="13" fill="#f2f2f2" '
                       f'stroke="{EDGE}"/>')
            out.append(f'<text x="{x:.1f}" y="{y + 4:.1f}" font-size="12" text-anchor="middle" '
                       f'fill="{INK}">{name}</text>')
            if show_input_times:
                out.append(f'<text x="{x:.1f}" y="{y + 27:.1f}" font-size="10" '
                           f'text-anchor="middle" fill="{MUTED}">t={tree.arrival[it["signal"]]}'
                           f'</text>')
            continue
        pattern = gates[group[iid]]
        colour = COLOURS[pattern]
        root = iid in gates
        out.append(f'<rect x="{x - BOX_W / 2:.1f}" y="{y - BOX_H / 2:.1f}" width="{BOX_W}" '
                   f'height="{BOX_H}" rx="5" fill="{colour}" fill-opacity="0.22" '
                   f'stroke="{colour}" stroke-width="{3 if root else 1.5}"/>')
        out.append(f'<text x="{x:.1f}" y="{y - 2:.1f}" font-size="12" font-weight="bold" '
                   f'text-anchor="middle" fill="{INK}">{name}</text>')
        out.append(f'<text x="{x:.1f}" y="{y + 12:.1f}" font-size="10" text-anchor="middle" '
                   f'fill="{MUTED}">{escape(tree.kind(iid))}</text>')
        if root:
            hy = y - BOX_H / 2 - HEAD_H
            out.append(f'<rect x="{x - BOX_W / 2:.1f}" y="{hy:.1f}" width="{BOX_W}" '
                       f'height="{HEAD_H}" rx="4" fill="{colour}"/>')
            out.append(f'<text x="{x:.1f}" y="{hy + 12:.1f}" font-size="10" font-weight="bold" '
                       f'text-anchor="middle" fill="{_text_colour(colour)}">'
                       f'{escape(pattern)} t={arrival[iid]}</text>')

    out.append("</svg>")
    return "\n".join(out) + "\n"


def draw_files(tree_path, mapping_path, warn=None):
    import subject
    tree = subject.parse_file(tree_path)
    with open(mapping_path) as f:
        text = f.read()
    return draw_svg(tree, text, os.path.basename(tree_path), warn)


if __name__ == "__main__":
    sys.stdout.write(draw_files(sys.argv[1], sys.argv[2],
                                lambda m: print(f"draw.py: warning: {m}", file=sys.stderr)))
