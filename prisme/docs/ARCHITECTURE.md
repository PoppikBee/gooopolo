# Prisme — architecture

Prisme est un gestionnaire de photos local, piloté par l'IA. C'est une
application **originale** : elle ne reprend ni le code, ni les API, ni les
modèles, ni les données d'aucun logiciel existant. Elle s'inspire uniquement
des **catégories de fonctions** qu'on trouve sur le marché.

---

## 1. Panorama fonctionnel du marché

Ce schéma regroupe les fonctions **publiquement annoncées** par les outils de
la catégorie « catalogage photo assisté par IA ». Il décrit ce que les
logiciels *font* pour l'utilisateur, pas comment ils sont construits en
interne (cette partie n'est pas publique).

```mermaid
mindmap
  root((Gestion photo<br/>assistée par IA))
    Indexation
      Scan de dossiers
      Lecture EXIF / XMP
      Vignettes
      Traitement 100 % local
    Mots-clés IA
      Génération automatique
      Vocabulaire hiérarchique
      Validation / rejet manuel
      Écriture XMP / IPTC
    Recherche
      Par mots-clés
      En langage naturel
      Par image exemple
      Filtres EXIF date, appareil, objectif
    Visages
      Détection
      Regroupement
      Nommage
    Qualité
      Note esthétique
      Netteté / flou
      Yeux fermés
    Nettoyage
      Doublons exacts
      Quasi-doublons / rafales
    Intégration
      Plugin d'éditeur photo
      Application autonome
      Export / collections
```

### Ce que chaque famille d'outils fait de mieux

| Outil (catégorie) | Point fort à retenir | Ce qu'on en tire pour Prisme |
|---|---|---|
| Excire Foto (commercial) | Mots-clés IA hors ligne, recherche par exemple, intégration à Lightroom | Tout reste **local** ; les mots-clés sont modifiables et exportables en XMP |
| Lightroom Classic (commercial) | Catalogue centralisé, métadonnées non destructives, collections | Une **base SQLite** qui ne modifie jamais les originaux |
| digiKam (libre) | Métadonnées XMP/IPTC très complètes, hiérarchie de tags | Des **mots-clés hiérarchiques** (catégorie › terme) et un export standard |
| PhotoPrism (libre) | Application web locale, classification automatique | Une **interface web locale** servie par le backend |
| Immich (libre) | Recherche sémantique CLIP, visages, indexation en tâches de fond | Des **embeddings CLIP** et une recherche vectorielle, avec des tâches asynchrones |

---

## 2. Architecture de Prisme

```mermaid
flowchart LR
  subgraph UI["Interface web locale (HTML/JS)"]
    G[Grille de photos]
    S[Barre de recherche]
    K[Panneau mots-clés]
    D[Détail + similaires]
  end

  subgraph API["Backend FastAPI"]
    R[Routes REST /api/*]
    J[Gestionnaire de tâches<br/>indexation en arrière-plan]
  end

  subgraph CORE["Cœur Python"]
    SC[Scanner<br/>fichiers, hash, EXIF, vignettes]
    EM[Embedder<br/>CLIP via open_clip]
    TG[Tagger<br/>zéro-shot sur vocabulaire]
    SE[Moteur de recherche<br/>similarité cosinus]
  end

  subgraph DATA["Données locales"]
    DB[(SQLite<br/>photos, mots-clés,<br/>embeddings)]
    TH[[Cache de vignettes]]
    PH[[Vos photos<br/>lecture seule]]
  end

  UI <--> R
  R --> J --> SC --> EM --> TG
  SC --> PH
  SC --> TH
  EM --> DB
  TG --> DB
  R --> SE --> DB
  SE --> EM
```

### Pipeline d'indexation

```mermaid
sequenceDiagram
  participant U as Utilisateur
  participant A as API
  participant J as Tâche de fond
  participant S as Scanner
  participant E as Embedder (CLIP)
  participant T as Tagger
  participant DB as SQLite

  U->>A: POST /api/library/scan {dossier}
  A->>J: crée la tâche, renvoie job_id
  loop pour chaque image
    J->>S: hash + EXIF + vignette
    S-->>J: métadonnées
    alt image nouvelle ou modifiée
      J->>E: embedding image (vecteur normalisé)
      J->>T: score vs vocabulaire
      T-->>J: mots-clés + confiance
      J->>DB: upsert photo, embedding, mots-clés (source=ai)
    end
  end
  U->>A: GET /api/jobs/{job_id} (progression)
```

### Recherche

1. **Texte libre** (« coucher de soleil sur la mer ») : le texte est encodé
   par CLIP, puis comparé par cosinus à toutes les images.
2. **Mots-clés** : filtre exact par mot-clé (IA ou manuel).
3. **Mixte** : le filtre par mots-clés réduit l'ensemble, puis la
   similarité sémantique le trie.
4. **Par exemple** : l'embedding d'une photo sert de requête.

Les embeddings sont normalisés (norme L2 = 1), donc le cosinus se réduit à
un simple produit scalaire `matrice @ requête` en NumPy. Ça reste rapide
jusqu'à environ 100 000 photos. Au-delà, on pourra brancher FAISS ou
sqlite-vec derrière la même interface.

### Modèle de données (SQLite)

```mermaid
erDiagram
  PHOTO ||--o{ PHOTO_KEYWORD : a
  KEYWORD ||--o{ PHOTO_KEYWORD : "est utilisé par"
  PHOTO ||--o| EMBEDDING : possède

  PHOTO {
    int id PK
    text path UK
    text sha1
    int width
    int height
    text taken_at
    text camera
    real mtime
  }
  KEYWORD {
    int id PK
    text label UK
    text category
  }
  PHOTO_KEYWORD {
    int photo_id FK
    int keyword_id FK
    real score
    text source "ai | manual"
    int rejected
  }
  EMBEDDING {
    int photo_id PK
    text model
    blob vector "float32"
  }
```

### Choix techniques

| Sujet | Choix | Pourquoi |
|---|---|---|
| Modèle IA | `open_clip` multilingue (XLM-R + ViT-B/32, LAION-5B) | Libre, local, comprend les requêtes en français |
| Embedder | Interface `Embedder` interchangeable | Permet de tester sans GPU et de changer de modèle plus tard |
| Mots-clés | Zéro-shot sur un vocabulaire maison | Pas d'entraînement nécessaire ; vocabulaire modifiable |
| API | FastAPI | Typage, docs OpenAPI auto sur `/docs` |
| Front | HTML/JS sans build | Cohérent avec le site gooo.polo, aucune chaîne de compilation |
| Originaux | Jamais modifiés | Les données IA vivent dans SQLite ; l'export XMP viendra en option |

---

## 3. Feuille de route

| Version | Contenu |
|---|---|
| **v0.1** (ce commit) | Scan, vignettes, EXIF, mots-clés IA, recherche texte / mots-clés / par exemple, interface web |
| v0.2 | Édition manuelle des mots-clés dans l'UI, export XMP (sidecar), filtres EXIF |
| v0.3 | Doublons (pHash) et quasi-doublons (embeddings) |
| v0.4 | Note esthétique (prédicteur LAION) |
| v0.5 | Visages : détection, regroupement, nommage |
