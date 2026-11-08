"""Parser for the text printed by bpy.types.WindowManager.print_undo_steps() (Blender 5.1).

Example:
    Undo 2 Steps (*: active, #=applied, M=memfile-active, S=skip)
    [    ]   0 {000001FE79435E88} type='Global Undo', name='Original'
    [* M ]   1 {000001FE78D82288} type='Global Undo', name='Move'
"""
import re

_LINE = re.compile(r"^\[(?P<flags>[^\]]*)\]\s+(?P<idx>\d+)\s+\{(?P<addr>[0-9A-Fa-fx]+)\}\s+"
                   r"type='(?P<type>[^']*)',\s+name='(?P<name>.*)'\s*$")


class UndoParseError(ValueError):
    pass


def parse_undo_steps(text):
    """Returns (steps, active) where steps is a list of (addr, type, name).

    Raises UndoParseError when the text does not look like the expected format, so callers
    can fall back instead of acting on garbage.
    """
    steps, active = [], None
    saw_header = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("Undo ") and "Steps" in line:
            saw_header = True
            steps, active = [], None        # keep only the last printout
            continue
        if not line.startswith("["):
            continue
        m = _LINE.match(line)
        if not m:
            raise UndoParseError(f"unrecognized undo line: {line[:80]!r}")
        if int(m.group("idx")) != len(steps):
            raise UndoParseError("undo step indices are not consecutive")
        steps.append((m.group("addr"), m.group("type"), m.group("name")))
        if "*" in m.group("flags"):
            active = len(steps) - 1
    if not saw_header:
        raise UndoParseError("no undo header found")
    if steps and active is None:
        raise UndoParseError("no active undo step marked")
    return steps, active
