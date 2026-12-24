# Classeur - Outil de classement automatique de documents PDF

**Classeur** est une application CLI conçue pour automatiser le classement, l'identification et 
la validation de documents PDF dans une structure de dossiers organisée (classeurs).

## Installation locale

Depuis la racine du dépôt, utiliser Python 3.15 comme dans l’image Docker.
La commande de classement utilise la locale `fr_CH.UTF-8`. Pour obtenir les
mêmes dates que dans le conteneur, utiliser le fuseau `Europe/Zurich`.

```bash
python3 -m venv venv
source venv/bin/activate
python3 -m pip install -r requirements.txt
python3 src/classement.py --help
```

Pour les PDF contenant du texte, utiliser `--extracteur simple` ou
`--extracteur tolerant`. Pour reconnaître des pages scannées sur macOS,
compiler SwiftOCR avec Swift puis indiquer son chemin dans le terminal courant.

```bash
swiftc swift/vision.swift -o swiftocr
export SWIFTOCR="$PWD/swiftocr"
```

Sans variable `SWIFTOCR`, le programme Python cherche `~/.local/bin/swiftocr`.
Pour tester l’extraction indépendamment des classeurs, utiliser le diagnostic.
Il lit une page par défaut et accepte un nombre strictement positif.

```bash
python3 src/extraire_text.py mon_document.pdf --module simple --pages 2
```

## Développement et tests

Les six modules de `src/` couvrent la CLI (`classement.py`), la configuration
(`classeur.py`), la création guidée (`nouveau_classeur.py`), les opérations sur les PDF (`document.py`), le diagnostic
(`extraire_text.py`) et la journalisation (`logging_config.py`).

```bash
venv/bin/python -B -m pytest tests -q -p no:cacheprovider
```

Les tests Python utilisent des fichiers temporaires et simulent SwiftOCR.
Le répertoire local `test/` sert aux essais Docker. Il est ignoré par Git.

## ⚙️ Configuration

### Structure d'un classeur

Un **classeur** est un dossier contenant un fichier de configuration JSON nommé `-classeur.json`.

**Exemple de configuration** (`/chemin/vers/classeur/-classeur.json`) :

```json
{
  "description": "Factures d'assurance voiture",
  "extracteur": "mac",
  "identification": [
    "Facture des primes",
    "TOYOTA",
    "10859002"
  ],
  "patterns": {
    "titre": "(Facture des primes)",
    "voiture": "(TOYOTA .*?\\d{2}.\\d{2}.\\d{2} - \\d{2}.\\d{2}.\\d{2})",
    "timestamp": "Zurich,.*?(\\d{1,2}(?:\\s+\\w+\\s+\\d{4}|\\.\\d{2}\\.\\d{4}))"
  },
  "transform": {
    "ancien_texte": "nouveau_texte"
  },
  "nom_fichier": [
    ["values", "titre"],
    ["values", "timestamp"],
    ["values", "voiture?"]
  ]
}
```

### Clés de configuration

| Clé              | Type | Description                                                            |
|------------------|------|------------------------------------------------------------------------|
| `description`    | str  | Description du classeur                                                |
| `extracteur`     | str  | Extracteur par défaut (`mac`, `simple`, `tolerant`)                    |
| `identification` | list | Liste de motifs pour identifier le document                            |
| `patterns`       | dict | Expressions régulières pour extraire des valeurs                       |
| `transform`      | dict | Remplacements de texte dans le nom final                               |
| `texte_fixe`     | dict | Textes constants à insérer dans le nom du fichier |
| `nom_fichier`    | list | Règles de construction du nom de fichier                               |

### Créer un classeur à partir d’un PDF

```bash
# Choisir un PDF du dossier d’entrée dans le terminal
./classement.sh --nouveau-classeur "Factures/Exemple"

# Ou désigner directement un PDF avec Python
venv/bin/python src/classement.py facture.pdf --base Finances --nouveau-classeur "Factures/Exemple"
```

Le dossier est relatif à la base. Sans `--base`, la CLI Python utilise le dossier
du PDF ou le dossier source. Le mode de création essaie `simple` puis SwiftOCR
si le PDF ne contient pas de texte. Utiliser `-e` pour choisir la méthode initiale.

