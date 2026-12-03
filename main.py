from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget

    HAS_MULTIMEDIA = True
except Exception:
    HAS_MULTIMEDIA = False

from yb_video.image_api import DEFAULT_API_URL, ProjectsFlowImageClient, discover_tokens
from yb_video.scene_templates import ART_DIRECTIONS, generate_scene_template
from yb_video.mix_loader import MixInfo, discover_Preset_mixes, load_mix_from_folder
from yb_video.scene_composer import (
    build_scene_prompt,
    extract_cover_palette,
    prepare_scene,
)
from yb_video.video_renderer import FX_PRESETS, render_promo_video, render_single_preview_frame

PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_ROOT / "output"


class AspectPreviewLabel(QLabel):
    """16:9 crisp scaled preview widget."""

    def __init__(self) -> None:
        super().__init__("Выберите микс для предпросмотра")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(640, 360)
        self._src_pixmap: QPixmap | None = None
        self.setStyleSheet(
            "background-color: #090b10; border: 1px solid #232838; border-radius: 12px; color: #6e768c;"
        )

    def set_image(self, path: Path) -> None:
        pm = QPixmap(str(path))
        if not pm.isNull():
            self._src_pixmap = pm
            self._rescale()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self) -> None:
        if self._src_pixmap and not self._src_pixmap.isNull():
            scaled = self._src_pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            super().setPixmap(scaled)


def _find_bundled_or_cached_bg(mix: MixInfo) -> Path | None:
    out_bg = OUTPUT_DIR / f"{mix.slug}_ai_bg.png"
    if out_bg.is_file():
        return out_bg
    if mix.folder and (mix.folder / "ai_bg.png").is_file():
        return mix.folder / "ai_bg.png"
    return None


