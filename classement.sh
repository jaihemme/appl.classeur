#!/usr/bin/env bash
# Contrôle les PDF avec Docker et démarre le serveur OCR local sur macOS.
# SOURCE_DIR et BASE_DIR indiquent les dossiers à monter. Ajouter --ranger pour écrire.
set -euo pipefail
cd "$(dirname "$0")"

IMAGE="${IMAGE:-appl.classeur}"
SOURCE_DIR="${SOURCE_DIR:-$HOME/Desktop/A_classer}"
BASE_DIR="${BASE_DIR:-$HOME/iCloud/Finances/}"

validation=false
creation=false
for argument in "$@"; do
    if [[ "$argument" == "--valider" ]]; then
        validation=true
    elif [[ "$argument" == "--nouveau-classeur" || "$argument" == --nouveau-classeur=* ]]; then
        creation=true
    fi
done

if [[ "$validation" == false && ! -d "$SOURCE_DIR" ]]; then
    echo "❌ Le dossier source n'existe pas: $SOURCE_DIR" >&2
    exit 1
fi
if [ ! -d "$BASE_DIR" ]; then
    echo "❌ Le dossier base n'existe pas: $BASE_DIR" >&2
    exit 1
fi

echo "🏗️  Construction de l'image $IMAGE..."
orb start docker  # lance docker au cas où
docker build -t "$IMAGE" .

if [[ "$validation" == true ]]; then
    exec docker run --rm --network none -v "$BASE_DIR:/base:ro" "$IMAGE" --base /base "$@"
fi

echo "ℹ️ liste des documents à classer:"
ls -l "$SOURCE_DIR"
which python || source venv/bin/activate || echo "❌ pas d'environnement python"

# lance le serveur swiftocr
nc -4zv localhost 8765 && pkill -f swiftocr_server.py && echo "⚠️ ancien processus swiftocr_server.py stoppé"
SOURCE="$SOURCE_DIR" SWIFTOCR="${SWIFTOCR:-$PWD/swiftocr}" python swiftocr_server.py &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
echo "👻 swiftocr_server.py lancé ($pid)"

echo "🐳 $IMAGE: source=$SOURCE_DIR base=$BASE_DIR"
# Tous les arguments sont transmis à classement.py
options=(--rm -v "$SOURCE_DIR:/source")
if [[ "$creation" == true ]]; then
    options=(--rm -i -v "$SOURCE_DIR:/source:ro")
    if [[ -t 0 && -t 1 ]]; then
        options+=(-t)
    fi
fi
docker run "${options[@]}" \
    --add-host=host.docker.internal:host-gateway \
    -v "$BASE_DIR:/base" \
    "$IMAGE" \
     /source --base /base -l warn "$@"
