"""Couche SQLite : photos, mots-clés, embeddings."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator

import numpy as np

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS photo (
    id        INTEGER PRIMARY KEY,
    path      TEXT NOT NULL UNIQUE,
    sha1      TEXT NOT NULL,
    width     INTEGER,
    height    INTEGER,
    taken_at  TEXT,
    camera    TEXT,
    mtime     REAL NOT NULL,
    added_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_photo_taken ON photo(taken_at);

CREATE TABLE IF NOT EXISTS keyword (
    id        INTEGER PRIMARY KEY,
    label     TEXT NOT NULL UNIQUE,
    category  TEXT NOT NULL DEFAULT 'divers'
);

CREATE TABLE IF NOT EXISTS photo_keyword (
    photo_id   INTEGER NOT NULL REFERENCES photo(id) ON DELETE CASCADE,
    keyword_id INTEGER NOT NULL REFERENCES keyword(id) ON DELETE CASCADE,
    score      REAL NOT NULL DEFAULT 1.0,
    source     TEXT NOT NULL CHECK (source IN ('ai', 'manual')),
    rejected   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (photo_id, keyword_id)
);
CREATE INDEX IF NOT EXISTS idx_pk_keyword ON photo_keyword(keyword_id);

CREATE TABLE IF NOT EXISTS embedding (
    photo_id INTEGER PRIMARY KEY REFERENCES photo(id) ON DELETE CASCADE,
    model    TEXT NOT NULL,
    vector   BLOB NOT NULL
);
"""


