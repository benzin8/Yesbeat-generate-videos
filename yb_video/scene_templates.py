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

# These directions change the medium, lighting and dominant palette together.
# Cover colors are accents, so every scene does not become cyan/magenta neon.
ART_DIRECTIONS = {
    "tropical": ("Солнечные тропики", "Luxury travel photography, bright natural golden afternoon sunlight, turquoise ocean, lush green tropical leaves, ivory sand, warm terracotta architecture. Open tropical landscape, not a room or club.", "A sculptural sandstone music pavilion beside a calm lagoon, with oversized palm silhouettes framing the left side"),
    "clay": ("Пластилиновый 3D", "Handcrafted claymation diorama, tactile rounded clay surfaces with tiny handmade imperfections, pastel peach, sage green and buttery yellow, soft daylight shadows, playful editorial 3D illustration. Not photorealistic.", "Oversized soft clay ribbons and rounded sculptural sound waves around a small clay speaker on the left"),
    "paper": ("Бумажная иллюстрация", "Layered cut-paper illustration, visible fibrous paper texture and delicate real paper shadows, terracotta, mustard, deep petrol teal and cream, flat graphic shapes with physical layered depth. No glossy surfaces, not photorealistic.", "Large overlapping cut-paper sun, rolling mountains, tropical foliage and curved rhythmic paper strips on the left"),
    "anime": ("Аниме-город", "Hand-painted Japanese animation background, expressive clean ink outlines, painterly shading, rainy blue-hour city with amber windows and teal reflections. Clearly 2D animation art, not a photograph or 3D render.", "A sweeping elevated railway and layered skyline on the left with rain puddles and small luminous abstract sound rings"),
    "space": ("Космическая сюрреальность", "Surreal cinematic space art, vast deep navy universe, crimson and violet nebula clouds, pearlescent giant planet, extraordinary sense of scale, fine stardust. No indoor studio, no gym.", "An enormous partly eclipsed planet on the left above floating rock islands and flowing nebula clouds"),
    "editorial": ("Светлый минимализм", "High-key contemporary editorial product art, warm off-white seamless background, coral red and cobalt accents, matte ceramic surfaces, strong clean daylight shadows, minimal sculptural composition. Mostly bright cream, no dark room, no neon.", "One large abstract ceramic ribbon and a small brushed-metal sphere arranged asymmetrically on the left"),
}


def generate_scene_template(
    section_name: str, bpm_label: str, palette: CoverPalette,
    previous_name: str | None = None,
    style_key: str | None = None,
) -> SceneTemplate:
    rng = random.SystemRandom()
    if style_key != "studio":
        if style_key is None:
            style_key = rng.choice([key for key, value in ART_DIRECTIONS.items() if value[0] != previous_name])
        if style_key not in ART_DIRECTIONS:
            raise ValueError(f"Unknown visual style: {style_key}")
        name, direction, subject = ART_DIRECTIONS[style_key]
        prompt = (
            f"Create an original music promo background. ART DIRECTION: {direction} "
            f"SCENE: {subject}. Music mood: {section_name.strip() or 'dance music'}, {bpm_label or 'energetic rhythm'}. "
            f"Use {palette.primary_name} and {palette.secondary_name} only as small accents; "
            f"the art direction's own palette must dominate. "
            f"Viewpoint: {rng.choice(CAMERAS)}. Composition variation: {rng.choice(DETAILS)}. "
            f"COMPOSITION FOR A 16:9 VIDEO CROP: keep the key motif inside y=28%..72% of the image, "
            f"main visual interest at x=8%..58%. Keep x=60%..100% visually quiet with a smooth "
            f"background matching the art direction, reserved for an album cover overlay. "
            f"Keep the lower-left foreground uncluttered with contrast suitable for a white timer. "
            f"The landscape or abstract environment must fill the image edge to edge, no borders. "
            f"NO text, NO letters, NO numbers, NO logos, NO watermarks, NO people, NO album cover. "
            f"Do not draw overlay cards, typography, UI, gym equipment or a fitness room."
        )
        return SceneTemplate(name, prompt)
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
