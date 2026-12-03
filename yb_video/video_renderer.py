from __future__ import annotations

import math
import shutil
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .scene_composer import (
    BADGE_X,
    BADGE_Y,
    BG_PAD_H,
    BG_PAD_W,
    CARD_H,
    CARD_W,
    CARD_X,
    CARD_Y,
    EQ_REL_X,
    EQ_REL_Y,
    TIMER_X,
    TIMER_Y,
    VIDEO_H,
    VIDEO_W,
    PreparedScene,
    blend_rgba_roi,
    render_equalizer_rgba,
    render_timer_rgba,
)

# Quarter-res dimensions for ultra-smooth, fast optical effects (volumetric beams, shockwaves, bokeh)
FX_W = 480
FX_H = 270

# Wide glowing floor spectrum visualizer (underneath the hero props, left-center)
FLOOR_EQ_X = 112
FLOOR_EQ_Y = 936
FLOOR_EQ_W = 1090
FLOOR_EQ_H = 116


@dataclass
class FxPreset:
    name: str
    zoom_strength: float
    bloom_strength: float
    beams_strength: float
    shockwave_strength: float
    particles_count: int
    floor_eq_strength: float
    rgb_split_px: int
    card_float_px: float
    glare_strength: float
    style: str = "club"
    description: str = "Световые лучи, басовые волны и объёмные частицы."


FX_PRESETS: dict[str, FxPreset] = {
    "max": FxPreset(
        name="Максимум (Клуб)",
        zoom_strength=1.0,
        bloom_strength=0.95,
        beams_strength=1.0,
        shockwave_strength=1.0,
        particles_count=56,
        floor_eq_strength=1.0,
        rgb_split_px=5,
        card_float_px=7.0,
        glare_strength=1.0,
    ),
    "medium": FxPreset(
        name="Средний",
        zoom_strength=0.55,
        bloom_strength=0.60,
        beams_strength=0.55,
        shockwave_strength=0.60,
        particles_count=30,
        floor_eq_strength=0.70,
        rgb_split_px=2,
        card_float_px=4.0,
        glare_strength=0.65,
    ),
    "minimal": FxPreset(
        name="Минимал",
        zoom_strength=0.20,
        bloom_strength=0.30,
        beams_strength=0.0,
        shockwave_strength=0.0,
        particles_count=12,
        floor_eq_strength=0.0,
        rgb_split_px=0,
        card_float_px=0.0,
        glare_strength=0.35,
    ),
}

