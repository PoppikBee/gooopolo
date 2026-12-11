"""Vocabulaire de mots-clés de Prisme.

Chaque entrée : (libellé affiché en français, description anglaise pour le modèle).
Les prompts anglais donnent de meilleurs scores, même avec le modèle multilingue.
Le vocabulaire est organisé par catégorie. Le tagger fait un softmax *par catégorie*,
ce qui permet d'obtenir plusieurs mots-clés (un lieu, un sujet, une lumière, etc.).

Pour enrichir le vocabulaire : ajoutez des lignes ici, puis relancez « réétiqueter ».
"""
from __future__ import annotations

VOCABULARY: dict[str, list[tuple[str, str]]] = {
    "lieu": [
        ("plage", "a beach"),
        ("mer", "the sea or ocean"),
        ("montagne", "mountains"),
        ("forêt", "a forest"),
        ("campagne", "countryside fields"),
        ("désert", "a desert"),
        ("lac", "a lake"),
        ("rivière", "a river"),
        ("cascade", "a waterfall"),
        ("ville", "a city street"),
        ("architecture", "a building facade, architecture"),
        ("intérieur", "an indoor room"),
        ("cuisine", "a kitchen"),
        ("restaurant", "a restaurant or cafe"),
        ("concert", "a concert stage"),
        ("parc", "a park"),
        ("jardin", "a garden"),
        ("port", "a harbor with boats"),
        ("route", "a road"),
        ("pont", "a bridge"),
        ("église", "a church"),
        ("château", "a castle"),
        ("neige", "a snowy landscape"),
        ("falaise", "cliffs by the coast"),
        ("aéroport", "an airport"),
        ("gare", "a train station"),
        ("studio", "a photo studio backdrop"),
    ],
    "sujet": [
        ("portrait", "a portrait of a person"),
        ("groupe", "a group of people"),
        ("enfant", "a child"),
        ("bébé", "a baby"),
        ("couple", "a couple"),
        ("foule", "a crowd"),
        ("chien", "a dog"),
        ("chat", "a cat"),
        ("cheval", "a horse"),
        ("oiseau", "a bird"),
        ("insecte", "an insect"),
        ("poisson", "a fish"),
        ("fleur", "a flower"),
        ("arbre", "a tree"),
        ("voiture", "a car"),
        ("voiture ancienne", "a vintage classic car"),
        ("moto", "a motorcycle"),
        ("vélo", "a bicycle"),
        ("bateau", "a boat"),
        ("avion", "an airplane"),
        ("train", "a train"),
        ("nourriture", "food on a plate"),
        ("boisson", "a drink"),
        ("gâteau", "a cake"),
        ("instrument de musique", "a musical instrument"),
        ("livre", "a book"),
        ("ordinateur", "a computer"),
        ("téléphone", "a smartphone"),
        ("vêtements", "fashion clothing"),
        ("chaussures", "shoes"),
        ("bijou", "jewelry"),
        ("meuble", "furniture"),
        ("œuvre d'art", "a painting or artwork"),
        ("graffiti", "graffiti street art"),
        ("panneau", "a sign with text"),
    ],
    "activité": [
        ("mariage", "a wedding"),
        ("fête", "a party"),
        ("anniversaire", "a birthday celebration"),
        ("sport", "people playing sport"),
        ("course", "people running"),
        ("natation", "people swimming"),
        ("surf", "surfing"),
        ("ski", "skiing"),
        ("randonnée", "hiking"),
        ("danse", "people dancing"),
        ("repas", "people eating a meal"),
        ("voyage", "travel and tourism"),
        ("travail", "people working"),
        ("cérémonie", "a ceremony"),
    ],
    "lumière": [
        ("coucher de soleil", "a sunset"),
        ("lever de soleil", "a sunrise"),
        ("heure dorée", "golden hour warm light"),
        ("nuit", "a night scene"),
        ("contre-jour", "backlit, against the light"),
        ("silhouette", "a dark silhouette"),
        ("néon", "neon lights"),
        ("bougie", "candlelight"),
        ("lumière douce", "soft diffused light"),
        ("lumière dure", "harsh direct sunlight with strong shadows"),
        ("clair-obscur", "dramatic chiaroscuro lighting"),
    ],
    "météo": [
        ("ciel bleu", "a clear blue sky"),
        ("nuageux", "a cloudy sky"),
        ("pluie", "rain"),
        ("brouillard", "fog or mist"),
        ("orage", "a storm"),
        ("arc-en-ciel", "a rainbow"),
    ],
    "style": [
        ("noir et blanc", "a black and white photo"),
        ("vintage", "a vintage retro photo"),
        ("minimaliste", "a minimalist composition"),
        ("macro", "a macro close-up photo"),
        ("paysage", "a wide landscape photo"),
        ("vue aérienne", "an aerial drone photo"),
        ("flou artistique", "shallow depth of field with bokeh"),
        ("pose longue", "a long exposure photo"),
        ("symétrie", "a symmetrical composition"),
        ("reflet", "a reflection"),
        ("texture", "a close-up texture"),
        ("capture d'écran", "a screenshot"),
        ("document", "a scanned document"),
    ],
    "ambiance": [
        ("calme", "a calm peaceful scene"),
        ("dramatique", "a dramatic moody scene"),
        ("joyeux", "a joyful happy scene"),
        ("mélancolique", "a melancholic scene"),
        ("mystérieux", "a mysterious atmosphere"),
        ("chaleureux", "a warm cozy atmosphere"),
        ("froid", "a cold blue atmosphere"),
    ],
    "saison": [
        ("printemps", "spring"),
        ("été", "summer"),
        ("automne", "autumn with colorful leaves"),
        ("hiver", "winter"),
    ],
}

# Plusieurs gabarits de phrase, moyennés : les scores sont plus stables qu'avec un seul.
PROMPT_TEMPLATES = [
    "a photo of {}.",
    "a picture showing {}.",
    "{}",
]

# Score softmax minimal pour retenir un mot-clé, par catégorie.
# Les petites catégories demandent un seuil plus élevé (il y a moins de concurrents).
CATEGORY_THRESHOLDS = {
    "lieu": 0.25,
    "sujet": 0.25,
    "activité": 0.35,
    "lumière": 0.35,
    "météo": 0.45,
    "style": 0.35,
    "ambiance": 0.45,
    "saison": 0.55,
}


def flat_vocabulary() -> list[tuple[str, str, str]]:
    """Liste à plat de (catégorie, libellé, description)."""
    return [(cat, label, desc) for cat, items in VOCABULARY.items() for label, desc in items]