class Database:
    """Accès SQLite thread-safe (une connexion, protégée par un verrou)."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._conn.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        self._conn.close()

    # ---------- photos ----------
    def get_photo_by_path(self, path: str) -> sqlite3.Row | None:
        with self.tx() as c:
            return c.execute("SELECT * FROM photo WHERE path = ?", (path,)).fetchone()

    def get_photo(self, photo_id: int) -> sqlite3.Row | None:
        with self.tx() as c:
            return c.execute("SELECT * FROM photo WHERE id = ?", (photo_id,)).fetchone()

    def upsert_photo(self, *, path: str, sha1: str, width: int, height: int,
                     taken_at: str | None, camera: str | None, mtime: float) -> int:
        with self.tx() as c:
            c.execute(
                """
                INSERT INTO photo (path, sha1, width, height, taken_at, camera, mtime)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    sha1 = excluded.sha1, width = excluded.width, height = excluded.height,
                    taken_at = excluded.taken_at, camera = excluded.camera, mtime = excluded.mtime
                """,
                (path, sha1, width, height, taken_at, camera, mtime),
            )
            return c.execute("SELECT id FROM photo WHERE path = ?", (path,)).fetchone()["id"]

    def list_photos(self, ids: Iterable[int] | None = None, limit: int = 200,
                    offset: int = 0) -> list[sqlite3.Row]:
        with self.tx() as c:
            if ids is None:
                return c.execute(
                    "SELECT * FROM photo ORDER BY COALESCE(taken_at, added_at) DESC, id DESC "
                    "LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            ids = list(ids)
            if not ids:
                return []
            marks = ",".join("?" * len(ids))
            rows = c.execute(f"SELECT * FROM photo WHERE id IN ({marks})", ids).fetchall()
            by_id = {r["id"]: r for r in rows}
            return [by_id[i] for i in ids if i in by_id]

    def count_photos(self) -> int:
        with self.tx() as c:
            return c.execute("SELECT COUNT(*) FROM photo").fetchone()[0]

    def delete_missing(self, root: str, present: set[str]) -> int:
        """Supprime les photos sous `root` qui n'existent plus sur le disque."""
        with self.tx() as c:
            rows = c.execute(
                "SELECT id, path FROM photo WHERE path LIKE ? ESCAPE '\\'",
                (_like_prefix(root),),
            ).fetchall()
            gone = [r["id"] for r in rows if r["path"] not in present]
            c.executemany("DELETE FROM photo WHERE id = ?", [(i,) for i in gone])
            return len(gone)

    # ---------- mots-clés ----------
    def ensure_keyword(self, label: str, category: str = "divers") -> int:
        with self.tx() as c:
            c.execute(
                "INSERT INTO keyword (label, category) VALUES (?, ?) ON CONFLICT(label) DO NOTHING",
                (label, category),
            )
            return c.execute("SELECT id FROM keyword WHERE label = ?", (label,)).fetchone()["id"]

    def set_ai_keywords(self, photo_id: int, scored: list[tuple[str, str, float]]) -> None:
        """Remplace les mots-clés IA d'une photo. Les mots-clés manuels et les rejets sont conservés."""
        kw_ids = [(self.ensure_keyword(label, cat), score) for label, cat, score in scored]
        with self.tx() as c:
            c.execute(
                "DELETE FROM photo_keyword WHERE photo_id = ? AND source = 'ai' AND rejected = 0",
                (photo_id,),
            )
            c.executemany(
                """
                INSERT INTO photo_keyword (photo_id, keyword_id, score, source)
                VALUES (?, ?, ?, 'ai')
                ON CONFLICT(photo_id, keyword_id) DO NOTHING
                """,
                [(photo_id, kid, float(s)) for kid, s in kw_ids],
            )

    def add_manual_keyword(self, photo_id: int, label: str, category: str = "manuel") -> None:
        kid = self.ensure_keyword(label, category)
        with self.tx() as c:
            c.execute(
                """
                INSERT INTO photo_keyword (photo_id, keyword_id, score, source, rejected)
                VALUES (?, ?, 1.0, 'manual', 0)
                ON CONFLICT(photo_id, keyword_id) DO UPDATE SET
                    source = 'manual', rejected = 0, score = 1.0
                """,
                (photo_id, kid),
            )

    def reject_keyword(self, photo_id: int, label: str) -> bool:
        """Marque un mot-clé comme rejeté : il ne sera plus proposé par l'IA pour cette photo."""
        with self.tx() as c:
            cur = c.execute(
                """
                UPDATE photo_keyword SET rejected = 1
                WHERE photo_id = ? AND keyword_id = (SELECT id FROM keyword WHERE label = ?)
                """,
                (photo_id, label),
            )
            return cur.rowcount > 0

    def photo_keywords(self, photo_id: int) -> list[sqlite3.Row]:
        with self.tx() as c:
            return c.execute(
                """
                SELECT k.label, k.category, pk.score, pk.source
                FROM photo_keyword pk JOIN keyword k ON k.id = pk.keyword_id
                WHERE pk.photo_id = ? AND pk.rejected = 0
                ORDER BY pk.source = 'manual' DESC, pk.score DESC
                """,
                (photo_id,),
            ).fetchall()

    def keyword_counts(self) -> list[sqlite3.Row]:
        with self.tx() as c:
            return c.execute(
                """
                SELECT k.label, k.category, COUNT(*) AS n
                FROM photo_keyword pk JOIN keyword k ON k.id = pk.keyword_id
                WHERE pk.rejected = 0
                GROUP BY k.id ORDER BY n DESC, k.label
                """
            ).fetchall()

    def photos_with_keywords(self, labels: list[str]) -> list[int]:
        """IDs des photos qui portent *tous* les mots-clés donnés."""
        if not labels:
            return []
        marks = ",".join("?" * len(labels))
        with self.tx() as c:
            rows = c.execute(
                f"""
                SELECT pk.photo_id
                FROM photo_keyword pk JOIN keyword k ON k.id = pk.keyword_id
                WHERE pk.rejected = 0 AND k.label IN ({marks})
                GROUP BY pk.photo_id HAVING COUNT(DISTINCT k.id) = ?
                """,
                (*labels, len(set(labels))),
            ).fetchall()
            return [r["photo_id"] for r in rows]

    # ---------- embeddings ----------
    def set_embedding(self, photo_id: int, model: str, vector: np.ndarray) -> None:
        blob = np.asarray(vector, dtype=np.float32).tobytes()
        with self.tx() as c:
            c.execute(
                """
                INSERT INTO embedding (photo_id, model, vector) VALUES (?, ?, ?)
                ON CONFLICT(photo_id) DO UPDATE SET model = excluded.model, vector = excluded.vector
                """,
                (photo_id, model, blob),
            )

    def has_embedding(self, photo_id: int, model: str) -> bool:
        with self.tx() as c:
            return c.execute(
                "SELECT 1 FROM embedding WHERE photo_id = ? AND model = ?", (photo_id, model)
            ).fetchone() is not None

    def load_embeddings(self, model: str) -> tuple[np.ndarray, np.ndarray]:
        """Renvoie (ids, matrice N×D) pour le modèle donné."""
        with self.tx() as c:
            rows = c.execute(
                "SELECT photo_id, vector FROM embedding WHERE model = ? ORDER BY photo_id", (model,)
            ).fetchall()
        if not rows:
            return np.empty(0, dtype=np.int64), np.empty((0, 0), dtype=np.float32)
        ids = np.array([r["photo_id"] for r in rows], dtype=np.int64)
        mat = np.vstack([np.frombuffer(r["vector"], dtype=np.float32) for r in rows])
        return ids, mat


def _like_prefix(root: str) -> str:
    esc = root.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return esc.rstrip("/") + "/%"
