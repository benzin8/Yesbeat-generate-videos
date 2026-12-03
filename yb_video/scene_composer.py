from __future__ import annotations

import colorsys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

VIDEO_W = 1920
VIDEO_H = 1080

# Oversized background buffer for smooth camera beat-zoom & cinematic drift
BG_PAD_W = 2048
BG_PAD_H = 1152

# Cover card placement on 1920x1080 canvas (4:5 aspect ratio matching YesBeat post/*.jpg)
CARD_W = 524
CARD_H = 655
CARD_X = 1296
CARD_Y = 148
CARD_RADIUS = 26

# Cover equalizer ROI (relative to card coordinates)
EQ_W = 438
EQ_H = 58
EQ_REL_X = (CARD_W - EQ_W) // 2
EQ_REL_Y = CARD_H - 92

# Timer ROI at bottom-left
TIMER_X = 96
TIMER_Y = 724
TIMER_W = 560
TIMER_H = 220

# YESBEAT badge position at top-left
BADGE_X = 96
BADGE_Y = 82
BADGE_W = 304
BADGE_H = 64


@dataclass
class CoverPalette:
    primary_rgb: tuple[int, int, int]
    secondary_rgb: tuple[int, int, int]
    primary_name: str
    secondary_name: str


def _hue_to_color_name(h_deg: float, s: float, v: float) -> str:
    if s < 0.18:
        return "icy white" if v > 0.7 else "silver"
    if h_deg < 18 or h_deg >= 345:
        return "hot crimson-pink"
    if h_deg < 42:
        return "warm sunset coral-orange"
    if h_deg < 68:
        return "golden amber"
    if h_deg < 150:
        return "electric emerald"
    if h_deg < 205:
        return "glowing cyan-turquoise"
    if h_deg < 255:
        return "electric cobalt blue"
    if h_deg < 295:
        return "neon violet-purple"
    return "vibrant magenta-pink"


