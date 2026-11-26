"""whale.py — the `~` easter egg's frames: a whale breaching, as Rich markup.

Pure: the colours come from the `Palette`, so the sea follows the theme
(`M`). Every frame has `FRAME_LINES` lines so the box never resizes as the
animation cycles.
"""

from docksurf_py.core.render.palette import Palette, blend

FRAME_LINES = 11
FRAME_WIDTH = 60

# The art is written with role tags — [water] [whale] [spray] [mark] — which
# `whale_frames` swaps for the palette's colours. Lines that end in a
# backslash keep a trailing space so it can't escape the closing tag.
#
# Story: calm water -> a tail-tip breaks the surface -> the fluke spreads
# into a full breach (with the wordmark + spray, held) -> sinks back through
# the same shape -> splash rings -> back to calm.
_CALM = (
    "\n" * 8
    + "  [water]~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + " [water]~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + "[water]~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~[/]"
)

_TIP = (
    "\n" * 6
    + "[whale]                           /\\ [/]\n"
    + "[whale]                          /  \\ [/]\n"
    + "  [water]~~~~~~~~~~~~~~~~~~~~~~~~    ~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + " [water]~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + "[water]~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~[/]"
)

_LOBES = (
    "\n" * 3
    + "[whale]                  __          __[/]\n"
    + "[whale]                 /  \\        /  \\ [/]\n"
    + "[whale]                |    \\      /    |[/]\n"
    + "[whale]                 \\    \\    /    /[/]\n"
    + "[whale]                  \\    `--`    /[/]\n"
    + "  [water]~~~~~~~~~~~~~~~~~\\    ||    /~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + " [water]~~~~~~~~~~~~~~~~~~~~\\  ||  /~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + "[water]~~~~~~~~~~~~~~~~~~~~~~~\\||/~~~~~~~~~~~~~~~~~~~~~~~~~~[/]"
)

_BREACH = (
    "[spray]     '        .                        .        ' [/]\n"
    + "[bold mark]                       DOCKSURF                     [/]\n"
    + "[spray]          .       '            '        .          [/]\n"
    + "[whale]                  __          __[/]\n"
    + "[whale]                 /  \\   '    /  \\   .[/]\n"
    + "[whale]                |    \\      /    |[/]\n"
    + "[whale]                 \\    \\    /    /[/]\n"
    + "[whale]                  \\    `--`    /[/]\n"
    + "  [water]~~~~~~~~~~~~~~~~~\\    ||    /~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + " [water]~~~~~~~~~~~~~~~~~~~~\\  ||  /~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + "[water]~~~~~~~~~~~~~~~~~~~~~~~\\||/~~~~~~~~~~~~~~~~~~~~~~~~~~[/]"
)

_SPLASH = (
    "\n" * 7
    + "[spray]                    .   ·    .[/]\n"
    + "  [water]~~~~~~~~~~~~~~~~( ~~~~~~ )~~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + " [water]~~~~~~~~~~~~~~~~~( ~~~~~~~~ )~~~~~~~~~~~~~~~~~~~~~~[/]\n"
    + "[water]~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~[/]"
)

_TEMPLATES = (_CALM, _TIP, _LOBES, _BREACH, _LOBES, _SPLASH)


def whale_frames(p: Palette) -> tuple[str, ...]:
    """The animation's frames, in play order, coloured from `p`."""
    tags = {
        "[water]": f"[{blend(p.primary, p.background, 0.75)}]",
        "[whale]": f"[{p.strong}]",
        "[spray]": f"[{p.accent}]",
        "[bold mark]": f"[bold {p.accent}]",
    }
    frames = []
    for template in _TEMPLATES:
        frame = template
        for tag, colour in tags.items():
            frame = frame.replace(tag, colour)
        frames.append(frame)
    return tuple(frames)