# Each mode adds its own geometry/motion, rather than only changing intensity.
for _key, _name, _description, _overrides in (
    ("lasers", "Лазерный рейв", "Веера лазеров сканируют сцену и раскрываются на басах.",
     dict(beams_strength=0.0, shockwave_strength=0.0, particles_count=18, floor_eq_strength=0.6)),
    ("orbit", "Спектральная орбита", "Круговой спектр, вращающиеся дуги и световые спутники.",
     dict(beams_strength=0.0, shockwave_strength=0.0, particles_count=16, floor_eq_strength=0.0)),
    ("aurora", "Северное сияние", "Плавные световые ленты, волны цвета и мягкое движение камеры.",
     dict(zoom_strength=0.3, beams_strength=0.0, shockwave_strength=0.0, particles_count=24, floor_eq_strength=0.0, rgb_split_px=0, card_float_px=3.0)),
    ("warp", "Гиперпространство", "Звёздные шлейфы летят из глубины, ускоряясь на ударах.",
     dict(beams_strength=0.0, shockwave_strength=0.4, particles_count=0, floor_eq_strength=0.0)),
    ("synthwave", "Ретро-синтвейв", "Бегущая неоновая сетка и полосатое солнце в стиле ретрофутуризма.",
     dict(zoom_strength=0.4, beams_strength=0.0, shockwave_strength=0.0, particles_count=10, floor_eq_strength=0.35, rgb_split_px=0)),
    ("glitch", "Цифровой глитч", "Ритмичные сдвиги фрагментов, RGB-разделение и цифровые штрихи.",
     dict(zoom_strength=0.6, beams_strength=0.0, shockwave_strength=0.0, particles_count=0, rgb_split_px=9, floor_eq_strength=0.85)),
):
    FX_PRESETS[_key] = replace(FX_PRESETS["max"], name=_name, style=_key, description=_description, **_overrides)


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates = [
        Path(r"C:\Tools\ffmpeg\bin\ffmpeg.exe"),
        Path(r"C:\ProgramData\chocolatey\lib\ffmpeg\tools\ffmpeg-8.1.2-essentials_build\bin\ffmpeg.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise FileNotFoundError("Не найден ffmpeg.exe. Установите FFmpeg или проверьте C:\\Tools\\ffmpeg\\bin.")


def probe_audio_duration(audio_path: Path) -> float:
    import re

    ffmpeg_exe = find_ffmpeg()
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    ffprobe_exe = Path(ffmpeg_exe).with_name("ffprobe.exe")
    if ffprobe_exe.is_file():
        res = subprocess.run(
            [
                str(ffprobe_exe),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            creationflags=flags,
        )
        if res.returncode == 0 and res.stdout.strip():
            try:
                return float(res.stdout.strip())
            except ValueError:
                pass

    # Fallback using ffmpeg -i stderr (works with standalone imageio-ffmpeg binary where ffprobe is absent)
    res_ff = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-i", str(audio_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res_ff.stderr or "")
    if m:
        return int(m.group(1)) * 3600.0 + int(m.group(2)) * 60.0 + float(m.group(3))
    return 60.0


@dataclass
class AudioFeatures:
    bass: np.ndarray        # [N] 0..1 kick-drum punch
    bass_onset: np.ndarray  # [N] 0..1 sharp kick triggers for shockwaves
    high: np.ndarray        # [N] 0..1 hi-hat / snare sparkle
    bands_16: np.ndarray    # [N, 16] cover equalizer
    bands_44: np.ndarray    # [N, 44] wide floor neon spectrum


def analyze_audio_features(
    audio_path: Path,
    start_sec: float,
    duration_sec: float,
    fps: int = 30,
) -> AudioFeatures:
    """Extracts kick-drum bass, onset triggers, hi-hat sparkle, and 16/44-band spectra."""
    ffmpeg_exe = find_ffmpeg()
    sr = 22050
    total_frames = max(1, int(round(duration_sec * fps)))

    cmd = [
        ffmpeg_exe,
        "-v",
        "error",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-t",
        f"{duration_sec:.3f}",
        "-i",
        str(audio_path),
        "-ac",
        "1",
        "-ar",
        str(sr),
        "-f",
        "f32le",
        "-",
    ]
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    proc = subprocess.run(cmd, capture_output=True, creationflags=flags)
    samples = np.frombuffer(proc.stdout, dtype=np.float32)
    expected_len = int(duration_sec * sr) + sr
    if samples.size < 2048:
        return AudioFeatures(
            np.zeros(total_frames, dtype=np.float32),
            np.zeros(total_frames, dtype=np.float32),
            np.zeros(total_frames, dtype=np.float32),
            np.zeros((total_frames, 16), dtype=np.float32),
            np.zeros((total_frames, 44), dtype=np.float32),
        )
    if samples.size < expected_len:
        samples = np.pad(samples, (0, expected_len - samples.size))

    n_fft = 2048
    window = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)

    bass_mask = (freqs >= 36.0) & (freqs <= 150.0)
    high_mask = (freqs >= 4200.0) & (freqs <= 10500.0)
    edges_16 = np.geomspace(45.0, 9500.0, 17)
    masks_16 = [(freqs >= edges_16[i]) & (freqs < edges_16[i + 1]) for i in range(16)]
    edges_44 = np.geomspace(42.0, 9800.0, 45)
    masks_44 = [(freqs >= edges_44[i]) & (freqs < edges_44[i + 1]) for i in range(44)]

    raw_bass = np.zeros(total_frames, dtype=np.float32)
    raw_high = np.zeros(total_frames, dtype=np.float32)
    raw_16 = np.zeros((total_frames, 16), dtype=np.float32)
    raw_44 = np.zeros((total_frames, 44), dtype=np.float32)

    for f_idx in range(total_frames):
        center_sample = int((f_idx / fps) * sr)
        s0 = max(0, center_sample - n_fft // 2)
        chunk = samples[s0 : s0 + n_fft]
        if chunk.size < n_fft:
            chunk = np.pad(chunk, (0, n_fft - chunk.size))
        mag = np.abs(np.fft.rfft(chunk * window))
        raw_bass[f_idx] = float(np.sqrt(np.mean(mag[bass_mask] ** 2))) if np.any(bass_mask) else 0.0
        raw_high[f_idx] = float(np.sqrt(np.mean(mag[high_mask] ** 2))) if np.any(high_mask) else 0.0
        for i, bm in enumerate(masks_16):
            if np.any(bm):
                raw_16[f_idx, i] = float(np.mean(mag[bm]))
        for i, bm in enumerate(masks_44):
            if np.any(bm):
                raw_44[f_idx, i] = float(np.mean(mag[bm]))

    p96_bass = float(np.percentile(raw_bass, 96)) or 1.0
    norm_bass = np.clip((raw_bass / p96_bass - 0.25) / 0.75, 0.0, 1.0) ** 1.25

    smooth_bass = np.zeros_like(norm_bass)
    bass_onset = np.zeros_like(norm_bass)
    val = 0.0
    prev = 0.0
    cooldown = 0
    for i, x in enumerate(norm_bass):
        fx = float(x)
        if cooldown > 0:
            cooldown -= 1
        elif fx > 0.52 and (fx - prev) > 0.14:
            bass_onset[i] = min(1.0, fx)
            cooldown = max(4, fps // 4)  # max ~4 shockwaves/sec (1 per beat!)
        prev = fx
        val = max(fx, val * 0.76)
        smooth_bass[i] = val

    p95_high = float(np.percentile(raw_high, 95)) or 1.0
    norm_high = np.clip(raw_high / p95_high, 0.0, 1.0)
    smooth_high = np.zeros_like(norm_high)
    hv = 0.0
    for i, x in enumerate(norm_high):
        hv = max(float(x), hv * 0.72)
        smooth_high[i] = hv

    def _smooth_bands(raw_b: np.ndarray, decay: float) -> np.ndarray:
        p95 = np.percentile(raw_b, 95, axis=0)
        p95 = np.where(p95 > 1e-6, p95, 1.0)
        norm = np.clip(raw_b / p95[None, :], 0.0, 1.0) ** 0.85
        out = np.zeros_like(norm)
        st = np.zeros(raw_b.shape[1], dtype=np.float32)
        for i in range(total_frames):
            st = np.maximum(norm[i], st * decay)
            out[i] = st
        return out

    return AudioFeatures(
        bass=smooth_bass,
        bass_onset=bass_onset,
        high=smooth_high,
        bands_16=_smooth_bands(raw_16, 0.75),
        bands_44=_smooth_bands(raw_44, 0.72),
    )


class _ParticleSystem:
    """Deterministic multi-layer luminous bokeh & rising club spark particles."""

    def __init__(self, count: int, palette_colors: list[tuple[int, int, int]]) -> None:
        rng = np.random.default_rng(42)
        self.count = count
        self.x0 = rng.uniform(0.0, FX_W, size=count)
        self.y0 = rng.uniform(0.0, FX_H, size=count)
        self.vx = rng.uniform(-7.0, 14.0, size=count)
        self.vy = rng.uniform(-22.0, -5.0, size=count)
        self.radius = rng.choice([1.4, 2.0, 3.0, 5.5, 9.0, 14.0], size=count, p=[0.28, 0.25, 0.18, 0.13, 0.10, 0.06])
        self.phase = rng.uniform(0.0, 2.0 * math.pi, size=count)
        self.twinkle_hz = rng.uniform(0.8, 2.6, size=count)
        self.colors = [palette_colors[i % len(palette_colors)] for i in range(count)]

    def draw(self, draw: ImageDraw.ImageDraw, t_sec: float, bass: float, high: float) -> None:
        for i in range(self.count):
            px = (self.x0[i] + self.vx[i] * t_sec + 8.0 * math.sin(t_sec * 0.9 + self.phase[i])) % FX_W
            py = (self.y0[i] + self.vy[i] * t_sec) % FX_H
            tw = 0.55 + 0.45 * math.sin(t_sec * self.twinkle_hz[i] * 2.0 * math.pi + self.phase[i])
            r = self.radius[i] * (1.0 + 0.22 * bass)
            col = self.colors[i]
            # Big bokeh = soft translucent glow; tiny sparks = bright crisp highlights
            base_alpha = 65 if self.radius[i] >= 5.0 else 155
            alpha = int(min(255, base_alpha * tw * (0.75 + 0.55 * high + 0.35 * bass)))
            if alpha < 12:
                continue
            x0, y0, x1, y1 = int(px - r), int(py - r), int(px + r), int(py + r)
            draw.ellipse((x0, y0, x1, y1), fill=(col[0], col[1], col[2], alpha))


class _ShockwaveRing:
    __slots__ = ("born_t", "strength", "color")

    def __init__(self, born_t: float, strength: float, color: tuple[int, int, int]) -> None:
        self.born_t = born_t
        self.strength = strength
        self.color = color


def _sample_zoomed_bg(bg_padded: np.ndarray, zoom: float, pan_x: float, pan_y: float) -> np.ndarray:
    """Fast, crisp crop+zoom of the oversized 2048x1152 background onto 1920x1080."""
    crop_w = max(1720, int(round(VIDEO_W / zoom)))
    crop_h = max(968, int(round(VIDEO_H / zoom)))
    cx = BG_PAD_W * 0.46 + pan_x
    cy = BG_PAD_H * 0.52 + pan_y
    x0 = max(0, min(BG_PAD_W - crop_w, int(round(cx - crop_w / 2))))
    y0 = max(0, min(BG_PAD_H - crop_h, int(round(cy - crop_h / 2))))
    if crop_w == VIDEO_W and crop_h == VIDEO_H:
        return bg_padded[y0 : y0 + crop_h, x0 : x0 + crop_w].copy()
    # Fast vectorized NumPy nearest-grid resampling (5x faster than PIL 1080p bilinear; smooth at 30fps!)
    ys = np.linspace(y0, y0 + crop_h - 1, VIDEO_H).astype(np.int32)
    xs = np.linspace(x0, x0 + crop_w - 1, VIDEO_W).astype(np.int32)
    return bg_padded[np.ix_(ys, xs)]


def _apply_rgb_split(frame_rgb: np.ndarray, shift_px: int) -> None:
    """Punchy subtle club chromatic split on strong bass drops."""
    if shift_px <= 0:
        return
    r_shifted = np.empty_like(frame_rgb[:, :, 0])
    r_shifted[:, shift_px:] = frame_rgb[:, :-shift_px, 0]
    r_shifted[:, :shift_px] = frame_rgb[:, :shift_px, 0]

    b_shifted = np.empty_like(frame_rgb[:, :, 2])
    b_shifted[:, :-shift_px] = frame_rgb[:, shift_px:, 2]
    b_shifted[:, -shift_px:] = frame_rgb[:, -shift_px:, 2]

    frame_rgb[:, :, 0] = r_shifted
    frame_rgb[:, :, 2] = b_shifted


def _build_floor_eq_rgba(bands_44: np.ndarray, primary: tuple[int, int, int], secondary: tuple[int, int, int], strength: float) -> np.ndarray:
    """Wide glowing neon floor audio spectrum with glossy downward floor reflection."""
    img = Image.new("RGBA", (FLOOR_EQ_W, FLOOR_EQ_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    n = len(bands_44)
    baseline_y = 78
    max_bar_h = 70.0 * strength
    slot_w = FLOOR_EQ_W / n
    bar_w = max(6, int(slot_w * 0.56))

    c_left = np.array([72, 244, 255], dtype=np.float32)
    c_mid = np.array(primary, dtype=np.float32)
    c_right = np.array(secondary, dtype=np.float32)

    for i in range(n):
        t = i / max(1, n - 1)
        if t < 0.5:
            col_f = c_left * (1.0 - t * 2.0) + c_mid * (t * 2.0)
        else:
            col_f = c_mid * (1.0 - (t - 0.5) * 2.0) + c_right * ((t - 0.5) * 2.0)
        r, g, b = int(col_f[0]), int(col_f[1]), int(col_f[2])

        val = float(bands_44[i])
        # Edge taper so spectrum melts cleanly at left/right ends
        taper = math.sin(t * math.pi) ** 0.45
        h = max(3, int(round(3 + max_bar_h * val * taper)))
        x0 = int(round(i * slot_w + (slot_w - bar_w) * 0.5))
        x1 = x0 + bar_w

        # Main bright neon bar
        a_main = int(min(245, (145 + 100 * val) * strength))
        draw.rounded_rectangle((x0, baseline_y - h, x1, baseline_y), radius=3, fill=(r, g, b, a_main))
        # Hot white tip
        if h > 10:
            draw.rounded_rectangle((x0, baseline_y - h, x1, baseline_y - h + 4), radius=2, fill=(245, 252, 255, a_main))
        # Soft glossy floor reflection underneath
        rh = max(2, int(h * 0.44))
        a_refl = int(min(115, (55 + 55 * val) * strength))
        draw.rounded_rectangle((x0, baseline_y + 3, x1, baseline_y + 3 + rh), radius=2, fill=(r, g, b, a_refl))

    # Subtle glowing horizon laser line under bars
    draw.line([(0, baseline_y + 1), (FLOOR_EQ_W, baseline_y + 1)], fill=(140, 240, 255, int(90 * strength)), width=2)
    return np.asarray(img, dtype=np.uint8)


def _draw_style_fx(
    draw: ImageDraw.ImageDraw, t: float, bass: float, high: float,
    bands: np.ndarray, primary: tuple[int, int, int], secondary: tuple[int, int, int],
    style: str,
) -> None:
    """Draw at quarter resolution; the cover and timer are composited later."""
    colors = (primary, secondary, (100, 235, 255))
    energy = 0.35 + 0.65 * bass
    if style == "lasers":
        for side, origin in enumerate(((45, 28), (285, 24))):
            for ray in range(9):
                angle = 0.3 + ray * 0.14 + math.sin(t * 0.7 + side * 2.0) * 0.4
                spread = 90 + 140 * energy
                end = (origin[0] + math.cos(angle + side * 0.8) * spread,
                       origin[1] + math.sin(angle + side * 0.8) * 310)
                draw.line([origin, end], fill=(*colors[(ray + side) % 3], int(85 + 120 * energy)), width=1)
        y = 110 + 65 * math.sin(t * 0.65)
        draw.line([(0, y), (FX_W, y + 22)], fill=(*secondary, int(75 + 100 * high)), width=1)
    elif style == "orbit":
        cx, cy = 162, 137
        radius = 52 + 13 * bass
        for i in range(88):
            angle = i * math.tau / 88 + t * 0.16
            height = 5 + float(bands[(i * len(bands) // 88) % len(bands)]) * 33
            start = (cx + math.cos(angle) * radius, cy + math.sin(angle) * radius)
            end = (cx + math.cos(angle) * (radius + height), cy + math.sin(angle) * (radius + height))
            draw.line([start, end], fill=(*colors[i // 30 % 3], 205), width=2)
        for i in range(3):
            r = radius - 12 + i * 18
            angle = t * (35 + i * 17) + i * 120
            draw.arc((cx-r, cy-r, cx+r, cy+r), angle, angle+75, fill=(*colors[i], 180), width=2)
            a = math.radians(angle)
            x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
            draw.ellipse((x-2, y-2, x+2, y+2), fill=(*colors[i], 245))
    elif style == "aurora":
        for ribbon in range(5):
            points = []
            for x in range(-10, FX_W + 11, 8):
                y = 58 + ribbon * 22 + math.sin(x * 0.012 + t * 0.42 + ribbon * 0.7) * (22 + bass * 12)
                y += math.sin(x * 0.026 - t * 0.3) * 12
                points.append((x, y))
            width = 8 + ribbon * 2 + high * 4
            polygon = points + [(x, y + width) for x, y in reversed(points)]
            draw.polygon(polygon, fill=(*colors[ribbon % 3], 68 + int(55 * energy)))
            draw.line(points, fill=(*colors[ribbon % 3], 115), width=1)
    elif style == "warp":
        # Fixed low-discrepancy star seeds keep motion deterministic at any fps.
        cx, cy = 164, 135
        for i in range(90):
            angle = i * 2.39996323
            depth = (i * 0.61803399 + t * 0.19) % 1.0
            radius = 8 + depth ** 2 * 350 * (1 + bass * 0.12)
            tail = max(3, depth * (8 + 27 * bass + 8 * high))
            x, y = cx + math.cos(angle) * radius, cy + math.sin(angle) * radius * 0.75
            x0, y0 = cx + math.cos(angle) * (radius-tail), cy + math.sin(angle) * (radius-tail) * 0.75
            draw.line([(x0, y0), (x, y)], fill=(*colors[i % 3], int(45 + 185 * depth)), width=1 if depth < 0.7 else 2)
    elif style == "synthwave":
        horizon = 150
        for i in range(-7, 9):
            draw.line([(164 + i * 9, horizon), (164 + i * 65, FX_H)], fill=(*primary, 130), width=1)
        for i in range(13):
            depth = ((i / 13 + t * 0.17) % 1.0) ** 2
            y = horizon + depth * (FX_H - horizon)
            draw.line([(0, y), (FX_W, y)], fill=(*secondary, int(60 + depth * 125)), width=1)
        radius = 40 + bass * 7
        for i in range(13):
            y = -radius + (i + 0.5) * 2 * radius / 13
            half = math.sqrt(max(0, radius * radius - y * y))
            draw.line([(164-half, 93+y), (164+half, 93+y)], fill=(*colors[i % 2], 170), width=3)
    elif style == "glitch":
        tick = int(t * 9)
        for i in range(17):
            x = (i * 79 + tick * 31) % FX_W
            y = (i * 47 + tick * 13) % FX_H
            width = 5 + (i * 17 % 42) * energy
            draw.line([(x, y), (x+width, y)], fill=(*colors[i % 3], int(65 + 120 * high)), width=1)
        for y in range(0, FX_H, 9):
            draw.line([(0, y), (FX_W, y)], fill=(*primary, 22), width=1)


def _apply_glitch_slices(frame: np.ndarray, t: float, bass: float) -> None:
    """Small rhythmic horizontal displacements on the background only."""
    if bass < 0.5:
        return
    tick = int(t * 8)
    if tick % 4 == 3:
        return
    for i in range(4):
        y = (tick * 83 + i * 227) % (frame.shape[0] - 25)
        shift = int((8 + bass * 30) * (1 if (i + tick) % 2 else -1))
        frame[y:y+12+i*3] = np.roll(frame[y:y+12+i*3], shift, axis=1)


def _render_fx_glow_layer(
    t_sec: float,
    bass: float,
    high: float,
    rings: list[_ShockwaveRing],
    particles: _ParticleSystem | None,
    scene: PreparedScene,
    preset: FxPreset,
    bands_44: np.ndarray,
) -> np.ndarray:
    """Renders sweeping club spotlights, speaker shockwaves, and luminous bokeh on 480x270 additive layer."""
    fx_img = Image.new("RGBA", (FX_W, FX_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fx_img)

    p_rgb = scene.palette.primary_rgb
    s_rgb = scene.palette.secondary_rgb
    cyan = (72, 242, 255)

    # 1. Sweeping Volumetric Club Spotlights from gym ceiling
    if preset.beams_strength > 0.0:
        bs = preset.beams_strength
        a1 = int(min(145, (34 + 58 * bass) * bs))
        a2 = int(min(145, (30 + 54 * bass) * bs))
        a3 = int(min(125, (24 + 48 * high) * bs))

        sway1 = math.sin(t_sec * 0.95) * 85.0
        sway2 = math.cos(t_sec * 0.72 + 1.1) * 95.0
        sway3 = math.sin(t_sec * 1.25 + 2.3) * 70.0

        # Beam 1 (left ceiling -> sweeping across props)
        draw.polygon([(85, 0), (132, 0), (int(210 + sway1), FX_H), (int(85 + sway1), FX_H)], fill=(*cyan, a1))
        # Beam 2 (center ceiling -> sweeping magenta/primary)
        draw.polygon([(225, 0), (275, 0), (int(330 + sway2), FX_H), (int(195 + sway2), FX_H)], fill=(*p_rgb, a2))
        # Beam 3 (right-center ceiling -> grazing the cover card & sneakers)
        draw.polygon([(330, 0), (372, 0), (int(445 + sway3), FX_H), (int(325 + sway3), FX_H)], fill=(*s_rgb, a3))

        # Subtle horizontal neon laser scanline near upper gym ceiling pulsing to hi-hats
        ly = int(42 + 14 * math.sin(t_sec * 1.4))
        draw.line([(0, ly), (FX_W, ly + int(18 * math.cos(t_sec * 0.8)))], fill=(*p_rgb, int(min(165, (45 + 95 * high) * bs))), width=2)

    # 2. Expanding Acoustic Shockwaves emanating directly from the kettlebell-subwoofer cone!
    if preset.shockwave_strength > 0.0 and rings:
        # Center of kettlebell subwoofer cone in quarter-res (approx x=144, y=162 on 480x270)
        sx, sy = 144, 162
        for ring in rings:
            age = t_sec - ring.born_t
            if age < 0.0 or age > 0.78:
                continue
            prog = age / 0.78
            ease = 1.0 - (1.0 - prog) ** 2.2
            rad = 18.0 + 135.0 * ease
            alpha = int(min(220, (1.0 - prog) ** 1.6 * 175.0 * ring.strength * preset.shockwave_strength))
            if alpha < 8:
                continue
            width = max(1, int(round(5.0 * (1.0 - prog * 0.65))))
            col = ring.color
            draw.ellipse((int(sx - rad), int(sy - rad), int(sx + rad), int(sy + rad)), outline=(*col, alpha), width=width)

    # 3. Floating Luminous Bokeh & Rising Club Sparks
    if particles is not None and preset.particles_count > 0:
        particles.draw(draw, t_sec, bass, high)

    _draw_style_fx(draw, t_sec, bass, high, bands_44, p_rgb, s_rgb, preset.style)

    # Soft optical blur on quarter-res -> dreamy cinema glow when upscaled 4x!
    fx_blurred = fx_img.filter(ImageFilter.GaussianBlur(radius=3.2))
    fx_rgb = Image.new("RGB", (FX_W, FX_H), (0, 0, 0))
    fx_rgb.paste(fx_blurred, (0, 0), fx_blurred)
    if preset.style != "club":
        # Preserve the sharp laser/spectrum cores while retaining optical glow.
        core = Image.new("RGB", (FX_W, FX_H), (0, 0, 0))
        core.paste(fx_img, (0, 0), fx_img)
        combined = np.asarray(fx_rgb, dtype=np.uint16) + np.asarray(core, dtype=np.uint16) * 2 // 5
        return np.minimum(combined, 255).astype(np.uint8)
    return np.asarray(fx_rgb, dtype=np.uint8)


def _apply_card_glare(frame_rgb: np.ndarray, card_x: int, card_y: int, card_mask: np.ndarray, t_sec: float, strength: float) -> None:
    """Sweeps a sleek diagonal glossy light reflection across the YesBeat cover card every 3.8s."""
    if strength <= 0.0:
        return
    cycle = t_sec % 3.8
    if cycle > 1.15:
        return
    prog = cycle / 1.15  # 0..1
    # Diagonal band coordinate: x + 0.55*y sweeps from -120 to CARD_W + 0.55*CARD_H + 120
    total_span = CARD_W + 0.55 * CARD_H + 240.0
    pos = -120.0 + prog * total_span

    roi = frame_rgb[card_y : card_y + CARD_H, card_x : card_x + CARD_W]
    ys = np.arange(CARD_H, dtype=np.float32)[:, None]
    xs = np.arange(CARD_W, dtype=np.float32)[None, :]
    dist = np.abs((xs + 0.55 * ys) - pos)
    band = np.clip(1.0 - dist / 68.0, 0.0, 1.0) ** 2.2
    glare_val = (band * (card_mask.astype(np.float32) / 255.0) * (62.0 * strength)).astype(np.uint16)[:, :, None]
    summed = roi.astype(np.uint16) + glare_val
    np.clip(summed, 0, 255, out=summed)
    roi[:] = summed.astype(np.uint8)


def _compose_frame(
    scene: PreparedScene,
    t_sec: float,
    sec_int: int,
    bass: float,
    high: float,
    bands_16: np.ndarray,
    bands_44: np.ndarray,
    rings: list[_ShockwaveRing],
    particles: _ParticleSystem | None,
    timer_patch: np.ndarray,
    preset: FxPreset,
) -> np.ndarray:
    # 1. Camera beat-zoom + slow cinematic breathing on oversized AI background
    drift_zoom = 1.0 + 0.022 * (0.5 + 0.5 * math.sin(t_sec * 0.45)) * preset.zoom_strength
    kick_zoom = 0.032 * bass * preset.zoom_strength
    zoom = min(1.064, drift_zoom + kick_zoom)
    pan_x = math.sin(t_sec * 0.55) * 18.0 * preset.zoom_strength
    pan_y = math.cos(t_sec * 0.42) * 10.0 * preset.zoom_strength
    frame = _sample_zoomed_bg(scene.bg_padded_rgb, zoom, pan_x, pan_y)

    if preset.style == "glitch":
        _apply_glitch_slices(frame, t_sec, bass)

    # 2. Punchy RGB chromatic split on heavy bass kicks
    if preset.rgb_split_px > 0 and bass > 0.62:
        shift = max(1, int(round(((bass - 0.62) / 0.38) * preset.rgb_split_px)))
        _apply_rgb_split(frame, shift)

    # 3. Combine half-res optical bloom + card halo + quarter-res dynamic FX (beams, shockwaves, bokeh)
    bloom_q = int(round((0.18 + 0.72 * bass) * preset.bloom_strength * 256.0))
    halo_q = int(round((0.25 + 0.65 * bass * max(0.3, preset.bloom_strength)) * 256.0))
    fx_q = _render_fx_glow_layer(t_sec, bass, high, rings, particles, scene, preset, bands_44)
    # Fast 2x upscale of already-blurred quarter-res FX -> half-res (540x960)
    fx_half = fx_q.repeat(2, axis=0).repeat(2, axis=1).astype(np.uint16)

    half_glow = (
        ((scene.bg_bloom_half.astype(np.uint16) * bloom_q) >> 8)
        + ((scene.card_halo_half.astype(np.uint16) * halo_q) >> 8)
        + fx_half
    )
    np.clip(half_glow, 0, 255, out=half_glow)
    # Fast 2x upscale of soft optical glow -> 1080p (visually identical to bilinear on blurred glow, 6x faster!)
    full_glow_u8 = half_glow.astype(np.uint8).repeat(2, axis=0).repeat(2, axis=1)
    # Saturated uint8 addition without float32/uint16 full-frame allocation
    room = 255 - frame
    frame += np.minimum(full_glow_u8, room)

    # 4. Wide neon floor spectrum visualizer + reflection
    if preset.floor_eq_strength > 0.0:
        floor_eq = _build_floor_eq_rgba(bands_44, scene.palette.primary_rgb, scene.palette.secondary_rgb, preset.floor_eq_strength)
        blend_rgba_roi(frame, floor_eq, FLOOR_EQ_X, FLOOR_EQ_Y)

    # 5. Levitating YesBeat Cover Card + floor reflection + sweeping glare + cover equalizer
    float_dy = int(round(math.sin(t_sec * 1.9) * preset.card_float_px - bass * (preset.card_float_px * 0.55)))
    cur_card_y = CARD_Y + float_dy
    blend_rgba_roi(frame, scene.card_refl_rgba, CARD_X, CARD_Y + CARD_H + 4 - float_dy // 2)
    blend_rgba_roi(frame, scene.card_rgba, CARD_X, cur_card_y)
    _apply_card_glare(frame, CARD_X, cur_card_y, scene.card_mask, t_sec, preset.glare_strength)

    eq_patch = render_equalizer_rgba(bands_16, scene.palette)
    blend_rgba_roi(frame, eq_patch, CARD_X + EQ_REL_X, cur_card_y + EQ_REL_Y)

    # 6. Top-left YESBEAT badge & Bottom-left live gradient timer
    blend_rgba_roi(frame, scene.badge_rgba, BADGE_X - 20, BADGE_Y - 20)
    blend_rgba_roi(frame, timer_patch, TIMER_X, TIMER_Y)
    return frame


def render_single_preview_frame(scene: PreparedScene, fx_level: str = "max") -> np.ndarray:
    """Renders a lively representative preview frame (at t=1.6s mid-beat) for the GUI."""
    preset = FX_PRESETS.get(fx_level, FX_PRESETS["max"])
    palette_cols = [(72, 242, 255), scene.palette.primary_rgb, scene.palette.secondary_rgb, (255, 245, 255)]
    particles = _ParticleSystem(preset.particles_count, palette_cols)
    rings = [_ShockwaveRing(born_t=1.25, strength=0.95, color=(72, 242, 255))]
    bands_16 = np.array([0.88, 0.76, 0.62, 0.48, 0.34, 0.24, 0.16, 0.10] + [0.06] * 8, dtype=np.float32)
    xs = np.linspace(0.0, 1.0, 44, dtype=np.float32)
    bands_44 = np.clip(0.35 + 0.55 * np.abs(np.sin(xs * 14.0 + 0.7)) * np.sin(xs * np.pi), 0.1, 1.0)
    timer_patch = render_timer_rgba(1)
    return _compose_frame(
        scene=scene,
        t_sec=1.6,
        sec_int=1,
        bass=0.72,
        high=0.65,
        bands_16=bands_16,
        bands_44=bands_44,
        rings=rings,
        particles=particles,
        timer_patch=timer_patch,
        preset=preset,
    )


def render_promo_video(
    scene: PreparedScene,
    audio_path: Path,
    output_mp4: Path,
    duration_sec: float = 20.0,
    start_sec: float = 0.0,
    fps: int = 30,
    fx_level: str = "max",
    on_progress: Callable[[str, int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Path:
    ffmpeg_exe = find_ffmpeg()
    preset = FX_PRESETS.get(fx_level, FX_PRESETS["max"])
    audio_total = probe_audio_duration(audio_path)
    actual_dur = max(3.0, min(duration_sec, max(3.0, audio_total - start_sec)))
    total_frames = int(round(actual_dur * fps))

    if on_progress:
        on_progress("Анализ битов, бочки и спектра музыки…", 5)

    feats = analyze_audio_features(audio_path, start_sec, actual_dur, fps=fps)

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = max(0.5, actual_dur - 1.3)
    af_filter = f"afade=t=in:st=0:d=0.45,afade=t=out:st={fade_out_start:.2f}:d=1.25"

    cmd = [
        ffmpeg_exe,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{VIDEO_W}x{VIDEO_H}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-t",
        f"{actual_dur:.3f}",
        "-i",
        str(audio_path),
        "-af",
        af_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(output_mp4),
    ]

    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )

    palette_cols = [(72, 242, 255), scene.palette.primary_rgb, scene.palette.secondary_rgb, (255, 245, 255)]
    particles = _ParticleSystem(preset.particles_count, palette_cols)
    active_rings: list[_ShockwaveRing] = []
    ring_color_idx = 0
    timer_cache: dict[int, np.ndarray] = {}

    try:
        assert proc.stdin is not None
        for f_idx in range(total_frames):
            if is_cancelled and is_cancelled():
                proc.kill()
                raise InterruptedError("Рендер видео отменён.")

            t_sec = f_idx / fps
            bass = float(feats.bass[f_idx])
            high = float(feats.high[f_idx])

            if float(feats.bass_onset[f_idx]) > 0.0:
                col = palette_cols[ring_color_idx % 3]
                ring_color_idx += 1
                active_rings.append(_ShockwaveRing(born_t=t_sec, strength=float(feats.bass_onset[f_idx]), color=col))
            active_rings = [r for r in active_rings if (t_sec - r.born_t) <= 0.80]

            sec_now = f_idx // fps
            t_patch = timer_cache.get(sec_now)
            if t_patch is None:
                t_patch = render_timer_rgba(sec_now)
                timer_cache[sec_now] = t_patch

            frame = _compose_frame(
                scene=scene,
                t_sec=t_sec,
                sec_int=sec_now,
                bass=bass,
                high=high,
                bands_16=feats.bands_16[f_idx],
                bands_44=feats.bands_44[f_idx],
                rings=active_rings,
                particles=particles,
                timer_patch=t_patch,
                preset=preset,
            )

            proc.stdin.write(frame.tobytes())

            if on_progress and (f_idx % 15 == 0 or f_idx == total_frames - 1):
                pct = 10 + int(88 * (f_idx + 1) / total_frames)
                on_progress(f"Рендер видео с FX: кадр {f_idx + 1}/{total_frames}", pct)

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait(timeout=60)
        if ret != 0:
            raise RuntimeError(f"Ошибка FFmpeg (код {ret}): {stderr_out[-400:]}")
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise

    if on_progress:
        on_progress("Готово!", 100)
    return output_mp4
