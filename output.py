"""Format a cover as the text the handout asks for (support code: printing output).

Area mode (`run.py map`):            Timing mode (`run.py delay`):
    AREA n                               DELAY d
    PATTERN node                         AREA n
    ...                                  PATTERN node
                                         ...

One `PATTERN node` line per gate of the cover, named by the subject node at the
pattern's root; the lines are sorted in plain string order (Python sorted()).
"""


def cover_lines(cover):
    """The sorted 'PATTERN node' lines of a cover.

    cover.nodes[gate] = (pattern, [input signals]), as returned by dp_cover.area_cover.
    """
    return sorted(f"{pattern} {gate}" for gate, (pattern, _inputs) in cover.nodes.items())


def format_cover(area, cover, delay=None):
    """The full output text, ending in a newline.  Give delay for timing mode."""
    head = [] if delay is None else [f"DELAY {delay}"]
    return "\n".join(head + [f"AREA {area}"] + cover_lines(cover)) + "\n"