def extract_cover_palette(cover_path: Path) -> CoverPalette:
    with Image.open(cover_path) as im:
        small = im.convert("RGB").resize((96, 120), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    pixels = arr.reshape(-1, 3)

    buckets: list[list[float]] = [[] for _ in range(12)]
    bucket_rgbs: list[list[np.ndarray]] = [[] for _ in range(12)]
    for rgb in pixels:
        r, g, b = float(rgb[0]), float(rgb[1]), float(rgb[2])
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        if s < 0.25 or v < 0.25:
            continue
        b_idx = int(h * 12) % 12
        weight = (s ** 1.3) * (v ** 1.1)
        buckets[b_idx].append(weight)
        bucket_rgbs[b_idx].append(rgb)

    scores = [(sum(w), idx) for idx, w in enumerate(buckets) if w]
    scores.sort(reverse=True)

    if not scores:
        return CoverPalette((80, 240, 255), (245, 110, 225), "glowing cyan", "vibrant magenta-pink")

    idx1 = scores[0][1]
    idx2 = idx1
    for _, cand in scores[1:]:
        dist = min(abs(cand - idx1), 12 - abs(cand - idx1))
        if dist >= 2:
            idx2 = cand
            break

    def _representative_rgb(b_idx: int) -> tuple[tuple[int, int, int], str]:
        mean_rgb = np.mean(bucket_rgbs[b_idx], axis=0)
        h, s, v = colorsys.rgb_to_hsv(float(mean_rgb[0]), float(mean_rgb[1]), float(mean_rgb[2]))
        s_boost = min(1.0, max(0.68, s * 1.18))
        v_boost = min(1.0, max(0.90, v * 1.15))
        rr, gg, bb = colorsys.hsv_to_rgb(h, s_boost, v_boost)
        rgb_int = (int(rr * 255), int(gg * 255), int(bb * 255))
        return rgb_int, _hue_to_color_name(h * 360.0, s_boost, v_boost)

    c1, n1 = _representative_rgb(idx1)
    if idx2 == idx1:
        h1, s1, v1 = colorsys.rgb_to_hsv(c1[0] / 255.0, c1[1] / 255.0, c1[2] / 255.0)
        h2 = (h1 + 0.42) % 1.0
        r2, g2, b2 = colorsys.hsv_to_rgb(h2, 0.80, 0.96)
        c2 = (int(r2 * 255), int(g2 * 255), int(b2 * 255))
        n2 = _hue_to_color_name(h2 * 360.0, 0.80, 0.96)
    else:
        c2, n2 = _representative_rgb(idx2)

    return CoverPalette(c1, c2, n1, n2)


def build_scene_prompt(section_name: str, bpm_label: str, palette: CoverPalette) -> str:
    genre_hint = section_name.strip() or "Fitness Dance Music"
    bpm_hint = f" ({bpm_label} workout energy)" if bpm_label else ""
    return (
        f"Distant wide-angle 24mm establishing photograph taken from 4 meters away inside a spacious dark modern "
        f"fitness gym at night, inspired by '{genre_hint}'{bpm_hint}. "
        f"CRITICAL SCALE & 16:9 BAND FRAMING: Keep the camera FAR BACK so the objects look small, compact, and "
        f"surrounded by lots of open dark room air (matching a wide 16:9 video frame cropped from y=28% to y=72%). "
        f"Inside that central horizontal band (y=28%..72%): "
        f"- Upper background (y=28%..46%): distant out-of-focus gym ceiling with glowing {palette.secondary_name} and "
        f"cyan bokeh lights and distant dark workout rack silhouettes on the far left (x=4%..24%). "
        f"- Center-left mid-ground (x=26%..58%, y=44%..66%): a compact black exercise mat on the dark floor holding "
        f"three SMALL hero props (the bottle max 20% of total image height, kettlebell max 14% of total image height): "
        f"(1) a sleek {palette.primary_name} metallic kettlebell with a built-in round subwoofer speaker cone, "
        f"(2) beside it, a glowing frosted sports water bottle radiating soft {palette.primary_name} and "
        f"{palette.secondary_name} light onto the mat, "
        f"(3) a pair of stylish athletic sneakers next to the bottle catching neon rim light. "
        f"- Right side (x=60%..100%) and foreground floor (y=64%..74%): completely empty, spacious dark glossy gym "
        f"floor with soft neon reflections and blurred distant dark room depth (reserved for an overlay card). "
        f"Strictly NO close-up macro zoom, NO text, NO letters, NO numbers, NO logos, NO posters, NO watermarks."
    )


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    win_fonts = Path(r"C:\Windows\Fonts")
    candidates = (
        ["arialbd.ttf", "ariblk.ttf", "segoeuib.ttf", "calibrib.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf"]
    )
    if size >= 110:
        candidates = ["ariblk.ttf", "segoeuib.ttf", "arialbd.ttf"]
    for name in candidates:
        fp = win_fonts / name
        if fp.is_file():
            try:
                return ImageFont.truetype(str(fp), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _horizontal_gradient(width: int, height: int, stops: list[tuple[float, tuple[int, int, int]]]) -> Image.Image:
    xs = np.linspace(0.0, 1.0, width, dtype=np.float32)
    row = np.zeros((width, 3), dtype=np.uint8)
    for ch in range(3):
        xp = [s[0] for s in stops]
        fp = [s[1][ch] for s in stops]
        row[:, ch] = np.clip(np.interp(xs, xp, fp), 0, 255).astype(np.uint8)
    arr = np.broadcast_to(row[None, :, :], (height, width, 3)).copy()
    return Image.fromarray(arr, mode="RGB")


def _fit_cover_size(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src = img.convert("RGB")
    sw, sh = src.size
    target_ratio = target_w / target_h
    src_ratio = sw / sh
    if src_ratio > target_ratio:
        new_w = int(sh * target_ratio)
        left = (sw - new_w) // 2
        cropped = src.crop((left, 0, left + new_w, sh))
    else:
        new_h = int(sw / target_ratio)
        top = int((sh - new_h) * 0.55)
        cropped = src.crop((0, top, sw, top + new_h))
    return cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)


def fit_ai_background_to_stage(bg_img: Image.Image, target_w: int = BG_PAD_W, target_h: int = BG_PAD_H) -> Image.Image:
    """Full-bleed, razor-sharp edge-to-edge 16:9 stage fill with auto-framing on the central 16:9 band."""
    src = bg_img.convert("RGB")
    sw, sh = src.size
    target_ratio = target_w / target_h
    src_ratio = sw / sh

    if src_ratio >= target_ratio:
        new_w = int(round(sh * target_ratio))
        left = (sw - new_w) // 2
        cropped = src.crop((left, 0, left + new_w, sh))
    else:
        new_h = int(round(sw / target_ratio))
        # Center around y=27.5%..72.5% (exact 16:9 band specified in build_scene_prompt)
        top = int(round((sh - new_h) * 0.50))
        top = max(0, min(sh - new_h, top))
        cropped = src.crop((0, top, sw, top + new_h))

    full = cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)

    arr = np.asarray(full, dtype=np.float32)
    xx = np.linspace(0.0, 1.0, target_w, dtype=np.float32)[None, :]
    yy = np.linspace(0.0, 1.0, target_h, dtype=np.float32)[:, None]
    bl_shade = 1.0 - 0.32 * np.exp(-(((xx - 0.12) / 0.19) ** 2 + ((yy - 0.85) / 0.22) ** 2))
    arr = np.clip(arr * bl_shade[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def create_fallback_studio_background(
    cover_path: Path, palette: CoverPalette, target_w: int = BG_PAD_W, target_h: int = BG_PAD_H
) -> Image.Image:
    """Rich atmospheric neon studio stage when AI background is not used."""
    with Image.open(cover_path) as cov:
        wash = _fit_cover_size(cov, target_w, target_h).filter(ImageFilter.GaussianBlur(radius=68))
    wash = ImageEnhance.Brightness(wash).enhance(0.28)
    wash = ImageEnhance.Color(wash).enhance(1.45)

    canvas = Image.blend(Image.new("RGB", (target_w, target_h), (8, 10, 18)), wash, 0.78).convert("RGBA")

    # Neon ceiling tubes & bokeh orbs
    lights = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(lights)
    ldraw.line([(420, 40), (760, 155)], fill=(80, 245, 255, 210), width=14)
    ldraw.line([(920, 55), (1280, 120)], fill=(*palette.primary_rgb, 200), width=14)
    ldraw.line([(180, 140), (420, 195)], fill=(*palette.secondary_rgb, 180), width=10)
    for cx, cy, r, col, a in [
        (320, 240, 82, palette.secondary_rgb, 115),
        (640, 210, 96, palette.primary_rgb, 125),
        (960, 290, 78, (80, 245, 255), 115),
        (1140, 180, 68, palette.primary_rgb, 95),
    ]:
        ldraw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*col, a))
    canvas.alpha_composite(lights.filter(ImageFilter.GaussianBlur(radius=30)))

    # Glossy perspective studio floor with vibrant neon reflection pools
    arr = np.asarray(canvas.convert("RGB"), dtype=np.float32)
    yy = np.linspace(0.0, 1.0, target_h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, target_w, dtype=np.float32)[None, :]
    floor_mask = np.clip((yy - 0.61) / 0.06, 0.0, 1.0)[:, :, None]
    arr = arr * (1.0 - 0.50 * floor_mask)

    pool1 = np.exp(-(((xx - 0.36) / 0.20) ** 2 + ((yy - 0.79) / 0.12) ** 2))
    pool2 = np.exp(-(((xx - 0.56) / 0.22) ** 2 + ((yy - 0.84) / 0.12) ** 2))
    for ch in range(3):
        arr[:, :, ch] += pool1 * palette.primary_rgb[ch] * 0.42
        arr[:, :, ch] += pool2 * palette.secondary_rgb[ch] * 0.35

    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    return out


def build_yesbeat_badge_rgba(palette: CoverPalette) -> np.ndarray:
    """Returns RGBA sprite (BADGE_H+40, BADGE_W+40) with outer neon glow + crisp gradient bar."""
    pad = 20
    tw, th = BADGE_W + pad * 2, BADGE_H + pad * 2
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))

    glow = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle(
        (pad - 6, pad - 6, pad + BADGE_W + 6, pad + BADGE_H + 6),
        radius=10,
        fill=(*palette.secondary_rgb, 120),
    )
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(radius=12)))

    grad = _horizontal_gradient(
        BADGE_W,
        BADGE_H,
        [
            (0.0, (74, 244, 255)),
            (0.38, (186, 224, 255)),
            (0.68, (248, 164, 236)),
            (1.0, (250, 250, 255)),
        ],
    ).convert("RGBA")
    mask = Image.new("L", (BADGE_W, BADGE_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, BADGE_W - 1, BADGE_H - 1), radius=5, fill=255)

    font = _load_font(44, bold=True)
    tdraw = ImageDraw.Draw(grad)
    text = "YESBEAT"
    bbox = tdraw.textbbox((0, 0), text, font=font)
    w_txt, h_txt = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (BADGE_W - w_txt) // 2 - bbox[0]
    ty = (BADGE_H - h_txt) // 2 - bbox[1] - 1
    tdraw.text((tx, ty), text, font=font, fill=(16, 18, 26, 255))

    badge = Image.new("RGBA", (BADGE_W, BADGE_H), (0, 0, 0, 0))
    badge.paste(grad, (0, 0), mask)
    canvas.alpha_composite(badge, (pad, pad))
    return np.asarray(canvas, dtype=np.uint8)


