from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class MixInfo:
    folder: Path | None
    title: str
    section_name: str
    bpm_label: str
    audio_path: Path
    cover_path: Path
    cover_en_path: Path | None = None
    tracks: list[str] = field(default_factory=list)

    @property
    def slug(self) -> str:
        safe = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁ_-]+", "_", self.title).strip("_")
        return safe[:60] or "yesbeat_mix"


def _extract_bpm(text: str) -> str:
    m = re.search(r"(\d{2,3}(?:-\d{2,3})?\s*BPM)", text, flags=re.IGNORECASE)
    return m.group(1).upper() if m else ""


def load_mix_from_folder(folder: Path) -> MixInfo | None:
    folder = Path(folder)
    if not folder.is_dir():
        return None

    # Find covers in post/ or root
    covers: list[Path] = []
    post_dir = folder / "post"
    if post_dir.is_dir():
        covers.extend(sorted(post_dir.glob("*.jpg")) + sorted(post_dir.glob("*.png")))
    if not covers:
        covers.extend(sorted(folder.glob("*.jpg")) + sorted(folder.glob("*.png")))
    if not covers:
        return None

    ru_covers = [c for c in covers if c.stem.upper().endswith("RU")]
    en_covers = [c for c in covers if not c.stem.upper().endswith("RU")]
    cover_ru = ru_covers[0] if ru_covers else covers[0]
    cover_en = en_covers[0] if en_covers else None

    # Find promo audio: s/*-social.mp3 -> *-demo.mp3 -> *-mix.mp3 -> any mp3
    audio_candidates: list[Path] = []
    s_dir = folder / "s"
    if s_dir.is_dir():
        audio_candidates.extend(sorted(s_dir.glob("*.mp3")))
    audio_candidates.extend(sorted(folder.glob("*-demo.mp3")))
    audio_candidates.extend(sorted(folder.glob("*-mix.mp3")))
    audio_candidates.extend(sorted(folder.glob("*.mp3")))
    mp3_dir = folder / "mp3"
    if not audio_candidates and mp3_dir.is_dir():
        audio_candidates.extend(sorted(mp3_dir.glob("*.mp3")))
    if not audio_candidates:
        return None

    title = folder.name
    section_name = re.split(r"\s+\d{2}\.\d{4}\b|\s*\(", folder.name)[0].strip()
    bpm_label = _extract_bpm(folder.name)
    tracks: list[str] = []

    json_path = folder / "mix.json"
    if json_path.is_file():
        try:
            import json

            meta = json.loads(json_path.read_text(encoding="utf-8"))
            title = str(meta.get("title") or title)
            section_name = str(meta.get("section_name") or section_name)
            bpm_label = str(meta.get("bpm_label") or bpm_label)
        except Exception:
            pass

    cfg_path = folder / "config.txt"
    if cfg_path.is_file():
        try:
            root = ET.fromstring(cfg_path.read_text(encoding="utf-8", errors="replace"))
            name_ru = (root.findtext("NameRU") or "").strip()
            sec = (root.findtext("SectionName") or "").strip()
            timing = (root.findtext("Timing") or "").strip()
            if sec:
                section_name = sec
            if name_ru:
                short_ru = name_ru.split("(")[0].strip()
                title = f"{short_ru} ({bpm_label})" if bpm_label else short_ru
            if timing:
                for item in timing.split("|||"):
                    part = item.split("||")[0].strip()
                    part = re.sub(r"^\d+\s+\d{2,3}\s+", "", part)
                    part = re.sub(r"\s*\[\d{2}-\d{2}\]\s*$", "", part)
                    if part:
                        tracks.append(part)
        except Exception:
            pass

    return MixInfo(
        folder=folder,
        title=title,
        section_name=section_name,
        bpm_label=bpm_label,
        audio_path=audio_candidates[0],
        cover_path=cover_ru,
        cover_en_path=cover_en,
        tracks=tracks,
    )


def discover_Preset_mixes(project_root: Path) -> list[MixInfo]:
    mixes: list[MixInfo] = []
    samples_dir = project_root / "samples"
    if samples_dir.is_dir():
        for sub in sorted(samples_dir.iterdir()):
            info = load_mix_from_folder(sub)
            if info:
                mixes.append(info)
    return mixes