1. Afficher le texte dans un terminal privé si nécessaire. Choisir un titre fixe et une description.
2. Saisir une ou plusieurs expressions littérales présentes dans le document, par exemple
   le fournisseur puis « Facture ». Éviter les données qui changent à chaque facture.
   Terminer par une ligne vide.
3. Choisir la date d’émission et vérifier le libellé qui la précède. Un libellé stable
   comme « Date de facturation » aide à la distinguer de l’échéance.
4. Vérifier le JSON et le nom proposé, par exemple `Facture Exemple 30 nov. 2026.pdf`.
   Confirmer avec `y`. Entrée annule la création.

L’assistant crée uniquement le dossier et son `-classeur.json`. Une configuration
existante est préservée. Le PDF reste en place. Tester ensuite le classement sur
un second document avant d’utiliser `--ranger`. La création est incompatible
avec `--ranger` et `--valider`.

### Vérifier la base sans fournir de PDF

```bash
# Avec Python, depuis le dépôt
venv/bin/python src/classement.py --valider --base Finances

# Avec Docker, sur la base définie par BASE_DIR (Finances par défaut)
./classement.sh --valider
```

La validation parcourt toujours les sous-dossiers, liste les fichiers acceptés
et affiche un bilan. Les avertissements seuls donnent le code `0`. Une erreur
ou l’absence de configuration donne le code `1`. La combinaison avec
`--ranger` est refusée (code `2`).

En Python, sans `--base`, la commande utilise le dossier de SOURCE ou le dossier
courant si SOURCE est absent. Le script Docker monte seulement la base en lecture
seule et ne démarre pas SwiftOCR.

### Validation automatique

Avant de lire les PDF, la CLI vérifie chaque `-classeur.json`. Les diagnostics
indiquent le chemin et la clé concernée sur la sortie d’erreur, même avec
`--log none`. Les indices commencent à zéro.

- **Avertissement** — Les clés inconnues et l’ancienne clé `pages` sont ignorées.
  `commentaires` est accepté sans avertissement. Pour plusieurs notes, utiliser
  une seule clé avec une liste de chaînes.
- **Configuration partielle** — Une liste d’identification vide ne reconnaît
  aucun PDF. Sans `patterns.timestamp` ou sans `nom_fichier`, le classeur
  peut servir à l’identification mais le rangement est impossible.
- **Erreur** — Le programme écarte le classeur si le JSON est invalide, si une
  clé est dupliquée, si une règle a un type incorrect, si l’extracteur est
  inconnu ou si un motif ou une référence est invalide. Les autres classeurs
  restent actifs, y compris avec `--ranger`. La commande renvoie le code `1`.

Les références de `nom_fichier` peuvent viser `identification`, `texte_fixe`
ou `values`. Même une référence facultative comme `ref?` doit correspondre
à une clé déclarée dans `patterns`. La présence de sa valeur dans le PDF est facultative.

### Identification et valeurs extraites

La recherche visite la base puis chaque sous-dossier par ordre de nom, en profondeur.
Le premier classeur dont tous les motifs d’identification correspondent au texte
est retenu. La recherche ignore la casse. Un motif d’identification invalide
écarte le classeur concerné dès le chargement.

Chaque expression de `patterns` doit contenir un groupe de capture. Sa première
capture fournit la valeur. Une capture vide ou composée uniquement d’espaces
compte comme absente. Le rangement exige un `timestamp` et un nom non vide.
Exemples de dates acceptées pour `timestamp` — `01.02.2025`, `01.02.25`,
`01.02.2025 14:30:00` et `1 février 2025`. Les mois français abrégés sont
acceptés avec ou sans point, par exemple `30 nov. 2026` et `30 nov 2026`.

### Construction du nom de fichier

Le nom est construit à partir de la liste `nom_fichier` :
- `[["texte_fixe", "text1"]]` → insère « Impôt » si le JSON contient `"texte_fixe": {"text1": "Impôt"}`
- `[["identification", 0]]` → premier élément de la liste `identification`
- `[["values", "titre"]]` → valeur extraite avec le pattern `titre`
- `[["values", "champ?"]]` → champ optionnel (le `?` rend le champ optionnel)

