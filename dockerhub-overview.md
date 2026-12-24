# Classeur — classement automatique de documents PDF

Image Docker de **Classeur**, outil CLI qui identifie, valide, renomme et range automatiquement des documents PDF dans une arborescence de « classeurs » décrite par des fichiers de configuration `-classeur.json`.

- ✅ Extraction du texte des trois premières pages au maximum (pdfplumber ou SwiftOCR)
- ✅ Identification automatique par motifs configurés
- ✅ Validation du nom, de la date et des permissions des fichiers
- ✅ Déplacement et renommage selon les règles définies
- ✅ Multi-classeurs et journalisation à niveaux (`info`, `warn`, `error`, `debug`, `none`)

## Contenu de l'image

| Élément       | Valeur                                        |
|---------------|-----------------------------------------------|
| Base          | `python:3.15-slim` (Debian)                   |
| Locale        | `fr_CH.UTF-8` (parsing des dates)             |
| Fuseau        | `Europe/Zurich`                               |
| Entrypoint    | `python3 /app/src/classement.py`              |
| Cmd par défaut| `/source --base /base`                        |

## Architecture

```
┌─────────────┐                ┌──────────────────────────────┐
│  Host macOS │                │  Conteneur classeur          │
│             │  /source, /base│                              │
│  fichiers ──┼───────────────►│  classement.py               │
│             │                │   ├─ simple / tolerant       │
│  swiftocr ──┼◄── :8765/ocr ──┼───┤  = pdfplumber (autonome) │
│  _server.py │ host.docker.   │   └─ mac                     │
│             │ internal       │      = OCR via l'API du host │
└─────────────┘                └──────────────────────────────┘
```

## Modules d'extraction

| Module     | Moteur                        | Fonctionne dans le conteneur | Cas d'utilisation              |
|------------|-------------------------------|------------------------------|--------------------------------|
| `simple`   | pdfplumber                    | ✅ autonome                  | PDF textuels                   |
| `tolerant` | pdfplumber (tolérant espaces) | ✅ autonome                  | PDF avec espaces aléatoires    |
| `mac`      | SwiftOCR via API du host      | ⚠️ requiert le serveur OCR   | Documents scannés, images      |

## Utilisation

```bash
docker run --rm \
    --add-host=host.docker.internal:host-gateway \
    -v "$SOURCE_DIR:/source" \
    -v "$BASE_DIR:/base" \
    jaihemme/appl.classeur \
    /source --base /base -l warn
```

Tous les arguments passés après le nom de l'image sont transmis à `classement.py`.

### Créer un classeur

```bash
docker run --rm -it --add-host=host.docker.internal:host-gateway \
    -v "$SOURCE_DIR:/source:ro" -v "$BASE_DIR:/base" \
    jaihemme/appl.classeur /source --base /base --nouveau-classeur "Factures/Exemple"
```

Choisir le PDF, les expressions d’identification et la date, puis confirmer
le nom proposé. La commande crée le JSON sans déplacer le PDF ni remplacer
une configuration existante.

### Valider les configurations sans PDF

```bash
docker run --rm --network none -v "$BASE_DIR:/base:ro" \
    jaihemme/appl.classeur --valider --base /base
```

Les sous-dossiers sont inclus automatiquement. Aucun serveur OCR n’est nécessaire.
Le code de sortie vaut `0` si les seuls diagnostics sont des avertissements,
`1` en cas d’erreur ou de base vide. L’option `--ranger` est incompatible.

### Options CLI

| Option         | Description                                                        |
|----------------|--------------------------------------------------------------------|
| `--log, -l`    | Niveau de journalisation : `info`, `warn`, `error`, `debug`, `none`|
| `--base, -b`   | Dossier racine des classeurs (défaut : `/base`)                    |
| `--extracteur, -e` | Module d'extraction : `mac`, `simple`, `tolerant`                  |
| `--ranger, -r` | Déplacer et renommer les documents                                 |
| `--texte, -t`  | Afficher le texte extrait                                          |
| `--nouveau-classeur DOSSIER` | Créer une configuration interactive à partir d’un PDF |
| `--valider` | Vérifier les configurations de la base sans lire de PDF |
| `--recursif` | Inclure les PDF des sous-dossiers |

