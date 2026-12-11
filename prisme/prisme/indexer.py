"""Indexation d'un dossier : scan → embeddings → mots-clés IA, en tâche de fond."""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import Settings
from .db import Database
from .embedder import Embedder
from .scanner import ScannedImage, file_sha1, iter_image_files, load_image
from .search import SearchEngine
from .tagger import Tagger

log = logging.getLogger("prisme.indexer")


@dataclass
class Job:
    id: str
    folder: str
    status: str = "pending"  # pending | running | done | error
    total: int = 0
    processed: int = 0
    indexed: int = 0
    skipped: int = 0
    removed: int = 0
    errors: list[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["errors"] = self.errors[-20:]
        return d


class Indexer:
    def __init__(self, settings: Settings, db: Database, embedder: Embedder,
                 tagger: Tagger, search: SearchEngine) -> None:
        self.settings = settings
        self.db = db
        self.embedder = embedder
        self.tagger = tagger
        self.search = search
        self.jobs: dict[str, Job] = {}
        self._run_lock = threading.Lock()  # une indexation à la fois

    # ---------- API publique ----------
    def start(self, folder: str, retag: bool = False) -> Job:
        root = Path(folder).expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"Dossier introuvable : {root}")
        job = Job(id=uuid.uuid4().hex[:12], folder=str(root))
        self.jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, root, retag), daemon=True).start()
        return job

    def run_sync(self, folder: str, retag: bool = False) -> Job:
        root = Path(folder).expanduser().resolve()
        job = Job(id=uuid.uuid4().hex[:12], folder=str(root))
        self.jobs[job.id] = job
        self._run(job, root, retag)
        return job

    # ---------- implémentation ----------
    def _run(self, job: Job, root: Path, retag: bool) -> None:
        with self._run_lock:
            job.status = "running"
            try:
                files = list(iter_image_files(root))
                job.total = len(files)
                batch: list[ScannedImage] = []
                for path in files:
                    try:
                        item = self._prepare(path, retag)
                    except Exception as exc:  # fichier corrompu, format non lu…
                        job.errors.append(f"{path.name}: {exc}")
                        log.warning("échec sur %s : %s", path, exc)
                        item = None
                    job.processed += 1
                    if item is None:
                        job.skipped += 1
                        continue
                    batch.append(item)
                    if len(batch) >= self.settings.batch_size:
                        self._flush(batch, job)
                        batch = []
                if batch:
                    self._flush(batch, job)
                job.removed = self.db.delete_missing(str(root), {str(p) for p in files})
                job.status = "done"
            except Exception as exc:
                job.status = "error"
                job.errors.append(str(exc))
                log.exception("indexation interrompue")
            finally:
                job.finished_at = time.time()
                self.search.invalidate()

    def _prepare(self, path: Path, retag: bool) -> ScannedImage | None:
        """Renvoie None si la photo est déjà à jour dans l'index."""
        existing = self.db.get_photo_by_path(str(path))
        mtime = path.stat().st_mtime
        if (
            not retag
            and existing is not None
            and abs(existing["mtime"] - mtime) < 1e-6
            and self.db.has_embedding(existing["id"], self.embedder.model_id)
        ):
            return None
        sha1 = file_sha1(path)
        return load_image(path, self.settings.thumbs_dir, self.settings.thumb_size, sha1)

    def _flush(self, batch: list[ScannedImage], job: Job) -> None:
        vectors = self.embedder.encode_images([b.image for b in batch])
        tags = self.tagger.tag(vectors)
        for item, vec, item_tags in zip(batch, vectors, tags):
            pid = self.db.upsert_photo(
                path=item.path, sha1=item.sha1, width=item.width, height=item.height,
                taken_at=item.taken_at, camera=item.camera, mtime=item.mtime,
            )
            self.db.set_embedding(pid, self.embedder.model_id, vec)
            self.db.set_ai_keywords(pid, [(t.label, t.category, t.score) for t in item_tags])
            job.indexed += 1