Déclarez la clé sans `?` dans `patterns`. Si la valeur manque, le nom omet
l’élément facultatif. Une référence sans `?` rend le champ obligatoire, même
s’il apparaît aussi avec `?`. Les motifs absents du modèle de nom restent
obligatoires. Une valeur obligatoire manquante bloque le rangement sans
changer le classeur identifié.

---

## 📖 Utilisation

Le classement analyse au maximum les trois premières pages de chaque PDF, quel que soit l’extracteur. Les anciens fichiers `-classeur.json` restent compatibles, mais la clé `pages` est ignorée. Retirez `-p` ou `--pages` et sa valeur des commandes de classement.

### 1. Vérifier un document (test)

```bash
# Vérifier un document (sans modification)
python3 src/classement.py mon_document.pdf

# Afficher le texte extrait
python3 src/classement.py mon_document.pdf --texte
```

### 2. Choisir la base et la méthode d’extraction

```bash
# Avec base de classeurs personnalisée
python3 src/classement.py mon_document.pdf --base /chemin/vers/les/classeurs

# Forcer un extracteur
python3 src/classement.py mon_document.pdf --extracteur simple

# Diagnostic uniquement, avec une limite personnalisée
python3 src/extraire_text.py mon_document.pdf --pages 1
```

### 3. Traiter un dossier complet

```bash
# Vérifier tous les PDF d'un dossier
python3 src/classement.py /dossier/contenant/pdf/

# Inclure les sous-dossiers lors du contrôle
python3 src/classement.py /dossier/contenant/pdf/ --recursif

# Classer automatiquement (déplacer et renommer)
python3 src/classement.py /dossier/contenant/pdf/ --ranger
```

### Comportement de `--ranger`

Le contrôle vérifie le dossier, le nom, la date de modification et les permissions
(`0400`). Si le chemin est correct, la date et les permissions sont corrigées sur
place. Un document déjà conforme reste intact.

Lors d’un déplacement, le programme crée une copie sans écraser de fichier.
Si `Facture.pdf` existe, il essaie `Facture (2).pdf`, puis `Facture (3).pdf`, etc.
Ce suffixe reste conforme dans le bon dossier tant que le nom initial est occupé.
La source est supprimée après vérification de la taille et des métadonnées de
la copie. Prévoir assez d’espace libre pour une copie du PDF, même sur un seul volume.
Après une modification, le programme actualise la date de `-classeur.json`.

### 4. Options avancées

```bash
# Niveau de journalisation (info, warn, error, debug, none)
python3 src/classement.py document.pdf --log debug

# Combiner les options
python3 src/classement.py /dossier/ --ranger --log info --base /classeurs/ --extracteur mac
```

---

## 🎛️ Options CLI

### `classement.py`

| Option             | Type   | Description                                                        |
|--------------------|--------|--------------------------------------------------------------------|
| `SOURCE`           | path   | Fichier PDF ou dossier à traiter (facultatif avec `--valider`)            |
| `--log, -l`        | choice | Niveau de journalisation: `info`, `warn`, `error`, `debug`, `none` |
| `--base, -b`       | path   | Dossier racine des classeurs (défaut: dossier de la source)        |
| `--extracteur, -e` | choice | Extracteur: `mac`, `simple`, `tolerant`                            |
| `--ranger, -r`     | flag   | Déplacer et renommer les documents                                 |
| `--texte, -t`      | flag   | Afficher le texte extrait                                          |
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

Sans `--base`, les classeurs sont recherchés dans le dossier de la source
(dossier parent si la source est un fichier).

---

## 🐳 Docker

L'application peut tourner dans un conteneur Docker. Les extracteurs
`simple` et `tolerant` (pdfplumber) lisent le texte dans le conteneur. En cas de
repli sur `mac`, SwiftOCR est appelé sur l’hôte macOS via HTTP.

### Image

| Élément        | Valeur                                        |
|----------------|-----------------------------------------------|
| Base           | `python:3.15-slim` (Debian)                   |
| Locale         | `fr_CH.UTF-8` (parsing des dates)             |
| Fuseau         | `Europe/Zurich`                               |
| Entrypoint     | `python3 /app/src/classement.py`              |
| Cmd par défaut | `/source --base /base`                        |

