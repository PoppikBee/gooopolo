"""API REST de Prisme et service de l'interface web."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings
from .db import Database
from .embedder import Embedder, build_embedder
from .indexer import Indexer
from .scanner import thumb_path
from .search import Hit, SearchEngine
from .tagger import Tagger

STATIC_DIR = Path(__file__).parent / "static"


@dataclass
class Services:
    settings: Settings
    db: Database
    embedder: Embedder
    tagger: Tagger
    search: SearchEngine
    indexer: Indexer


def build_services(settings: Settings, embedder: Embedder | None = None) -> Services:
    settings.ensure_dirs()
    db = Database(settings.db_path)
    emb = embedder or build_embedder(
        settings.embedder, settings.clip_model, settings.clip_pretrained, settings.device
    )
    tagger = Tagger(emb, max_keywords=settings.max_keywords)
    search = SearchEngine(db, emb)
    indexer = Indexer(settings, db, emb, tagger, search)
    return Services(settings, db, emb, tagger, search, indexer)


# ---------- schémas ----------
class ScanRequest(BaseModel):
    folder: str = Field(..., description="Dossier local à indexer (récursif)")
    retag: bool = Field(False, description="Recalculer aussi les photos déjà indexées")


class KeywordRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=80)


def _photo_dict(row: sqlite3.Row, score: float | None = None) -> dict:
    d = {
        "id": row["id"],
        "path": row["path"],
        "name": Path(row["path"]).name,
        "width": row["width"],
        "height": row["height"],
        "taken_at": row["taken_at"],
        "camera": row["camera"],
        "thumb_url": f"/api/photos/{row['id']}/thumb",
        "file_url": f"/api/photos/{row['id']}/file",
    }
    if score is not None:
        d["score"] = round(score, 4)
    return d


def create_app(settings: Settings | None = None, embedder: Embedder | None = None) -> FastAPI:
    svc = build_services(settings or Settings(), embedder)
    app = FastAPI(title="Prisme", version=__version__,
                  description="Gestionnaire de photos local : mots-clés IA et recherche sémantique.")
    app.state.services = svc

    def hits_to_photos(hits: list[Hit]) -> list[dict]:
        rows = svc.db.list_photos(ids=[h.photo_id for h in hits])
        scores = {h.photo_id: h.score for h in hits}
        return [_photo_dict(r, scores.get(r["id"])) for r in rows]

    def require_photo(photo_id: int) -> sqlite3.Row:
        row = svc.db.get_photo(photo_id)
        if row is None:
            raise HTTPException(404, "Photo introuvable")
        return row

    # ---------- bibliothèque ----------
    @app.get("/api/status")
    def status() -> dict:
        return {
            "version": __version__,
            "model": svc.embedder.model_id,
            "photos": svc.db.count_photos(),
            "vocabulary_size": len(svc.tagger.labels),
        }

    @app.post("/api/library/scan", status_code=202)
    def scan(req: ScanRequest) -> dict:
        try:
            job = svc.indexer.start(req.folder, retag=req.retag)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return job.to_dict()

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str) -> dict:
        job = svc.indexer.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Tâche introuvable")
        return job.to_dict()

    # ---------- photos ----------
    @app.get("/api/photos")
    def list_photos(limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)) -> dict:
        rows = svc.db.list_photos(limit=limit, offset=offset)
        return {"total": svc.db.count_photos(), "items": [_photo_dict(r) for r in rows]}

    @app.get("/api/photos/{photo_id}")
    def photo_detail(photo_id: int) -> dict:
        row = require_photo(photo_id)
        d = _photo_dict(row)
        d["keywords"] = [dict(k) for k in svc.db.photo_keywords(photo_id)]
        return d

    @app.get("/api/photos/{photo_id}/thumb")
    def photo_thumb(photo_id: int) -> FileResponse:
        row = require_photo(photo_id)
        tp = thumb_path(svc.settings.thumbs_dir, row["sha1"])
        if not tp.exists():
            raise HTTPException(404, "Vignette absente : relancez l'indexation")
        return FileResponse(tp, media_type="image/jpeg",
                            headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/photos/{photo_id}/file")
    def photo_file(photo_id: int) -> FileResponse:
        # Seuls les chemins présents dans l'index sont servis.
        row = require_photo(photo_id)
        p = Path(row["path"])
        if not p.is_file():
            raise HTTPException(404, "Fichier original introuvable")
        return FileResponse(p)

    @app.get("/api/photos/{photo_id}/similar")
    def photo_similar(photo_id: int, limit: int = Query(24, ge=1, le=200)) -> dict:
        require_photo(photo_id)
        return {"items": hits_to_photos(svc.search.similar(photo_id, limit))}

    @app.post("/api/photos/{photo_id}/keywords", status_code=201)
    def add_keyword(photo_id: int, req: KeywordRequest) -> dict:
        require_photo(photo_id)
        svc.db.add_manual_keyword(photo_id, req.label.strip())
        return {"keywords": [dict(k) for k in svc.db.photo_keywords(photo_id)]}

    @app.delete("/api/photos/{photo_id}/keywords/{label}")
    def remove_keyword(photo_id: int, label: str) -> dict:
        require_photo(photo_id)
        if not svc.db.reject_keyword(photo_id, label):
            raise HTTPException(404, "Mot-clé absent de cette photo")
        return {"keywords": [dict(k) for k in svc.db.photo_keywords(photo_id)]}

    # ---------- mots-clés & recherche ----------
    @app.get("/api/keywords")
    def keywords() -> dict:
        return {"items": [dict(r) for r in svc.db.keyword_counts()]}

    @app.get("/api/search")
    def search(
        q: str = Query("", description="Texte libre, ex. « coucher de soleil sur la mer »"),
        kw: list[str] = Query([], description="Mots-clés obligatoires (répétable)"),
        limit: int = Query(100, ge=1, le=1000),
    ) -> dict:
        hits = svc.search.search(text=q, keywords=kw or None, limit=limit)
        return {"query": q, "keywords": kw, "items": hits_to_photos(hits)}

    # ---------- interface ----------
    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