class GenerationWorker(QThread):
    progress = Signal(str, int)
    preview_ready = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        mix: MixInfo,
        prompt: str,
        duration_sec: int,
        start_sec: int,
        use_ai: bool,
        force_new_ai: bool,
        fx_level: str = "max",
        template_name: str = "Свой промпт",
    ) -> None:
        super().__init__()
        self.mix = mix
        self.prompt = prompt
        self.duration_sec = duration_sec
        self.start_sec = start_sec
        self.use_ai = use_ai
        self.force_new_ai = force_new_ai
        self.fx_level = fx_level
        self.template_name = template_name
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self) -> None:
        try:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            run_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
            stem = f"{self.mix.slug}_{self.duration_sec}s_{run_id}"
            bg_path = OUTPUT_DIR / f"{stem}_ai_bg.png"
            preview_path = OUTPUT_DIR / f"{self.mix.slug}_preview.png"
            video_path = OUTPUT_DIR / f"{stem}.mp4"
            (OUTPUT_DIR / f"{stem}_template.json").write_text(
                json.dumps({"name": self.template_name, "prompt": self.prompt,
                            "mix": self.mix.title, "use_ai": self.use_ai,
                            "force_new_ai": self.force_new_ai, "effects": self.fx_level}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            actual_bg: Path | None = None
            if self.use_ai:
                existing_bg = _find_bundled_or_cached_bg(self.mix)
                if existing_bg is not None and not self.force_new_ai:
                    self.progress.emit("Используем готовый ИИ-фон…", 8)
                    actual_bg = existing_bg
                else:
                    self.progress.emit("Запрос ИИ-оформления в ProjectsFlow…", 4)
                    try:
                        client = ProjectsFlowImageClient(DEFAULT_API_URL)
                        actual_bg = client.generate_image(
                            prompt=self.prompt,
                            out_path=bg_path,
                            width=1536,
                            height=1024,
                            references=None,
                            on_progress=lambda msg: self.progress.emit(msg, 8),
                            is_cancelled=self.is_cancelled,
                        )
                        shutil.copyfile(actual_bg, OUTPUT_DIR / f"{self.mix.slug}_ai_bg.png")
                    except InterruptedError:
                        raise
                    except Exception as ai_exc:
                        if self.force_new_ai:
                            raise RuntimeError(f"Не удалось создать новый ИИ-фон: {ai_exc}") from ai_exc
                        self.progress.emit(f"Очередь ИИ недоступна ({ai_exc}), используем студийный фон…", 10)
                        actual_bg = existing_bg

            self.progress.emit("Сборка композиции с обложкой и светом…", 12)
            scene = prepare_scene(actual_bg, self.mix.cover_path, preview_save_path=preview_path)
            self.preview_ready.emit(str(preview_path))

            render_promo_video(
                scene=scene,
                audio_path=self.mix.audio_path,
                output_mp4=video_path,
                duration_sec=float(self.duration_sec),
                start_sec=float(self.start_sec),
                fps=30,
                fx_level=self.fx_level,
                on_progress=lambda msg, pct: self.progress.emit(msg, pct),
                is_cancelled=self.is_cancelled,
            )
            self.finished_ok.emit(str(video_path))
        except Exception as exc:
            traceback.print_exc()
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("YESBEAT — Генератор промо-видео")
        self.resize(1180, 760)
        self.mixes: list[MixInfo] = discover_Preset_mixes(PROJECT_ROOT)
        self.current_mix: MixInfo | None = None
        self.last_video_path: Path | None = None
        self.worker: GenerationWorker | None = None
        self.template_name = "Исходный шаблон"

        self._apply_theme()
        self._build_ui()

        if self.mixes:
            self.mix_combo.setCurrentIndex(0)
            self._on_mix_selected(0)
        self._refresh_quota_label()

    def _apply_theme(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                background-color: #0e1017;
                color: #ebeff8;
                font-family: 'Segoe UI';
                font-size: 13px;
            }
            QLabel#SectionLabel {
                color: #8b94ab;
                font-size: 11px;
                font-weight: 600;
                letter-spacing: 0.5px;
            }
            QComboBox, QSpinBox, QPlainTextEdit {
                background-color: #171b26;
                border: 1px solid #262c3d;
                border-radius: 8px;
                padding: 7px 10px;
                color: #f0f4fc;
            }
            QComboBox:hover, QSpinBox:hover, QPlainTextEdit:focus {
                border-color: #46d8f2;
            }
            QPushButton {
                background-color: #1b2030;
                border: 1px solid #2b3247;
                border-radius: 8px;
                padding: 8px 14px;
                color: #e5eaf5;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #242b3f;
                border-color: #3d4763;
            }
            QPushButton#PrimaryBtn {
                background-color: #26c6da;
                border: none;
                color: #081018;
                font-size: 14px;
                font-weight: 700;
                padding: 12px 18px;
            }
            QPushButton#PrimaryBtn:hover {
                background-color: #4dd8ea;
            }
            QPushButton#PrimaryBtn:disabled {
                background-color: #1e2a34;
                color: #5d6a7a;
            }
            QProgressBar {
                background-color: #171b26;
                border: 1px solid #242a3a;
                border-radius: 6px;
                height: 10px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #36d6eb;
                border-radius: 5px;
            }
            QCheckBox {
                color: #c2cadc;
                spacing: 8px;
            }
            """
        )

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        # --- Left minimalist sidebar ---
        left = QVBoxLayout()
        left.setSpacing(12)

        brand = QLabel("YESBEAT VIDEO")
        brand.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        brand.setStyleSheet("color: #4ef0ff; letter-spacing: 1px;")
        left.addWidget(brand)

        lbl_mix = QLabel("МИКС YESBEAT")
        lbl_mix.setObjectName("SectionLabel")
        left.addWidget(lbl_mix)

        mix_row = QHBoxLayout()
        self.mix_combo = QComboBox()
        for m in self.mixes:
            self.mix_combo.addItem(m.title)
        self.mix_combo.currentIndexChanged.connect(self._on_mix_selected)
        mix_row.addWidget(self.mix_combo, 1)

        btn_folder = QPushButton("Папка…")
        btn_folder.setToolTip("Выбрать любую папку микса (например из D:\\_pub)")
        btn_folder.clicked.connect(self._pick_mix_folder)
        mix_row.addWidget(btn_folder)
        left.addLayout(mix_row)

        file_row = QHBoxLayout()
        btn_mp3 = QPushButton("Свой MP3…")
        btn_mp3.clicked.connect(self._pick_custom_mp3)
        btn_cov = QPushButton("Своя обложка…")
        btn_cov.clicked.connect(self._pick_custom_cover)
        file_row.addWidget(btn_mp3)
        file_row.addWidget(btn_cov)
        left.addLayout(file_row)

        self.meta_label = QLabel("")
        self.meta_label.setWordWrap(True)
        self.meta_label.setStyleSheet("color: #7d879e; font-size: 12px;")
        left.addWidget(self.meta_label)

        # Timing row
        lbl_dur = QLabel("ДЛИТЕЛЬНОСТЬ И СТАРТ")
        lbl_dur.setObjectName("SectionLabel")
        left.addWidget(lbl_dur)

        dur_row = QHBoxLayout()
        self.dur_combo = QComboBox()
        self.dur_combo.addItem("20 сек (Промо)", 20)
        self.dur_combo.addItem("30 сек (Reels / VK)", 30)
        self.dur_combo.addItem("60 сек (Полный social)", 60)
        dur_row.addWidget(self.dur_combo, 1)

        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 3600)
        self.start_spin.setPrefix("с ")
        self.start_spin.setSuffix(" сек")
        dur_row.addWidget(self.start_spin)
        left.addLayout(dur_row)

        fx_row = QHBoxLayout()
        lbl_fx = QLabel("ЭФФЕКТЫ")
        lbl_fx.setObjectName("SectionLabel")
        fx_row.addWidget(lbl_fx)
        self.fx_combo = QComboBox()
        for key, preset in FX_PRESETS.items():
            self.fx_combo.addItem(preset.name, key)
            self.fx_combo.setItemData(self.fx_combo.count() - 1, preset.description, Qt.ItemDataRole.ToolTipRole)
        self.fx_combo.currentIndexChanged.connect(self._on_fx_changed)
        fx_row.addWidget(self.fx_combo, 1)
        left.addLayout(fx_row)
        self.fx_hint_label = QLabel(FX_PRESETS["max"].description)
        self.fx_hint_label.setWordWrap(True)
        self.fx_hint_label.setStyleSheet("color: #8b94ab; font-size: 11px;")
        left.addWidget(self.fx_hint_label)

        # AI Scene Prompt
        lbl_ai = QLabel("ПРОМПТ ИИ-СЦЕНЫ (PROJECTSFLOW)")
        lbl_ai.setObjectName("SectionLabel")
        left.addWidget(lbl_ai)

        self.use_ai_cb = QCheckBox("Генерировать 3D/студийный фон через GPT")
        self.use_ai_cb.setChecked(True)
        left.addWidget(self.use_ai_cb)

        self.regen_ai_cb = QCheckBox("Перегенерировать ИИ-фон заново")
        self.regen_ai_cb.setChecked(False)
        left.addWidget(self.regen_ai_cb)

        self.visual_style_combo = QComboBox()
        self.visual_style_combo.addItem("Стиль: каждый раз другой", None)
        for key, (name, *_rest) in ART_DIRECTIONS.items():
            self.visual_style_combo.addItem(name, key)
        self.visual_style_combo.addItem("Неоновые студии", "studio")
        self.visual_style_combo.currentIndexChanged.connect(self._new_scene_template)
        left.addWidget(self.visual_style_combo)
        self.btn_new_template = QPushButton("Новый шаблон · автопромпт")
        self.btn_new_template.clicked.connect(self._new_scene_template)
        left.addWidget(self.btn_new_template)
        self.auto_template_cb = QCheckBox("Новый шаблон перед каждым видео")
        self.auto_template_cb.setToolTip("Автоматически менять промпт и генерировать новый ИИ-фон. Нужен токен ProjectsFlow.")
        left.addWidget(self.auto_template_cb)
        self.template_label = QLabel("Шаблон: исходный")
        self.template_label.setWordWrap(True)
        left.addWidget(self.template_label)

        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setFixedHeight(86)
        left.addWidget(self.prompt_edit)

        api_row = QHBoxLayout()
        self.quota_label = QLabel("ProjectsFlow API: проверка…")
        self.quota_label.setWordWrap(True)
        self.quota_label.setStyleSheet("color: #6f7a92; font-size: 11px;")
        api_row.addWidget(self.quota_label, 1)
        btn_tok = QPushButton("Токен…")
        btn_tok.setFixedHeight(24)
        btn_tok.setStyleSheet("font-size: 11px; padding: 2px 8px;")
        btn_tok.setToolTip("Указать Bearer-токен для https://projectsflow.ru/api/ai/image-jobs")
        btn_tok.clicked.connect(self._configure_token)
        api_row.addWidget(btn_tok)
        left.addLayout(api_row)

        left.addStretch(1)

        self.status_label = QLabel("Готов к созданию видео")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #9aa5be; font-size: 12px;")
        left.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        left.addWidget(self.progress_bar)

        self.btn_generate = QPushButton("✨ Сгенерировать видео")
        self.btn_generate.setObjectName("PrimaryBtn")
        self.btn_generate.clicked.connect(self._start_generation)
        left.addWidget(self.btn_generate)

        out_row = QHBoxLayout()
        self.btn_play_ext = QPushButton("▶ Открыть видео")
        self.btn_play_ext.setEnabled(False)
        self.btn_play_ext.clicked.connect(self._open_last_video)
        btn_open_dir = QPushButton("Папка output")
        btn_open_dir.clicked.connect(self._open_output_dir)
        out_row.addWidget(self.btn_play_ext, 1)
        out_row.addWidget(btn_open_dir)
        left.addLayout(out_row)

        left_widget = QWidget()
        left_widget.setFixedWidth(360)
        left_widget.setLayout(left)
        controls_scroll = QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setFixedWidth(384)
        controls_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        controls_scroll.setWidget(left_widget)
        layout.addWidget(controls_scroll)

        # --- Right 16:9 Stage (Image Preview + Built-in Video Player) ---
        right = QVBoxLayout()
        right.setSpacing(10)

        self.stage_stack = QStackedWidget()
        self.preview_label = AspectPreviewLabel()
        self.stage_stack.addWidget(self.preview_label)

        if HAS_MULTIMEDIA:
            self.video_widget = QVideoWidget()
            self.video_widget.setStyleSheet("background-color: #090b10; border-radius: 12px;")
            self.stage_stack.addWidget(self.video_widget)
            self.player = QMediaPlayer(self)
            self.audio_out = QAudioOutput(self)
            self.player.setAudioOutput(self.audio_out)
            self.player.setVideoOutput(self.video_widget)
        else:
            self.player = None

        right.addWidget(self.stage_stack, 1)

        if HAS_MULTIMEDIA:
            player_bar = QHBoxLayout()
            self.btn_toggle_play = QPushButton("▶ Прослушать в окне")
            self.btn_toggle_play.setEnabled(False)
            self.btn_toggle_play.clicked.connect(self._toggle_inline_play)
            btn_show_frame = QPushButton("Кадр оформления")
            btn_show_frame.clicked.connect(lambda: self.stage_stack.setCurrentIndex(0))
            player_bar.addWidget(self.btn_toggle_play)
            player_bar.addWidget(btn_show_frame)
            player_bar.addStretch(1)
            right.addLayout(player_bar)

        layout.addLayout(right, 1)

    def _refresh_quota_label(self) -> None:
        if not discover_tokens():
            self.quota_label.setText("Без токена доступны готовые фоны. Для новых — «Токен…».")
            return
        try:
            client = ProjectsFlowImageClient(DEFAULT_API_URL)
            q = client.get_quota()
            self.quota_label.setText(f"ProjectsFlow API подключен • доступно: {q.remaining}")
        except Exception:
            self.quota_label.setText("ProjectsFlow API недоступен. Проверьте соединение и токен.")

    def _new_scene_template(self) -> None:
        if not self.current_mix:
            return
        template = generate_scene_template(
            self.current_mix.section_name, self.current_mix.bpm_label,
            extract_cover_palette(self.current_mix.cover_path), self.template_name,
            style_key=self.visual_style_combo.currentData(),
        )
        self.template_name = template.name
        self.template_label.setText(f"Шаблон: {template.name}")
        self.prompt_edit.setPlainText(template.prompt)
        self.use_ai_cb.setChecked(True)
        self.regen_ai_cb.setChecked(True)
        self.status_label.setText("Промпт готов. Новый фон появится после генерации видео; нужен токен ProjectsFlow.")

    def _configure_token(self) -> None:
        tok, ok = QInputDialog.getText(
            self,
            "Токен ProjectsFlow",
            "Введите Bearer account-токен для https://projectsflow.ru/api:",
            QLineEdit.EchoMode.Password,
        )
        if ok and tok.strip():
            cfg_file = PROJECT_ROOT / "projectsflow-image.local.json"
            cfg_file.write_text(
                json.dumps({"apiUrl": "https://projectsflow.ru/api", "token": tok.strip()}, indent=2),
                encoding="utf-8",
            )
            self._refresh_quota_label()

    def _on_mix_selected(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.mixes):
            return
        mix = self.mixes[idx]
        self.current_mix = mix
        self._sync_mix_ui(mix)

    def _sync_mix_ui(self, mix: MixInfo, reset_prompt: bool = True) -> None:
        if self.player:
            self.player.stop()
        self.stage_stack.setCurrentIndex(0)

        if reset_prompt:
            if self.visual_style_combo.currentData() is not None:
                self._new_scene_template()
            else:
                palette = extract_cover_palette(mix.cover_path)
                self.prompt_edit.setPlainText(build_scene_prompt(mix.section_name, mix.bpm_label, palette))
                self.template_name = "Исходный шаблон"
                self.template_label.setText("Шаблон: исходный")
        self.meta_label.setText(f"Аудио: {mix.audio_path.name}\nОбложка: {mix.cover_path.name}")

        cached_bg = _find_bundled_or_cached_bg(mix)
        preview_png = OUTPUT_DIR / f"{mix.slug}_preview.png"
        scene = prepare_scene(cached_bg, mix.cover_path, preview_save_path=None)
        fx_key = str(self.fx_combo.currentData() or "max")
        from PIL import Image

        preview_png.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(render_single_preview_frame(scene, fx_level=fx_key), mode="RGB").save(preview_png, format="PNG")
        self.preview_label.set_image(preview_png)

        videos = list(OUTPUT_DIR.glob(f"{mix.slug}_{int(self.dur_combo.currentData())}s*.mp4"))
        if videos:
            existing_mp4 = max(videos, key=lambda p: p.stat().st_mtime_ns)
            self.last_video_path = existing_mp4
            self.btn_play_ext.setEnabled(True)
            if HAS_MULTIMEDIA:
                self.btn_toggle_play.setEnabled(True)

    def _on_fx_changed(self) -> None:
        key = str(self.fx_combo.currentData() or "max")
        self.fx_hint_label.setText(FX_PRESETS[key].description)
        if self.current_mix:
            self._sync_mix_ui(self.current_mix, reset_prompt=False)

    def _pick_mix_folder(self) -> None:
        start_dir = r"D:\_pub" if Path(r"D:\_pub").is_dir() else str(PROJECT_ROOT)
        chosen = QFileDialog.getExistingDirectory(self, "Выберите папку микса YesBeat", start_dir)
        if not chosen:
            return
        info = load_mix_from_folder(Path(chosen))
        if not info:
            self.status_label.setText("В выбранной папке не найдены MP3 и обложка.")
            return
        self.mixes.append(info)
        self.mix_combo.addItem(info.title)
        self.mix_combo.setCurrentIndex(len(self.mixes) - 1)

    def _pick_custom_mp3(self) -> None:
        if not self.current_mix:
            return
        f, _ = QFileDialog.getOpenFileName(self, "Выберите MP3", str(self.current_mix.audio_path.parent), "Audio (*.mp3 *.wav)")
        if f:
            self.current_mix.audio_path = Path(f)
            self._sync_mix_ui(self.current_mix)

    def _pick_custom_cover(self) -> None:
        if not self.current_mix:
            return
        f, _ = QFileDialog.getOpenFileName(
            self, "Выберите обложку", str(self.current_mix.cover_path.parent), "Images (*.jpg *.jpeg *.png *.webp)"
        )
        if f:
            self.current_mix.cover_path = Path(f)
            self._sync_mix_ui(self.current_mix)

    def _start_generation(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.status_label.setText("Отмена…")
            return
        if not self.current_mix:
            return

        if self.auto_template_cb.isChecked():
            self._new_scene_template()
        needs_new_bg = self.use_ai_cb.isChecked() and (
            self.regen_ai_cb.isChecked() or _find_bundled_or_cached_bg(self.current_mix) is None
        )
        if needs_new_bg and not discover_tokens():
            self.status_label.setText(
                "Для нового ИИ-фона нажмите «Токен…». Для готового фона снимите "
                "«Перегенерировать» и «Новый шаблон перед каждым видео»."
            )
            return

        if self.player:
            self.player.stop()
        self.stage_stack.setCurrentIndex(0)

        self.worker = GenerationWorker(
            mix=self.current_mix,
            prompt=self.prompt_edit.toPlainText().strip(),
            duration_sec=int(self.dur_combo.currentData()),
            start_sec=int(self.start_spin.value()),
            use_ai=self.use_ai_cb.isChecked(),
            force_new_ai=self.regen_ai_cb.isChecked(),
            fx_level=str(self.fx_combo.currentData() or "max"),
            template_name=self.template_name,
        )
        self.worker.progress.connect(self._on_worker_progress)
        self.worker.preview_ready.connect(lambda p: self.preview_label.set_image(Path(p)))
        self.worker.finished_ok.connect(self._on_worker_done)
        self.worker.failed.connect(self._on_worker_failed)

        self.btn_generate.setText("⏹ Остановить")
        self.progress_bar.setValue(2)
        self.worker.start()

    def _on_worker_progress(self, msg: str, pct: int) -> None:
        self.status_label.setText(msg)
        self.progress_bar.setValue(pct)

    def _on_worker_done(self, video_path_str: str) -> None:
        self.btn_generate.setText("✨ Сгенерировать видео")
        self.regen_ai_cb.setChecked(False)
        self.last_video_path = Path(video_path_str)
        self.status_label.setText(f"Готово: {self.last_video_path.name}")
        self.progress_bar.setValue(100)
        self.btn_play_ext.setEnabled(True)
        self._refresh_quota_label()

        if HAS_MULTIMEDIA and self.player:
            self.btn_toggle_play.setEnabled(True)
            self.player.setSource(QUrl.fromLocalFile(str(self.last_video_path)))
            self.stage_stack.setCurrentIndex(1)
            self.player.play()
            self.btn_toggle_play.setText("⏸ Пауза")

    def _on_worker_failed(self, err: str) -> None:
        self.btn_generate.setText("✨ Сгенерировать видео")
        self.status_label.setText(f"Ошибка: {err}")
        self.progress_bar.setValue(0)

    def _toggle_inline_play(self) -> None:
        if not self.player or not self.last_video_path:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.btn_toggle_play.setText("▶ Прослушать в окне")
        else:
            if self.player.source().toLocalFile() != str(self.last_video_path):
                self.player.setSource(QUrl.fromLocalFile(str(self.last_video_path)))
            self.stage_stack.setCurrentIndex(1)
            self.player.play()
            self.btn_toggle_play.setText("⏸ Пауза")

    def _open_last_video(self) -> None:
        if self.last_video_path and self.last_video_path.is_file():
            os.startfile(str(self.last_video_path))

    def _open_output_dir(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(OUTPUT_DIR))


def run_cli(duration_sec: int, limit: int, force_ai: bool, use_ai: bool = True, fx_level: str = "max") -> None:
    mixes = discover_Preset_mixes(PROJECT_ROOT)[:limit]
    if not mixes:
        raise RuntimeError("В папке samples/ не найдено миксов.")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    client: ProjectsFlowImageClient | None = None

    for m in mixes:
        print(f"\n=== Генерация для микса: {m.title} ===", flush=True)
        palette = extract_cover_palette(m.cover_path)
        prompt = build_scene_prompt(m.section_name, m.bpm_label, palette)
        bg_path = OUTPUT_DIR / f"{m.slug}_ai_bg.png"
        preview_path = OUTPUT_DIR / f"{m.slug}_preview.png"
        out_mp4 = OUTPUT_DIR / f"{m.slug}_{duration_sec}s.mp4"

        existing_bg = _find_bundled_or_cached_bg(m)
        actual_bg: Path | None = existing_bg if use_ai else None
        if use_ai and (force_ai or existing_bg is None):
            try:
                if client is None:
                    client = ProjectsFlowImageClient(DEFAULT_API_URL)
                actual_bg = client.generate_image(
                    prompt=prompt,
                    out_path=bg_path,
                    width=1536,
                    height=1024,
                    on_progress=lambda msg: print(f"  [AI] {msg}", flush=True),
                )
            except Exception as exc:
                print(f"  [AI fallback] {exc} -> рендерим со встроенной студийной сценой.", flush=True)
                actual_bg = existing_bg

        scene = prepare_scene(actual_bg, m.cover_path, preview_save_path=preview_path)
        render_promo_video(
            scene=scene,
            audio_path=m.audio_path,
            output_mp4=out_mp4,
            duration_sec=float(duration_sec),
            fx_level=fx_level,
            on_progress=lambda msg, pct: print(f"  [{pct:3d}%] {msg}", flush=True),
        )
        print(f"Готово: {out_mp4}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="YesBeat Promo Video Generator")
    parser.add_argument("--cli", action="store_true", help="Пакетная генерация без окна GUI")
    parser.add_argument("--duration", type=int, default=20, help="Длительность ролика в секундах")
    parser.add_argument("--limit", type=int, default=2, help="Сколько сэмпл-миксов обработать в CLI")
    parser.add_argument("--force-ai", action="store_true", help="Перегенерировать ИИ-фон заново")
    parser.add_argument("--no-ai", action="store_true", help="Рендер без ожидания внешней очереди ИИ")
    parser.add_argument("--effects", choices=tuple(FX_PRESETS), default="max", help="Стиль видеоэффектов")
    args = parser.parse_args()

    if args.cli:
        run_cli(duration_sec=args.duration, limit=args.limit, force_ai=args.force_ai,
                use_ai=not args.no_ai, fx_level=args.effects)
        return

    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