### Construction et test

```bash
# Préparer test/in avec des PDF fictifs et des classeurs sous test/
./test_docker.sh

# Arguments transmis à classement.py
./test_docker.sh -l info -e simple

# Autres dossiers
SOURCE_DIR=... BASE_DIR=... ./test_docker.sh
```

### Utilisation sur macOS

`classement.sh` utilise OrbStack, construit l’image et démarre le serveur OCR.
Par défaut, la source est `~/Desktop/A_classer` et la base est `~/iCloud/Finances/`.
La commande sans `--ranger` effectue un contrôle. Vérifier le bilan avant
d’appliquer les modifications aux mêmes dossiers.

```bash
./classement.sh
./classement.sh --ranger
```

### Service OCR

Le conteneur envoie le chemin relatif du PDF à
`http://host.docker.internal:8765/ocr`. Sur le Mac, `SOURCE` doit correspondre
au dossier monté sous `/source`. Le serveur écoute sur toutes les interfaces
et ne demande pas d’authentification. Limiter son accès aux clients de confiance.

Pour démarrer le serveur manuellement avec le binaire compilé à la racine du dépôt,
utiliser un terminal distinct.

```bash
SOURCE=/chemin/vers/source SWIFTOCR="$PWD/swiftocr" python3 swiftocr_server.py
```

Voir aussi la [documentation de l’image Docker](dockerhub-overview.md).

## 🔧 Extracteurs

| Extracteur  | Description                        | Cas d'utilisation           |
|-------------|------------------------------------|-----------------------------|
| `mac`       | SwiftOCR (binaire macOS, via API en Docker) | Documents scannés, images |
| `simple`    | pdfplumber avec extraction simple  | PDF textuels simples        |
| `tolerant`  | pdfplumber avec tolérance          | PDF avec espaces aléatoires |

Le choix de l'extracteur: valeur de `--extracteur` (CLI), sinon valeur
`extracteur` du classeur, sinon `mac` par défaut. Si `simple` ou `tolerant`
ne donnent aucun texte (p. ex. PDF image), l'extraction bascule
automatiquement sur `mac`.

Chaque classeur peut choisir sa méthode indépendamment. Pour un même document,
chaque méthode est exécutée au plus une fois, même si elle ne produit aucun texte.
Si SwiftOCR ne renvoie rien, le classement continue avec les classeurs suivants.

---

## Journalisation

`--log` accepte `none` (défaut), `error`, `warn`, `info` et `debug`.
Les journaux sont écrits sur la sortie d’erreur. Le bilan reste visible avec
`none`. Les chemins et les métadonnées peuvent contenir des données personnelles.

## ⚠️ Limitations connues

- Dépendance à SwiftOCR pour macOS (extracteur `mac`)
- La reconnaissance OCR peut échouer sur des documents de mauvaise qualité
- Les permissions `r--------` peuvent poser problème sur certains systèmes

---

## Exemple de classement d’une facture

```bash
# 1. Créer la structure de classeurs
mkdir -p ~/Documents/Classeurs/Factures

# 2. Créer un fichier de configuration pour Factures
cat > ~/Documents/Classeurs/Factures/-classeur.json << 'EOF'
{
  "description": "Factures personnelles",
  "extracteur": "mac",
  "identification": ["Facture", "N°"],
  "patterns": {
    "num_facture": "N°\\s*(\\d+)",
    "timestamp": "Date:\\s*(\\d{2}\\.\\d{2}\\.\\d{4})",
    "montant": "Montant:\\s*(\\d+\\.\\d{2})"
  },
  "nom_fichier": [
    ["values", "timestamp"],
    ["values", "num_facture"],
    ["values", "montant"]
  ]
}
EOF

# 3. Vérifier le classement (sans modification)
python3 src/classement.py ~/Téléchargements/facture.pdf --base ~/Documents/Classeurs -t

# 4. Classer automatiquement
python3 src/classement.py ~/Téléchargements/facture.pdf --ranger --base ~/Documents/Classeurs --log info
```
