"""Recherche sémantique (texte, image exemple) et filtrage par mots-clés."""
from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np

from .db import Database
from .embedder import Embedder


@dataclass
class Hit:
    photo_id: int
    score: float


class SearchEngine:
    """Garde la matrice d'embeddings en mémoire ; `invalidate()` après une indexation."""

    def __init__(self, db: Database, embedder: Embedder) -> None:
        self.db = db
        self.embedder = embedder
        self._lock = threading.Lock()
        self._ids: np.ndarray | None = None
        self._mat: np.ndarray | None = None

    def invalidate(self) -> None:
        with self._lock:
            self._ids = self._mat = None

    def _matrix(self) -> tuple[np.ndarray, np.ndarray]:
        with self._lock:
            if self._ids is None:
                self._ids, self._mat = self.db.load_embeddings(self.embedder.model_id)
            return self._ids, self._mat  # type: ignore[return-value]

    def _rank(self, query: np.ndarray, restrict: list[int] | None, limit: int,
              exclude: int | None = None) -> list[Hit]:
        ids, mat = self._matrix()
        if ids.size == 0:
            return []
        scores = mat @ query.astype(np.float32)
        mask = np.ones(ids.size, dtype=bool)
        if restrict is not None:
            mask &= np.isin(ids, np.asarray(restrict, dtype=np.int64))
        if exclude is not None:
            mask &= ids != exclude
        idx = np.flatnonzero(mask)
        if idx.size == 0:
            return []
        k = min(limit, idx.size)
        top = idx[np.argpartition(-scores[idx], k - 1)[:k]]
        top = top[np.argsort(-scores[top])]
        return [Hit(int(ids[i]), float(scores[i])) for i in top]

    def search(self, text: str | None = None, keywords: list[str] | None = None,
               limit: int = 100) -> list[Hit]:
        """Texte libre et/ou mots-clés. Les mots-clés filtrent, le texte trie."""
        restrict = self.db.photos_with_keywords(keywords) if keywords else None
        if restrict is not None and not restrict:
            return []
        text = (text or "").strip()
        if not text:
            ids = restrict if restrict is not None else [r["id"] for r in self.db.list_photos(limit=limit)]
            return [Hit(i, 1.0) for i in ids[:limit]]
        query = self.embedder.encode_texts([text])[0]
        return self._rank(query, restrict, limit)

    def similar(self, photo_id: int, limit: int = 24) -> list[Hit]:
        ids, mat = self._matrix()
        pos = np.flatnonzero(ids == photo_id)
        if pos.size == 0:
            return []
        return self._rank(mat[pos[0]], None, limit, exclude=photo_id)
