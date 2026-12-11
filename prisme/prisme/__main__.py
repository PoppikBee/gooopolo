"""Point d'entrée : `python -m prisme serve` ou `python -m prisme index <dossier>`."""
from __future__ import annotations

import argparse
import logging

from .config import Settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="prisme", description="Gestionnaire de photos local avec IA")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Lancer l'interface web locale")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    p_index = sub.add_parser("index", help="Indexer un dossier en ligne de commande")
    p_index.add_argument("folder")
    p_index.add_argument("--retag", action="store_true", help="Réindexer même les photos à jour")

    p_search = sub.add_parser("search", help="Rechercher en ligne de commande")
    p_search.add_argument("query")
    p_search.add_argument("-n", type=int, default=10)

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = Settings()

    if args.cmd == "serve":
        import uvicorn

        from .api import create_app

        uvicorn.run(create_app(settings), host=args.host, port=args.port)
        return

    from .api import build_services

    svc = build_services(settings)
    if args.cmd == "index":
        job = svc.indexer.run_sync(args.folder, retag=args.retag)
        print(f"{job.status} : {job.indexed} indexées, {job.skipped} ignorées, "
              f"{job.removed} retirées, {len(job.errors)} erreurs")
        for err in job.errors[:10]:
            print("  !", err)
    elif args.cmd == "search":
        for hit in svc.search.search(text=args.query, limit=args.n):
            row = svc.db.get_photo(hit.photo_id)
            print(f"{hit.score:6.3f}  {row['path']}")


if __name__ == "__main__":
    main()
