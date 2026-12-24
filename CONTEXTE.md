# Contexte du projet appl.classeur

État de référence au 24 décembre 2026, après le commit `13fa60c`. Les résultats de tests ci-dessous correspondent à cette version. Consulter [AGENTS.md](AGENTS.md) pour les consignes de travail et [README.md](README.md) pour les commandes et les exemples JSON.

## Reprendre le travail

Classeur identifie des PDF administratifs et financiers, propose un dossier et un nom, puis applique les corrections sur demande. L’utilisateur préfère avancer par étapes cohérentes, avec des tests et une revue des différences à chaque étape. Il effectue lui-même les commits, sauf demande explicite. Signaler les nouveaux fichiers à inclure.

Commencer par examiner les changements locaux et les commits intervenus depuis la version de référence.

```bash
git status --short
git log -5 --oneline
venv/bin/python -B -m pytest tests -q -p no:cacheprovider
```

Les PDF et les configurations réelles sont privés. Sur le Mac de travail, `Finances` pointe vers iCloud. Une écriture via ce lien touche les fichiers réels. Pour les essais de rangement, utiliser des copies isolées avec une source et une base temporaires explicites. Ne pas consigner ici de contenu OCR, de numéros de compte ou de noms de documents personnels.

## Architecture et décisions

| Module dans `src/` | Rôle et comportement à préserver |
|---|---|
| `classement.py` | CLI Click, parcours des PDF, choix du premier classeur correspondant et bilan. Les sous-dossiers de la source sont inclus uniquement avec `--recursif`. |
| `classeur.py` | Découverte récursive des `-classeur.json`, validation et identification. La base est visitée en premier, puis les sous-dossiers par ordre de nom, en profondeur. Cet ordre départage les configurations qui se chevauchent. |
| `document.py` | Extraction, normalisation Unicode, métadonnées, nommage, contrôle et rangement. Le texte retenu doit correspondre au classeur identifié. |
| `extraire_text.py` | Diagnostic indépendant. L’option `--pages` permet de tester une autre limite sans modifier le classement. |
| `nouveau_classeur.py` | Assistant interactif sur un PDF témoin. Il propose un titre fixe et une date, teste les règles, puis crée le JSON après confirmation. |
| `logging_config.py` | Diagnostics sur la sortie d’erreur. L’affichage du texte extrait est explicite avec `--texte` dans la CLI de classement. |

### Extraction et identification

La limite de trois pages simplifie le cache et évite que le premier classeur impose son nombre de pages aux suivants. Chaque document mémorise les résultats par méthode, y compris les échecs sans texte. La priorité est donnée à `--extracteur`, puis à la configuration du classeur, puis à `mac`. Les méthodes `simple` et `tolerant` utilisent pdfplumber et se rabattent sur SwiftOCR si nécessaire. L’assistant de création commence par `simple` par défaut.

Tous les motifs de `identification` doivent correspondre sans distinction de casse. Chaque expression de `patterns` fournit sa première capture. Dans `nom_fichier`, les sources acceptées sont `identification`, `values` et `texte_fixe`. Le suffixe `?` rend une valeur facultative, mais sa clé doit exister dans `patterns`. Un champ obligatoire manquant bloque le rangement dans le classeur identifié.

### Validation et rangement

- `--valider --base DOSSIER` contrôle les configurations sans PDF. Les clés inconnues et l’ancienne clé `pages` déclenchent un avertissement. `commentaires` est accepté. Les doublons, références invalides et expressions incorrectes écartent le classeur concerné. Les autres restent actifs.
- `--nouveau-classeur DOSSIER` crée un classeur dans la base sans déplacer le PDF. Vérifier la règle sur un second document, surtout si plusieurs dates figurent sur la facture.
- Sans `--ranger`, le contrôle laisse les documents en place. Avec cette option, vérifier le nom, le dossier, la date issue de `timestamp` et le mode `0400`. Une correction de date ou de permissions seule se fait sur place.
- Un déplacement crée la destination sans écrasement, contrôle la taille et les métadonnées, puis supprime la source. Prévoir l’espace pour une copie. Le suffixe `(2)`, `(3)`, etc. reste conforme tant que le nom initial est occupé. Un second passage sur un document conforme ne doit rien modifier.
- Le code de sortie `0` inclut les corrections proposées sans rangement. Le code `1` peut signaler un document non identifié, une erreur ou un classeur écarté. Le code `2` indique une erreur d’utilisation.

## Environnement local et Docker

Le projet utilise Python 3.15, la locale `fr_CH.UTF-8` et le fuseau `Europe/Zurich` dans Docker. Les abréviations françaises varient entre macOS et Debian. La conversion des dates accepte notamment `nov.` et `nov`.

Sur macOS, SwiftOCR utilise Apple Vision. En local, `SWIFTOCR` désigne le binaire. Dans Docker, le client appelle le serveur de l’hôte sur `host.docker.internal:8765/ocr`. Le dossier `SOURCE` du serveur doit correspondre au volume `/source` du conteneur. Le serveur écoute sur toutes les interfaces sans authentification.

`classement.sh` utilise OrbStack et Docker. Par défaut, il monte le dossier personnel `~/Desktop/A_classer` et la base `~/iCloud/Finances/`. En mode PDF, il peut arrêter un serveur OCR déjà lancé. Le mode `--valider` monte uniquement la base en lecture seule. `tests/` contient les tests Python. `test/` contient les données locales d’intégration, ignorées par Git.

## Historique des décisions

| Commit | Changement |
|---|---|
| `59d3062` | Limite commune de trois pages pour le classement. |
| `237b4e4` | Cache par extracteur et choix indépendant pour chaque classeur. |
| `bee25a6` | Champs facultatifs et contrôle des captures nécessaires au nom. |
| `9a3a7f6` | Rangement reproductible, protection contre les collisions et correction sur place. |
| `b8c3472` | Recherche des PDF, affichage du texte, bilan et codes de sortie. |
| `3b2032e` | Nettoyage, journalisation, ordre de découverte et documentation. |
| `411b9ba` | Mois français, prise en charge de `texte_fixe`, validation automatique et `--valider`. |
| `13fa60c` | Création interactive de classeurs. |

## Vérifications réalisées et points ouverts

- **Suite Python** — 164 tests réussis à la version de référence. Au dernier contrôle, les 20 configurations de Finances et les 4 configurations locales de test ont été acceptées sans avertissement.
- **Rangement sur copies** — En local, 5 PDF sur 7 ont été rangés. Les 2 autres sont restés intacts. Dans Docker avec pdfplumber, les 4 copies ont été rangées. Le deuxième passage, les collisions, les corrections sur place et l’intégrité du contenu ont été contrôlés.
- **Assistant** — Dans Docker, une configuration créée avec une facture fictive a reconnu une seconde facture dont la date d’émission avait changé.
- **À vérifier si pertinent** — La chaîne complète Docker → serveur HTTP → Apple Vision et les déplacements entre volumes physiques distincts restent à tester. Les deux documents non identifiés lors du dernier essai de rangement méritent un examen des motifs. Le nommage proposé par l’assistant reste limité au titre fixe suivi de la date.
