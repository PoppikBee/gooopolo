"""Tests de bout en bout avec l'embedder factice (pas besoin de torch ni de GPU)."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from prisme.api import create_app
from prisme.config import Settings
from prisme.embedder import FakeEmbedder
from prisme.scanner import read_exif
from prisme.tagger import Tagger


def _make_image(path: Path, color: tuple[int, int, int], size=(320, 240), exif_date: str | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    # un peu de bruit pour que l'histogramme ne soit pas un seul pic
    arr = np.asarray(img).astype(np.int16)
    arr = np.clip(arr + np.random.default_rng(0).integers(-20, 20, arr.shape), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    kwargs = {}
    if exif_date:
        exif = Image.Exif()
        exif[0x010F] = "Fujifilm"
        exif[0x0110] = "X-T5"
        exif.get_ifd(0x8769)[0x9003] = exif_date
        kwargs["exif"] = exif
    img.save(path, "JPEG", **kwargs)


@pytest.fixture()
def library(tmp_path: Path) -> Path:
    root = tmp_path / "photos"
    _make_image(root / "rouge1.jpg", (220, 30, 30), exif_date="2025:07:14 21:03:00")
    _make_image(root / "rouge2.jpg", (200, 40, 35))
    _make_image(root / "sous-dossier" / "bleu.jpg", (30, 40, 210))
    _make_image(root / "vert.png", (30, 200, 60))
    (root / "notes.txt").write_text("pas une image")
    (root / "casse.jpg").write_bytes(b"pas un jpeg")
    return root


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    settings = Settings(home=tmp_path / "home", embedder="fake")
    return TestClient(create_app(settings, FakeEmbedder()))


def _scan(client: TestClient, folder: Path, **extra) -> dict:
    r = client.post("/api/library/scan", json={"folder": str(folder), **extra})
    assert r.status_code == 202, r.text
    job_id = r.json()["id"]
    for _ in range(200):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.05)
    raise AssertionError("indexation trop longue")


def test_scan_indexes_images_and_reports_errors(client, library):
    job = _scan(client, library)
    assert job["status"] == "done"
    assert job["total"] == 5  # 4 images valides + 1 corrompue ; le .txt est ignoré
    assert job["indexed"] == 4
    assert len(job["errors"]) == 1 and "casse.jpg" in job["errors"][0]
    assert client.get("/api/status").json()["photos"] == 4


def test_rescan_skips_unchanged_and_removes_deleted(client, library):
    _scan(client, library)
    (library / "vert.png").unlink()
    job = _scan(client, library)
    assert job["indexed"] == 0
    assert job["removed"] == 1
    assert client.get("/api/status").json()["photos"] == 3


def test_exif_is_read(client, library):
    _scan(client, library)
    items = client.get("/api/photos").json()["items"]
    rouge1 = next(p for p in items if p["name"] == "rouge1.jpg")
    assert rouge1["taken_at"] == "2025-07-14T21:03:00"
    assert rouge1["camera"] == "Fujifilm X-T5"


def test_thumbnail_and_original_are_served(client, library):
    _scan(client, library)
    pid = client.get("/api/photos").json()["items"][0]["id"]
    thumb = client.get(f"/api/photos/{pid}/thumb")
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/photos/{pid}/file").status_code == 200
    assert client.get("/api/photos/99999/file").status_code == 404


def test_similar_ranks_same_colour_first(client, library):
    _scan(client, library)
    items = client.get("/api/photos").json()["items"]
    by_name = {p["name"]: p["id"] for p in items}
    sim = client.get(f"/api/photos/{by_name['rouge1.jpg']}/similar").json()["items"]
    assert sim[0]["name"] == "rouge2.jpg"
    assert by_name["rouge1.jpg"] not in [p["id"] for p in sim]


def test_text_search_returns_ranked_results(client, library):
    _scan(client, library)
    items = client.get("/api/search", params={"q": "coucher de soleil"}).json()["items"]
    assert len(items) == 4
    scores = [p["score"] for p in items]
    assert scores == sorted(scores, reverse=True)


def test_manual_keywords_filter_and_reject(client, library):
    _scan(client, library)
    items = client.get("/api/photos").json()["items"]
    pid = items[0]["id"]

    r = client.post(f"/api/photos/{pid}/keywords", json={"label": "Bretagne"})
    assert r.status_code == 201
    assert any(k["label"] == "Bretagne" and k["source"] == "manual" for k in r.json()["keywords"])

    found = client.get("/api/search", params={"kw": "Bretagne"}).json()["items"]
    assert [p["id"] for p in found] == [pid]

    # mot-clé + texte : le filtre s'applique avant le tri sémantique
    found = client.get("/api/search", params={"kw": "Bretagne", "q": "mer"}).json()["items"]
    assert [p["id"] for p in found] == [pid]

    assert client.delete(f"/api/photos/{pid}/keywords/Bretagne").status_code == 200
    assert client.get("/api/search", params={"kw": "Bretagne"}).json()["items"] == []
    assert client.delete(f"/api/photos/{pid}/keywords/inexistant").status_code == 404


def test_rejected_ai_keyword_survives_retag(client, library):
    _scan(client, library)
    pid = client.get("/api/photos").json()["items"][0]["id"]
    kws = client.get(f"/api/photos/{pid}").json()["keywords"]
    ai = [k["label"] for k in kws if k["source"] == "ai"]
    if not ai:
        pytest.skip("l'embedder factice n'a proposé aucun mot-clé pour cette image")
    client.delete(f"/api/photos/{pid}/keywords/{ai[0]}")
    _scan(client, library, retag=True)
    labels = [k["label"] for k in client.get(f"/api/photos/{pid}").json()["keywords"]]
    assert ai[0] not in labels


def test_scan_rejects_missing_folder(client, tmp_path):
    r = client.post("/api/library/scan", json={"folder": str(tmp_path / "nope")})
    assert r.status_code == 400


def test_tagger_respects_limits():
    emb = FakeEmbedder()
    tagger = Tagger(emb, max_keywords=3)
    vecs = emb.encode_images([Image.new("RGB", (32, 32), c) for c in [(255, 0, 0), (0, 0, 255)]])
    for tags in tagger.tag(vecs):
        assert len(tags) <= 3
        assert all(0 <= t.score <= 1 for t in tags)
        assert [t.score for t in tags] == sorted((t.score for t in tags), reverse=True)


def test_read_exif_without_exif():
    assert read_exif(Image.new("RGB", (4, 4))) == (None, None)


def test_index_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Prisme" in r.text
    assert client.get("/static/app.js").status_code == 200
