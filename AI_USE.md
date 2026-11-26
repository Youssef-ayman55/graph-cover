# AI use

Each row lists the date, tool, what was asked, and what was kept.

| Date | Tool | What was asked | What was kept |
|---|---|---|---|
| 2026-11-26 | Claude Code (Claude Opus 5.5) | Read the Option 5 handout and list what the intermediate checkpoint needs. To answer, it read the handout, `grade.py`'s core-case logic, `tests/manifest.json` and the four core test cases. Then create the repository folders. | The explanation of the checkpoint requirements. The empty `experiments/` and `tests/` folders and `git init` (no files, no commits). No code was written. |
| 2026-11-26 | Claude Code (Claude Opus 5.5) | Write the input parser (support code, "reading inputs"): `subject.py`, which reads a subject-tree file into a `SubjectTree` (inputs, nodes, root, arrival times, a post-order walk) and rejects malformed files with `ParseError`. It was tested on the six public inputs and 17 malformed or edge-case texts. | `subject.py`, kept after my review. The matcher, the cover and `run.py` are mine. |
| 2026-11-26 | Claude Code (Claude Opus 5.5) | Turn the parser checks into a test script (support code, "test scripts"): `tests/test_subject.py`, standard-library `unittest`, with 10 tests of valid inputs and 21 malformed texts that must raise `ParseError`. | `tests/test_subject.py`. |
| 2026-11-26 | Claude Code (Claude Opus 5.5) | Add a level-order (breadth-first) traversal to `SubjectTree`: `levelorder()` in `subject.py`, plus 4 new tests and a level-order check on the deep chain in `tests/test_subject.py`. | `levelorder()` and its tests. |
