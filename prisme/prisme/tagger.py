"""Mots-clés automatiques par classification zéro-shot sur le vocabulaire."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .embedder import Embedder, _normalize
from .vocabulary import CATEGORY_THRESHOLDS, PROMPT_TEMPLATES, flat_vocabulary

# Échelle des logits, comme la « température » apprise de CLIP (~100).
LOGIT_SCALE = 100.0


@dataclass(frozen=True)
class Tag:
    label: str
    category: str
    score: float


class Tagger:
    def __init__(self, embedder: Embedder, max_keywords: int = 8,
                 default_threshold: float = 0.3) -> None:
        self.embedder = embedder
        self.max_keywords = max_keywords
        self.default_threshold = default_threshold
        vocab = flat_vocabulary()
        self.categories = np.array([c for c, _, _ in vocab])
        self.labels = [label for _, label, _ in vocab]
        # Un vecteur texte par entrée : moyenne des gabarits, renormalisée.
        prompts = [t.format(desc) for _, _, desc in vocab for t in PROMPT_TEMPLATES]
        enc = embedder.encode_texts(prompts).reshape(len(vocab), len(PROMPT_TEMPLATES), -1)
        self.text_matrix = _normalize(enc.mean(axis=1))

    def tag(self, image_vectors: np.ndarray) -> list[list[Tag]]:
        """Pour chaque vecteur image, la liste des mots-clés retenus, triés par score."""
        if image_vectors.size == 0:
            return []
        logits = LOGIT_SCALE * (image_vectors @ self.text_matrix.T)
        results: list[list[Tag]] = []
        for row in logits:
            tags: list[Tag] = []
            for cat in np.unique(self.categories):
                mask = self.categories == cat
                probs = _softmax(row[mask])
                idx = np.flatnonzero(mask)
                threshold = CATEGORY_THRESHOLDS.get(str(cat), self.default_threshold)
                for j in np.argsort(-probs)[:2]:  # au plus 2 mots-clés par catégorie
                    if probs[j] >= threshold:
                        tags.append(Tag(self.labels[idx[j]], str(cat), float(probs[j])))
            tags.sort(key=lambda t: -t.score)
            results.append(tags[: self.max_keywords])
        return results


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()
