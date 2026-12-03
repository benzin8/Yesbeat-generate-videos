import hashlib
import unittest
from dataclasses import replace

import numpy as np
from PIL import Image, ImageDraw

from main import PROJECT_ROOT
from yb_video.mix_loader import discover_Preset_mixes
from yb_video.scene_composer import CARD_X, CARD_Y, prepare_scene, render_timer_rgba
from yb_video.video_renderer import (
    FX_H, FX_W, FX_PRESETS, VIDEO_H, VIDEO_W, _apply_glitch_slices,
    _compose_frame, _draw_style_fx, render_single_preview_frame,
)


NEW_STYLES = ("lasers", "orbit", "aurora", "warp", "synthwave", "glitch")


class EffectsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mix = discover_Preset_mixes(PROJECT_ROOT)[0]
        cls.scene = prepare_scene(mix.folder / "ai_bg.png", mix.cover_path)

    def test_all_presets_render_distinct_full_hd_previews(self):
        hashes = set()
        for key in FX_PRESETS:
            with self.subTest(preset=key):
                frame = render_single_preview_frame(self.scene, key)
                self.assertEqual(frame.shape, (VIDEO_H, VIDEO_W, 3))
                self.assertEqual(frame.dtype, np.uint8)
                hashes.add(hashlib.sha256(frame.tobytes()).hexdigest())
        self.assertEqual(len(hashes), len(FX_PRESETS))

    def style_layer(self, style, time, bass, high):
        image = Image.new("RGBA", (FX_W, FX_H))
        _draw_style_fx(ImageDraw.Draw(image), time, bass, high,
                       np.linspace(0.1, 0.9, 44), (60, 220, 255), (240, 40, 180), style)
        return np.asarray(image)

    def test_every_style_moves_during_quiet_music_and_reacts_to_energy(self):
        for style in NEW_STYLES:
            with self.subTest(style=style):
                quiet = self.style_layer(style, 0.3, 0, 0)
                later = self.style_layer(style, 1.8, 0, 0)
                loud = self.style_layer(style, 0.3, 0.95, 0.9)
                self.assertFalse(np.array_equal(quiet, later))
                self.assertFalse(np.array_equal(quiet, loud))

    def test_cover_interior_stays_readable_above_different_effects(self):
        frames = []
        for style in ("lasers", "orbit", "glitch"):
            preset = replace(FX_PRESETS["minimal"], style=style, zoom_strength=0,
                             card_float_px=0, glare_strength=0, rgb_split_px=0)
            frames.append(_compose_frame(
                self.scene, 0.5, 0, 0.8, 0.7, np.ones(16), np.ones(44),
                [], None, render_timer_rgba(0), preset,
            ))
        crop = (slice(CARD_Y + 120, CARD_Y + 280), slice(CARD_X + 80, CARD_X + 300))
        for frame in frames[1:]:
            np.testing.assert_array_equal(frames[0][crop], frame[crop])

    def test_glitch_changes_background_only_when_bass_is_present(self):
        frame = np.broadcast_to(np.arange(VIDEO_W, dtype=np.uint16)[None, :, None] % 256,
                                (VIDEO_H, VIDEO_W, 3)).astype(np.uint8).copy()
        quiet = frame.copy()
        _apply_glitch_slices(quiet, 0.5, 0.1)
        np.testing.assert_array_equal(frame, quiet)
        loud = frame.copy()
        _apply_glitch_slices(loud, 0.5, 0.9)
        self.assertFalse(np.array_equal(frame, loud))


if __name__ == "__main__":
    unittest.main()
