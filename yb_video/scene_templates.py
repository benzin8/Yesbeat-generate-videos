"""Local prompt generator: no API calls or credentials needed."""
from __future__ import annotations

import random
from dataclasses import dataclass

from yb_video.scene_composer import CoverPalette


@dataclass(frozen=True)
class SceneTemplate:
    name: str
    prompt: str


SCENES = (
    ("Неоновый зал", "a spacious futuristic fitness gym at night", "a compact kettlebell with a speaker cone, a sports bottle and sneakers"),
    ("Виниловая студия", "a luxurious minimalist music listening studio", "a small turntable with a blank vinyl record and two compact speakers"),
    ("Крыша мегаполиса", "a cinematic rooftop lounge above a distant night city", "a compact portable speaker and abstract sculptural rings"),
    ("Тропический клуб", "an elegant tropical open-air music lounge after sunset", "a compact DJ controller with unmarked controls framed by palm leaves"),
    ("Хром и свет", "a dark architectural gallery with curved chrome walls", "three small polished chrome spheres and a sculptural speaker"),
    ("Пустынный закат", "a surreal desert music pavilion at blue hour", "a compact speaker on a low stone plinth beside a glowing glass orb"),
    ("Ретро-диско", "a sophisticated retro disco studio", "a small mirror ball above a compact vintage speaker and a blank vinyl record"),
    ("Световой тоннель", "a spacious futuristic tunnel with repeating distant light arches", "a compact sculptural subwoofer and two frosted glass cylinders"),
    ("Лунная сцена", "a minimalist lunar-inspired concert pavilion with dark distant mountains", "a small levitating metallic ring above a low speaker plinth"),
    ("Вода и стекло", "a serene dark glass music pavilion overlooking still water", "a compact translucent speaker and a small glass prism"),
    ("Бетонный лофт", "a spacious brutalist music loft with tall shadowed columns", "a compact pair of studio monitors and an unmarked headphone stand"),
    ("Лазерная сцена", "an empty premium electronic music stage with deep atmospheric space", "a small sculptural synthesizer with blank keys and a circular speaker"),
)
MATERIALS = ("dark satin concrete", "polished black stone", "brushed graphite metal", "smoked glass", "dark terrazzo", "matte obsidian")
LIGHTS = ("soft volumetric light shafts", "thin luminous architectural strips", "gentle reflected caustics", "diffused cinematic rim light", "distant geometric light panels", "subtle atmospheric spotlights")
DETAILS = ("sparse floating dust in the distant light", "soft bokeh in the distance", "a faint low mist behind the props", "delicate reflections beneath the props", "layered shadows with generous negative space")
CAMERAS = ("24mm lens, level camera", "28mm lens, slightly elevated camera", "24mm lens, subtle low viewpoint")


def generate_scene_template(
    section_name: str, bpm_label: str, palette: CoverPalette,
    previous_name: str | None = None,
) -> SceneTemplate:
    rng = random.SystemRandom()
    name, setting, props = rng.choice([scene for scene in SCENES if scene[0] != previous_name])
    prompt = (
        f"Premium photorealistic music promo background inside {setting}. "
        f"Mood inspired by {section_name.strip() or 'dance music'}, {bpm_label or 'energetic rhythm'}. "
        f"Wide establishing photograph from at least 4 meters away, {rng.choice(CAMERAS)}. "
        f"Materials: {rng.choice(MATERIALS)}. Lighting: {rng.choice(LIGHTS)}, "
        f"{palette.primary_name} key light and {palette.secondary_name} accents. "
        f"Atmosphere: {rng.choice(DETAILS)}. "
        f"COMPOSITION FOR A 16:9 VIDEO CROP: keep all important details inside the central horizontal "
        f"band y=28%..72% of the image. At x=18%..55%, y=43%..64% place {props}. "
        f"Props must look small, each no taller than 18% of the full image height. "
        f"Keep the right side x=60%..100% empty and dark for an album cover overlay. "
        f"Keep the lower-left foreground quiet and dark for a timer overlay. "
        f"Elegant restrained composition, realistic materials, cinematic depth, subtle reflections. "
        f"NO people, NO text, NO letters, NO numbers, NO logos, NO posters, NO watermarks. "
        f"NO close-up or macro framing, no album cover or overlay card rendered in the image."
    )
    return SceneTemplate(name, prompt)
