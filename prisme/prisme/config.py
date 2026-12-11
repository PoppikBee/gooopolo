"""Configuration de Prisme, lue depuis les variables d'environnement."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _default_home() -> Path:
    return Path(os.environ.get("PRISME_HOME", Path.home() / ".prisme"))


@dataclass
class Settings:
    home: Path = field(default_factory=_default_home)
    # "clip" pour le vrai modèle, "fake" pour les tests ou une machine sans torch.
    embedder: str = field(default_factory=lambda: os.environ.get("PRISME_EMBEDDER", "clip"))
    clip_model: str = field(
        default_factory=lambda: os.environ.get("PRISME_CLIP_MODEL", "xlm-roberta-base-ViT-B-32")
    )
    clip_pretrained: str = field(
        default_factory=lambda: os.environ.get("PRISME_CLIP_PRETRAINED", "laion5b_s13b_b90k")
    )
    device: str = field(default_factory=lambda: os.environ.get("PRISME_DEVICE", "auto"))
    thumb_size: int = 512
    batch_size: int = 16
    # Nombre max de mots-clés IA par photo et score minimal (après softmax sur le vocabulaire).
    max_keywords: int = 8
    min_keyword_score: float = 0.02

    @property
    def db_path(self) -> Path:
        return self.home / "prisme.sqlite3"

    @property
    def thumbs_dir(self) -> Path:
        return self.home / "thumbs"

    def ensure_dirs(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic"}
