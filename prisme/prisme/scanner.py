"""Découverte des fichiers, lecture EXIF et génération des vignettes."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

from PIL import Image, ImageOps

from .config import IMAGE_EXTENSIONS

try:  # HEIC (iPhone) si pillow-heif est installé
    from pillow_heif import register_heif_opener  # type: ignore

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

# Tags EXIF utilisés
_EXIF_IFD = 0x8769
_TAG_MAKE = 0x010F
_TAG_MODEL = 0x0110
_TAG_DATETIME = 0x0132
_TAG_DATETIME_ORIGINAL = 0x9003


@dataclass
class ScannedImage:
    path: str
    sha1: str
    mtime: float
    width: int
    height: int
    taken_at: str | None
    camera: str | None
    image: Image.Image  # orientée, réduite pour l'IA


def iter_image_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            p = Path(dirpath) / name
            if p.suffix.lower() in IMAGE_EXTENSIONS:
                yield p


def file_sha1(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def _parse_exif_date(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip()[:19], "%Y:%m:%d %H:%M:%S").isoformat()
    except ValueError:
        return None


def read_exif(img: Image.Image) -> tuple[str | None, str | None]:
    """Renvoie (date de prise de vue ISO, appareil)."""
    try:
        exif = img.getexif()
    except Exception:
        return None, None
    sub = exif.get_ifd(_EXIF_IFD) if exif else {}
    taken = _parse_exif_date(sub.get(_TAG_DATETIME_ORIGINAL)) or _parse_exif_date(
        exif.get(_TAG_DATETIME)
    )
    make = str(exif.get(_TAG_MAKE, "") or "").strip("\x00 ").strip()
    model = str(exif.get(_TAG_MODEL, "") or "").strip("\x00 ").strip()
    if make and model.lower().startswith(make.lower()):
        camera = model
    else:
        camera = " ".join(x for x in (make, model) if x) or None
    return taken, camera


def thumb_path(thumbs_dir: Path, sha1: str) -> Path:
    return thumbs_dir / sha1[:2] / f"{sha1}.jpg"


def load_image(path: Path, thumbs_dir: Path, thumb_size: int, sha1: str | None = None) -> ScannedImage:
    """Ouvre une image, lit ses métadonnées, écrit la vignette et renvoie une copie réduite."""
    sha1 = sha1 or file_sha1(path)
    with Image.open(path) as raw:
        taken_at, camera = read_exif(raw)
        img = ImageOps.exif_transpose(raw)
        img.load()
    width, height = img.size
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    small = img.copy()
    small.thumbnail((thumb_size, thumb_size), Image.Resampling.LANCZOS)
    tp = thumb_path(thumbs_dir, sha1)
    if not tp.exists():
        tp.parent.mkdir(parents=True, exist_ok=True)
        small.convert("RGB").save(tp, "JPEG", quality=85, optimize=True)
    if taken_at is None:
        taken_at = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    return ScannedImage(
        path=str(path), sha1=sha1, mtime=path.stat().st_mtime, width=width, height=height,
        taken_at=taken_at, camera=camera, image=small,
    )
