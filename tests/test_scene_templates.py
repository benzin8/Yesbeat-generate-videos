import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication

import main
from yb_video.scene_composer import CoverPalette
from yb_video.scene_templates import ART_DIRECTIONS, generate_scene_template


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.mix = main.discover_Preset_mixes(main.PROJECT_ROOT)[0]

    def test_prompts_keep_layout_constraints_and_use_cover_colors(self):
        palette = CoverPalette((0, 0, 0), (1, 1, 1), "cover-cyan", "cover-amber")
        previous = None
        names = {values[0] for values in ART_DIRECTIONS.values()}
        for _ in range(100):
            template = generate_scene_template("Afro dance", "125 BPM", palette, previous)
            self.assertIn(template.name, names)
            self.assertNotEqual(template.name, previous)
            for text in ("cover-cyan", "cover-amber", "Afro dance", "125 BPM",
                         "y=28%..72%", "x=60%..100%", "NO text", "NO logos"):
                self.assertIn(text, template.prompt)
            self.assertLess(len(template.prompt), 8000)
            previous = template.name

    def make_window(self, output):
        # Exercise the actual Qt controls without rendering full-size previews or
        # contacting ProjectsFlow on the test machine.
        with patch.object(main, "OUTPUT_DIR", output), \
             patch.object(main, "discover_tokens", return_value=[]), \
             patch.object(main, "prepare_scene"), \
             patch.object(main, "render_single_preview_frame", return_value=np.zeros((36, 64, 3), dtype=np.uint8)):
            return main.MainWindow()

    def test_explicit_art_directions_change_medium_and_dominant_palette(self):
        palette = CoverPalette((0, 0, 0), (1, 1, 1), "cover-cyan", "cover-amber")
        prompts = []
        for key, (name, direction, subject) in ART_DIRECTIONS.items():
            template = generate_scene_template("Dance", "120 BPM", palette, style_key=key)
            self.assertEqual(template.name, name)
            self.assertIn(direction, template.prompt)
            self.assertIn(subject, template.prompt)
            self.assertIn("only as small accents", template.prompt)
            prompts.append(template.prompt)
        self.assertEqual(len(set(prompts)), len(ART_DIRECTIONS))

    def test_new_template_no_token_and_effect_changes_preserve_prompt(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            window = self.make_window(output)
            try:
                window.btn_new_template.click()
                prompt = window.prompt_edit.toPlainText()
                self.assertTrue(window.regen_ai_cb.isChecked())
                self.assertTrue(window.use_ai_cb.isChecked())
                with patch.object(main, "OUTPUT_DIR", output), \
                     patch.object(main, "prepare_scene"), \
                     patch.object(main, "render_single_preview_frame", return_value=np.zeros((36, 64, 3), dtype=np.uint8)):
                    window._on_fx_changed()
                self.assertEqual(prompt, window.prompt_edit.toPlainText())
                with patch.object(main, "discover_tokens", return_value=[]):
                    window._start_generation()
                self.assertIsNone(window.worker)
                self.assertIn("Токен", window.status_label.text())
            finally:
                window.close()

    def test_selecting_art_style_changes_prompt_and_requests_new_background(self):
        with tempfile.TemporaryDirectory() as temp:
            window = self.make_window(Path(temp))
            try:
                window.visual_style_combo.setCurrentIndex(window.visual_style_combo.findData("paper"))
                self.assertEqual(window.template_name, ART_DIRECTIONS["paper"][0])
                self.assertIn("cut-paper", window.prompt_edit.toPlainText())
                self.assertTrue(window.regen_ai_cb.isChecked())
            finally:
                window.close()

    def test_auto_template_changes_each_run_and_cached_mode_needs_no_token(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            window = self.make_window(output)
            try:
                with patch.object(main, "discover_tokens", return_value=["test-token"]), \
                     patch.object(main, "GenerationWorker") as worker:
                    worker.return_value.isRunning.return_value = False
                    window.auto_template_cb.setChecked(True)
                    window._start_generation()
                    first = worker.call_args.kwargs
                    window._start_generation()
                    second = worker.call_args.kwargs
                    self.assertNotEqual(first["template_name"], second["template_name"])
                    self.assertNotEqual(first["prompt"], second["prompt"])
                    self.assertTrue(second["force_new_ai"])
                    self.assertEqual(worker.return_value.start.call_count, 2)
                window.worker = None
                window.auto_template_cb.setChecked(False)
                window.regen_ai_cb.setChecked(False)
                with patch.object(main, "discover_tokens", return_value=[]), \
                     patch.object(main, "GenerationWorker") as worker:
                    window._start_generation()
                    worker.return_value.start.assert_called_once()
            finally:
                window.worker = None
                window.close()

    def test_worker_archives_multiple_videos_and_prompts_without_api(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            failures = []
            videos = []

            def render(**kwargs):
                kwargs["output_mp4"].write_bytes(b"mock video")

            with patch.object(main, "OUTPUT_DIR", output), \
                 patch.object(main, "ProjectsFlowImageClient") as client, \
                 patch.object(main, "prepare_scene"), \
                 patch.object(main, "render_promo_video", side_effect=render):
                for _ in range(2):
                    worker = main.GenerationWorker(self.mix, "saved prompt", 20, 0, True, False)
                    worker.failed.connect(failures.append)
                    worker.finished_ok.connect(videos.append)
                    worker.run()
                client.assert_not_called()
            self.assertEqual(failures, [])
            self.assertEqual(len(set(videos)), 2)
            self.assertEqual(len(list(output.glob("*.mp4"))), 2)
            for metadata in output.glob("*_template.json"):
                self.assertEqual(json.loads(metadata.read_text(encoding="utf-8"))["prompt"], "saved prompt")

    def test_new_ai_background_saved_and_cached(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            failures = []

            def generate(**kwargs):
                kwargs["out_path"].write_bytes(b"mock background")
                return kwargs["out_path"]

            with patch.object(main, "OUTPUT_DIR", output), \
                 patch.object(main, "ProjectsFlowImageClient") as client, \
                 patch.object(main, "prepare_scene"), \
                 patch.object(main, "render_promo_video"):
                client.return_value.generate_image.side_effect = generate
                worker = main.GenerationWorker(self.mix, "new prompt", 20, 0, True, True)
                worker.failed.connect(failures.append)
                worker.run()
            self.assertEqual(failures, [])
            self.assertEqual((output / f"{self.mix.slug}_ai_bg.png").read_bytes(), b"mock background")
            self.assertEqual(len(list(output.glob("*_ai_bg.png"))), 2)

    def test_forced_ai_failure_does_not_render_old_template_as_new(self):
        with tempfile.TemporaryDirectory() as temp:
            failures = []
            with patch.object(main, "OUTPUT_DIR", Path(temp)), \
                 patch.object(main, "ProjectsFlowImageClient", side_effect=RuntimeError("No token")), \
                 patch.object(main, "render_promo_video") as render:
                worker = main.GenerationWorker(self.mix, "new prompt", 20, 0, True, True)
                worker.failed.connect(failures.append)
                worker.run()
                render.assert_not_called()
            self.assertEqual(len(failures), 1)
            self.assertIn("Не удалось создать новый ИИ-фон", failures[0])


if __name__ == "__main__":
    unittest.main()