La recherche des PDF ignore la casse de l’extension et les liens symboliques
rencontrés dans le dossier. Elle se limite au premier niveau par défaut.
Avec `--recursif`, les sous-dossiers sont inclus, même les classeurs déjà remplis.
La recherche des fichiers `-classeur.json` reste récursive dans tous les cas.

`--texte` affiche le texte normalisé une fois par méthode utilisée pour chaque
PDF, même sans correspondance. La sortie peut contenir des données personnelles.

### Bilan et codes de sortie

Le traitement continue après une erreur sur un document. Le bilan distingue les
PDF conformes, à corriger, rangés, non identifiés et en erreur.

| Code | Signification |
|---|---|
| `0` | Contrôle réussi, même si des corrections sont proposées, ou rangement réussi. |
| `1` | Configuration écartée, aucun classeur valide, aucun PDF ou document non identifié ou en erreur. |
| `2` | Argument ou option invalide. |

### Volumes

| Volume   | Contenu                                        |
|----------|------------------------------------------------|
| `/source`| PDF à classer                                  |
| `/base`  | Classeurs avec leur fichier `-classeur.json`   |

## Prérequis pour le module `mac`

SwiftOCR ne tourne que sur macOS : le conteneur appelle un petit serveur HTTP
(`swiftocr_server.py`) lancé sur le host. Le dossier passé à `SOURCE` doit être
**le même** que celui mappé sur `/source` (le serveur refuse sinon tout fichier
hors de ce dossier — HTTP 403).

```bash
SOURCE=/chemin/vers/source \
SWIFTOCR=/chemin/vers/swiftocr \
python3 swiftocr_server.py
# Écoute sur toutes les interfaces au port 8765
```

Le conteneur joint le serveur via `http://host.docker.internal:8765/ocr`
(`--add-host=host.docker.internal:host-gateway` requis sur Linux).

## Configuration d'un classeur

Chaque classeur est un dossier contenant un fichier `-classeur.json` :

```json
{
  "description": "Factures d'assurance voiture",
  "extracteur": "mac",
  "identification": ["Facture des primes", "TOYOTA"],
  "patterns": {
    "titre": "(Facture des primes)",
    "timestamp": "Zurich,.*?(\\d{1,2}(?:\\s+\\w+\\s+\\d{4}|\\.\\d{2}\\.\\d{4}))"
  },
  "nom_fichier": [
    ["values", "titre"],
    ["values", "timestamp"]
  ]
}
```

- `identification` : motifs recherchés pour identifier le document
- `patterns` : expressions régulières pour extraire des valeurs
- `nom_fichier` : règles de construction du nom final
  (`[["values", "champ?"]]` — le `?` rend un champ optionnel)

Le contrôle des configurations précède la lecture des PDF. Les clés inconnues
provoquent un avertissement. Les doublons, les expressions invalides et les
références introuvables écartent le classeur concerné. Les autres classeurs
restent actifs et la commande renvoie le code `1` si un classeur a été écarté.

## Construction de l'image

```bash
git clone  && cd appl.classeur
docker build -t jaihemme/appl.classeur .
docker push jaihemme/appl.classeur
```

## Contrôle et rangement

Sans `--ranger`, la commande vérifie le dossier, le nom, la date et les
permissions. Le premier classeur correspondant est retenu en parcourant
les dossiers en profondeur par ordre de nom. La date `timestamp` est obligatoire.

Avec `--ranger`, le fichier est placé dans le classeur avec les permissions
`0400`. En cas de collision, un suffixe numéroté préserve les deux PDF.
Le déplacement demande assez de place pour une copie temporaire du fichier.

## Limitations connues

- Le module `mac` nécessite un host macOS avec SwiftOCR et le serveur OCR
- L'OCR peut échouer sur des documents de mauvaise qualité
- Les permissions `r--------` peuvent poser problème sur certains systèmes