def build_cover_card_rgba(cover_path: Path, palette: CoverPalette) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns (card_rgba [H,W,4], card_mask [H,W], reflection_rgba [175,W,4])."""
    with Image.open(cover_path) as raw_cov:
        cov_rgb = _fit_cover_size(raw_cov, CARD_W, CARD_H)

    yy = np.linspace(0.0, 1.0, CARD_H, dtype=np.float32)[:, None]
    card_arr = np.asarray(cov_rgb, dtype=np.float32)
    top_vignette = np.clip(yy / 0.09, 0.78, 1.0)[:, :, None]
    bot_vignette = (1.0 - 0.50 * np.clip((yy - 0.75) / 0.25, 0.0, 1.0))[:, :, None]
    card_arr = np.clip(card_arr * top_vignette * bot_vignette, 0, 255).astype(np.uint8)
    cov_toned = Image.fromarray(card_arr, mode="RGB")

    # Rounded mask
    card_mask = Image.new("L", (CARD_W, CARD_H), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle(
        (0, 0, CARD_W - 1, CARD_H - 1), radius=CARD_RADIUS, fill=255
    )

    card_rgba = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    card_rgba.paste(cov_toned.convert("RGBA"), (0, 0), card_mask)

    # Crisp glass rim highlight
    border = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        (0, 0, CARD_W - 1, CARD_H - 1),
        radius=CARD_RADIUS,
        outline=(*palette.secondary_rgb, 115),
        width=2,
    )
    card_rgba = Image.alpha_composite(card_rgba, border)

    # Glossy floor reflection strip
    refl_h = 170
    bottom_strip = cov_toned.crop((0, CARD_H - refl_h, CARD_W, CARD_H)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    bottom_strip = bottom_strip.filter(ImageFilter.GaussianBlur(radius=10))
    refl_alpha_1d = (np.linspace(1.0, 0.0, refl_h, dtype=np.float32) ** 1.8) * 115.0
    hx = np.clip(np.sin(np.linspace(0.0, np.pi, CARD_W, dtype=np.float32)), 0.0, 1.0) ** 0.45
    refl_alpha = np.clip(refl_alpha_1d[:, None] * hx[None, :], 0, 255).astype(np.uint8)
    refl_rgba = bottom_strip.convert("RGBA")
    refl_rgba.putalpha(Image.fromarray(refl_alpha, mode="L"))

    return (
        np.asarray(card_rgba, dtype=np.uint8),
        np.asarray(card_mask, dtype=np.uint8),
        np.asarray(refl_rgba, dtype=np.uint8),
    )


@dataclass
class PreparedScene:
    bg_padded_rgb: np.ndarray     # (BG_PAD_H, BG_PAD_W, 3) uint8 oversized for camera beat-zoom
    bg_bloom_half: np.ndarray     # (540, 960, 3) uint8 bright highlights for fast beat bloom
    card_rgba: np.ndarray         # (CARD_H, CARD_W, 4) uint8 floating cover card
    card_mask: np.ndarray         # (CARD_H, CARD_W) uint8
    card_refl_rgba: np.ndarray    # (170, CARD_W, 4) uint8 floor reflection
    card_halo_half: np.ndarray    # (540, 960, 3) uint8 reactive neon aura behind card
    badge_rgba: np.ndarray        # (BADGE_H+40, BADGE_W+40, 4) uint8 YESBEAT badge
    palette: CoverPalette
    preview_png_path: Path | None = None


def prepare_scene(
    background_path: Path | None,
    cover_path: Path,
    preview_save_path: Path | None = None,
) -> PreparedScene:
    palette = extract_cover_palette(cover_path)
    if background_path and background_path.is_file():
        with Image.open(background_path) as bg_raw:
            bg_pad = fit_ai_background_to_stage(bg_raw, BG_PAD_W, BG_PAD_H)
    else:
        bg_pad = create_fallback_studio_background(cover_path, palette, BG_PAD_W, BG_PAD_H)

    bg_padded_rgb = np.asarray(bg_pad, dtype=np.uint8)

    # Center 1920x1080 crop for precomputing half-res bloom & static preview
    ox = (BG_PAD_W - VIDEO_W) // 2
    oy = (BG_PAD_H - VIDEO_H) // 2
    bg_center_img = bg_pad.crop((ox, oy, ox + VIDEO_W, oy + VIDEO_H))

    # Half-res optical bloom map (extracts neon bottle, speaker chrome, ceiling tubes!)
    half_img = bg_center_img.resize((VIDEO_W // 2, VIDEO_H // 2), Image.Resampling.BILINEAR)
    half_arr = np.asarray(half_img, dtype=np.float32)
    luma = (0.299 * half_arr[:, :, 0] + 0.587 * half_arr[:, :, 1] + 0.114 * half_arr[:, :, 2]) / 255.0
    hi_mask = np.clip((luma - 0.30) / 0.50, 0.0, 1.0)[:, :, None]
    hi_img = Image.fromarray(np.clip(half_arr * hi_mask, 0, 255).astype(np.uint8), mode="RGB")
    bg_bloom_half = np.asarray(hi_img.filter(ImageFilter.GaussianBlur(radius=18)), dtype=np.uint8)

    # Half-res neon aura behind cover card
    halo = Image.new("RGB", (VIDEO_W // 2, VIDEO_H // 2), (0, 0, 0))
    ImageDraw.Draw(halo).rounded_rectangle(
        (CARD_X // 2 - 10, CARD_Y // 2 - 10, (CARD_X + CARD_W) // 2 + 10, (CARD_Y + CARD_H) // 2 + 10),
        radius=CARD_RADIUS // 2 + 6,
        fill=palette.primary_rgb,
        outline=palette.secondary_rgb,
        width=10,
    )
    card_halo_half = np.asarray(halo.filter(ImageFilter.GaussianBlur(radius=34)), dtype=np.uint8)

    card_rgba, card_mask, card_refl_rgba = build_cover_card_rgba(cover_path, palette)
    badge_rgba = build_yesbeat_badge_rgba(palette)

    scene = PreparedScene(
        bg_padded_rgb=bg_padded_rgb,
        bg_bloom_half=bg_bloom_half,
        card_rgba=card_rgba,
        card_mask=card_mask,
        card_refl_rgba=card_refl_rgba,
        card_halo_half=card_halo_half,
        badge_rgba=badge_rgba,
        palette=palette,
        preview_png_path=preview_save_path,
    )

    if preview_save_path:
        from .video_renderer import render_single_preview_frame

        frame = render_single_preview_frame(scene, fx_level="max")
        preview_save_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(frame, mode="RGB").save(preview_save_path, format="PNG")

    return scene


def render_timer_rgba(seconds_elapsed: int) -> np.ndarray:
    """Renders M:SS timer with the cyan -> lavender-pink gradient from the reference screenshot."""
    mins = max(0, seconds_elapsed) // 60
    secs = max(0, seconds_elapsed) % 60
    label = f"{mins}:{secs:02d}"

    font = _load_font(162, bold=True)
    mask = Image.new("L", (TIMER_W, TIMER_H), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.text((8, 8), label, font=font, fill=255)

    shadow_alpha = mask.filter(ImageFilter.GaussianBlur(radius=12))
    out = Image.new("RGBA", (TIMER_W, TIMER_H), (0, 0, 0, 0))
    sh_layer = Image.new("RGBA", (TIMER_W, TIMER_H), (6, 8, 18, 255))
    sh_layer.putalpha(ImageEnhance.Brightness(shadow_alpha).enhance(0.82))
    out.paste(sh_layer, (0, 6), sh_layer)

    bbox = mdraw.textbbox((8, 8), label, font=font)
    tw = max(80, bbox[2] - bbox[0])
    grad_text = _horizontal_gradient(
        tw,
        TIMER_H,
        [
            (0.0, (68, 242, 255)),
            (0.35, (148, 206, 255)),
            (0.72, (220, 160, 250)),
            (1.0, (246, 232, 255)),
        ],
    )
    grad_full = Image.new("RGB", (TIMER_W, TIMER_H), (246, 232, 255))
    grad_full.paste(grad_text, (bbox[0], 0))
    txt_rgba = grad_full.convert("RGBA")
    txt_rgba.putalpha(mask)
    out = Image.alpha_composite(out, txt_rgba)
    return np.asarray(out, dtype=np.uint8)


def render_equalizer_rgba(bands_16: np.ndarray, palette: CoverPalette) -> np.ndarray:
    """Renders the signature glowing symmetric bar/dot waveform inside the cover card."""
    img = Image.new("RGBA", (EQ_W, EQ_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    num_bars = 35
    center = num_bars // 2
    spacing = EQ_W / (num_bars + 1)
    cy = EQ_H // 2

    for i in range(num_bars):
        dist = abs(i - center)
        b_idx = min(15, dist)
        energy = float(bands_16[b_idx]) if b_idx < len(bands_16) else 0.0
        falloff = max(0.08, np.exp(-((dist / 6.8) ** 2)))
        half_h = 2.0 + (EQ_H * 0.44) * energy * falloff
        cx = int((i + 1) * spacing)
        y0 = int(round(cy - half_h))
        y1 = int(round(cy + half_h))

        alpha = int(180 + 75 * min(1.0, energy * falloff * 1.5))
        if half_h <= 3.2:
            draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=(230, 246, 255, alpha))
        else:
            # Slight cyan/white glow for active bars
            draw.rounded_rectangle((cx - 2, y0, cx + 2, y1), radius=2, fill=(244, 252, 255, alpha))

    return np.asarray(img, dtype=np.uint8)


def blend_rgba_roi(dst_rgb: np.ndarray, patch_rgba: np.ndarray, x: int, y: int) -> None:
    ph, pw, _ = patch_rgba.shape
    dh, dw, _ = dst_rgb.shape
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dw, x + pw), min(dh, y + ph)
    if x1 <= x0 or y1 <= y0:
        return
    px0, py0 = x0 - x, y0 - y
    patch = patch_rgba[py0 : py0 + (y1 - y0), px0 : px0 + (x1 - x0)]
    roi = dst_rgb[y0:y1, x0:x1]
    alpha = patch[:, :, 3:4].astype(np.uint16)
    inv = 255 - alpha
    roi[:] = ((patch[:, :, :3].astype(np.uint16) * alpha + roi.astype(np.uint16) * inv + 127) // 255).astype(
        np.uint8
    )
