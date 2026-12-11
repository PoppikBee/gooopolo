# Prisme

Photothèque **locale** avec mots-clés générés par IA et recherche en langage naturel.
Vos photos ne quittent jamais votre machine et ne sont jamais modifiées.

- Mots-clés automatiques (117 termes, 8 catégories : lieu, sujet, lumière, ambiance…)
- Recherche en français : « coucher de soleil sur la mer », « chien dans la neige »
- Recherche par mots-clés, ou mixte (filtre par mots-clés puis tri sémantique)
- Photos similaires
- Ajout et retrait de mots-clés à la main : un mot-clé IA rejeté n'est plus reproposé

L'architecture et la feuille de route sont décrites dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Installation

Python 3.10 ou plus récent.

```bash
cd prisme
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-ai.txt
```

Au premier lancement, le modèle CLIP multilingue (environ 1 Go) est téléchargé depuis
Hugging Face, puis mis en cache. Ensuite, tout tourne hors ligne. Sur un Mac Apple Silicon,
le GPU est utilisé automatiquement (MPS).

## Utilisation

```bash
python -m prisme serve            # → http://127.0.0.1:8765
```

Dans l'interface, collez le chemin d'un dossier dans « Indexer un dossier », puis lancez.
L'indexation tourne en arrière-plan, avec une barre de progression. Un nouveau scan ne
traite que les photos nouvelles ou modifiées, et retire de l'index celles qui ont été supprimées.

En ligne de commande :

```bash
python -m prisme index ~/Photos/2025
python -m prisme search "voiture ancienne au coucher du soleil" -n 5
```

La documentation interactive de l'API est disponible sur http://127.0.0.1:8765/docs.

## Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `PRISME_HOME` | `~/.prisme` | Base SQLite et vignettes |
| `PRISME_EMBEDDER` | `clip` | Mettre `fake` pour tester sans torch (mots-clés et recherche **aléatoires**) |
| `PRISME_CLIP_MODEL` | `xlm-roberta-base-ViT-B-32` | Modèle open_clip |
| `PRISME_CLIP_PRETRAINED` | `laion5b_s13b_b90k` | Poids pré-entraînés |
| `PRISME_DEVICE` | `auto` | `cuda`, `mps` ou `cpu` |

Si vous changez de modèle, relancez l'indexation avec « Tout réanalyser » : les embeddings
sont stockés par modèle.

## Vocabulaire

Le vocabulaire se trouve dans [`prisme/vocabulary.py`](prisme/vocabulary.py) : un libellé
français et une description anglaise pour le modèle. Pour l'enrichir, ajoutez des lignes,
puis relancez l'indexation avec « Tout réanalyser ». Les seuils de chaque catégorie
(`CATEGORY_THRESHOLDS`) règlent la sévérité : un seuil plus haut donne moins de mots-clés,
mais plus sûrs.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Les tests utilisent l'embedder factice : ils n'ont besoin ni de torch ni du modèle.
