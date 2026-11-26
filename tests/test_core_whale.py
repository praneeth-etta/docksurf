"""The `~` whale's frames: themed, same size, valid markup."""

import unittest

from rich.text import Text

from docksurf_py.core.render.palette import TIDE_PALETTE, Palette
from docksurf_py.core.render.whale import FRAME_LINES, FRAME_WIDTH, whale_frames
from docksurf_py.tui.themes import DOCKSURF_FOREST, palette_from_theme


class WhaleFrameTests(unittest.TestCase):
    def test_every_frame_has_the_same_height(self) -> None:
        frames = whale_frames(TIDE_PALETTE)
        self.assertEqual(len(frames), 6)
        for frame in frames:
            self.assertEqual(len(frame.split("\n")), FRAME_LINES)

    def test_frames_parse_and_fit_the_box(self) -> None:
        for frame in whale_frames(TIDE_PALETTE):
            plain = Text.from_markup(frame).plain
            self.assertLessEqual(
                max(len(line) for line in plain.split("\n")), FRAME_WIDTH
            )

    def test_no_role_tag_or_fixed_colour_is_left_in_a_frame(self) -> None:
        for frame in whale_frames(TIDE_PALETTE):
            for leftover in ("[water]", "[whale]", "[spray]", "[bold mark]", "blue"):
                self.assertNotIn(leftover, frame)

    def test_colours_come_from_the_palette(self) -> None:
        breach = whale_frames(TIDE_PALETTE)[3]
        self.assertIn(TIDE_PALETTE.strong, breach)
        self.assertIn(TIDE_PALETTE.accent, breach)

    def test_the_frames_follow_the_theme(self) -> None:
        forest: Palette = palette_from_theme(DOCKSURF_FOREST)
        self.assertNotEqual(whale_frames(forest), whale_frames(TIDE_PALETTE))
        self.assertIn(forest.accent, whale_frames(forest)[3])
