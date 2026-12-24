# Consignes pour le dépôt Classeur

Au début de chaque nouvelle session sur ce dépôt, lire [CONTEXTE.md](CONTEXTE.md) avant de commencer le travail. Vérifier les points pertinents dans le code et les commits plus récents. Si une décision durable change, mettre à jour la section correspondante du contexte.

Ces consignes couvrent tout le dépôt. Conserver le français pour les messages de la CLI, la documentation et les commentaires.

## Repères

- `src/classement.py` orchestre la CLI Click. `src/extraire_text.py` permet de tester l’extraction seule.
- `src/nouveau_classeur.py` crée une configuration à partir d’un PDF témoin. Préserver la confirmation avant écriture et le refus d’écraser un classeur existant.
- `src/classeur.py` découvre les fichiers `-classeur.json` et applique les règles d’identification. Préserver la compatibilité des configurations existantes et des options CLI. Documenter les changements de comportement dans `README.md`.
- `src/document.py` gère l’extraction, le nommage, les contrôles et le rangement. Les modes `simple` et `tolerant` utilisent pdfplumber. Le mode `mac` utilise SwiftOCR en local ou via `swiftocr_server.py`.
- Pour les dates, tenir compte de la locale `fr_CH.UTF-8` et du fuseau `Europe/Zurich` utilisés dans Docker.

## Protection des documents

- Sans `--ranger`, préserver les noms, emplacements, dates de modification et permissions des PDF et des configurations.
- Pour tester `--ranger`, créer les PDF et les classeurs dans un répertoire temporaire isolé. Fournir explicitement la source et `--base`. Le rangement peut aussi modifier la date du fichier `-classeur.json`.
- Éviter `classement.sh` pour les tests. Ses chemins par défaut ciblent des documents personnels. Utiliser des données fictives et ne pas publier de texte OCR ni de journaux contenant des données personnelles.

## Vérifications

Depuis la racine, avec l’environnement virtuel du projet et les dépendances de `requirements.txt`, lancer la suite Python avec

```bash
venv/bin/python -B -m pytest tests -q -p no:cacheprovider
```

Les tests Python sont dans `tests/`. Le dossier `test/` sert aux essais Docker. Simuler les appels SwiftOCR dans les tests unitaires. Préciser si le service réel ou Docker ont été testés lorsque le changement les concerne.

Pour chaque correction, ajouter un test de régression ciblé. Selon le code touché, vérifier les cas suivants.

- **Rangement** — Vérifier le dossier, le nom, la date et les permissions. Une seconde exécution doit laisser un document correctement classé intact. Distinguer le fichier lui-même d’un autre PDF déjà présent à destination et préserver les deux en cas de collision.
- **Métadonnées** — Valider le nom et la date avant toute modification. Tester les champs facultatifs absents et les dates invalides.
- **Extraction** — Le classement analyse au maximum les trois premières pages, même si un ancien JSON contient `pages`. Conserver `--pages` pour le diagnostic dans `extraire_text.py`. Tester plusieurs extracteurs sur un même document et respecter la priorité de `--extracteur`.
