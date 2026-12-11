"""Encodeurs image/texte vers un espace vectoriel commun.

- `ClipEmbedder` : vrai modèle CLIP (open_clip). Nécessite torch + open_clip.
- `FakeEmbedder` : encodeur déterministe sans dépendance lourde (histogramme couleur
  pour les images, hash pour les textes). Sert aux tests et aux machines sans torch.

Tous les vecteurs renvoyés sont normalisés L2 : cosinus = produit scalaire.
"""
from __future__ import annotations

import hashlib
from typing import Protocol, Sequence

import numpy as np
from PIL import Image


class Embedder(Protocol):
    model_id: str
    dim: int

    def encode_images(self, images: Sequence[Image.Image]) -> np.ndarray: ...
    def encode_texts(self, texts: Sequence[str]) -> np.ndarray: ...


def _normalize(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.maximum(norms, 1e-12)


class FakeEmbedder:
    """Histogramme RGB 4×4×4 pour les images ; vecteur pseudo-aléatoire stable pour les textes."""

    bins = 4

    def __init__(self) -> None:
        self.dim = self.bins ** 3
        self.model_id = f"fake-rgbhist-{self.dim}"

    def encode_images(self, images: Sequence[Image.Image]) -> np.ndarray:
        out = []
        for img in images:
            arr = np.asarray(img.convert("RGB").resize((64, 64)), dtype=np.int32)
            q = arr // (256 // self.bins)
            idx = (q[..., 0] * self.bins + q[..., 1]) * self.bins + q[..., 2]
            hist = np.bincount(idx.ravel(), minlength=self.dim).astype(np.float32)
            out.append(np.sqrt(hist))
        return _normalize(np.vstack(out)) if out else np.empty((0, self.dim), np.float32)

    def encode_texts(self, texts: Sequence[str]) -> np.ndarray:
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha1(t.strip().lower().encode()).digest()[:8], "little")
            out.append(np.random.default_rng(seed).standard_normal(self.dim))
        return _normalize(np.vstack(out)) if out else np.empty((0, self.dim), np.float32)


class ClipEmbedder:
    """CLIP via open_clip. Le modèle est téléchargé au premier lancement puis mis en cache."""

    def __init__(self, model_name: str, pretrained: str, device: str = "auto") -> None:
        try:
            import open_clip
            import torch
        except ImportError as exc:  # pragma: no cover - dépend de l'installation
            raise RuntimeError(
                "open_clip et torch sont requis pour l'embedder CLIP. "
                "Installez-les (pip install -r requirements-ai.txt) "
                "ou lancez avec PRISME_EMBEDDER=fake."
            ) from exc

        self._torch = torch
        if device == "auto":
            if torch.cuda.is_available():
                device = "cuda"
            elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"
        self.device = device
        model, _, preprocess = open_clip.create_model_and_transforms(
            model_name, pretrained=pretrained, device=device
        )
        model.eval()
        self._model = model
        self._preprocess = preprocess
        self._tokenizer = open_clip.get_tokenizer(model_name)
        self.model_id = f"openclip:{model_name}:{pretrained}"
        with torch.no_grad():
            self.dim = int(self._model.encode_text(self._tokenizer(["x"]).to(device)).shape[-1])

    def encode_images(self, images: Sequence[Image.Image]) -> np.ndarray:  # pragma: no cover
        if not images:
            return np.empty((0, self.dim), np.float32)
        torch = self._torch
        batch = torch.stack([self._preprocess(im.convert("RGB")) for im in images]).to(self.device)
        with torch.no_grad():
            feats = self._model.encode_image(batch)
        return _normalize(feats.float().cpu().numpy())

    def encode_texts(self, texts: Sequence[str]) -> np.ndarray:  # pragma: no cover
        if not texts:
            return np.empty((0, self.dim), np.float32)
        torch = self._torch
        tokens = self._tokenizer(list(texts)).to(self.device)
        with torch.no_grad():
            feats = self._model.encode_text(tokens)
        return _normalize(feats.float().cpu().numpy())


def build_embedder(kind: str, model_name: str, pretrained: str, device: str) -> Embedder:
    if kind == "fake":
        return FakeEmbedder()
    if kind == "clip":
        return ClipEmbedder(model_name, pretrained, device)
    raise ValueError(f"Embedder inconnu : {kind!r} (attendu : 'clip' ou 'fake')")
