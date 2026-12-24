#!/usr/bin/env python3
"""Module représentant un document PDF à classifier."""

import json
import logging
import os
import re
import shutil
import subprocess
import unicodedata
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from classeur import Classeur

logger = logging.getLogger(__name__)

# Les abréviations de %b varient entre macOS et Linux, même en fr_CH.UTF-8.
MOIS_FR = {
    nom: numero
    for numero, variantes in enumerate((
        ("janvier", "janv"), ("février", "févr", "fevr", "fév", "fevrier"),
        ("mars",), ("avril", "avr"), ("mai",), ("juin",), ("juillet", "juil", "juill"),
        ("août", "aout"), ("septembre", "sept"), ("octobre", "oct"),
        ("novembre", "nov"), ("décembre", "déc", "dec", "decembre"),
    ), start=1)
    for nom in variantes
}

MAX_PAGES = 3
MODE: int = 0o100400  # 'r--------'
SWIFTOCR = os.environ.get("SWIFTOCR", "~/.local/bin/swiftocr")
SOURCE = os.environ.get("SOURCE", "/source")

def is_running_in_docker():
    return Path('/.dockerenv').exists() or os.path.exists('/.dockerinit')

if is_running_in_docker():
    SWIFTOCR_URL = "http://host.docker.internal:8765/ocr"
else:
    SWIFTOCR_URL = "http://localhost:8765/ocr"

@dataclass
class Document:
    """Classe représentant un document PDF.

    Attributes:
        path: Chemin absolu vers le fichier PDF
        name: Nom du fichier (sans extension)
        extension: Extension du fichier
        pages: limite de pages, personnalisable pour le diagnostic
        mode: permissions du fichier
        classeur_ok: document placé dans le bon dossier (classeur)
        nom_fichier: Nom du fichier selon la consigne de la configuration
        nom_fichier_ok: le nom du fichier correspond à la consigne
    """
    path: Path
    name: Optional[str] = None
    extension: Optional[str] = None
    extracteur: Optional[str] = None
    pages: int = MAX_PAGES
    texte: Optional[str] = None
    pattern_values: Optional[dict[str, Optional[str]]] = None
    patterns_ok: bool = False
    nom_fichier: Optional[str] = None
    nom_fichier_ok: bool = False
    timestamp_fichier_ok: bool = False
    permission_fichier_ok: bool = False
    classeur_ok: bool = False

    extracteur_utilise: Optional[str] = field(default=None, init=False)
    _cache: dict[str, Optional[str]] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self):
        """Initialisation après la création de l'instance."""
        self.path = Path(self.path).resolve()
        if self.name is None:
            self.name = self.path.stem
        nfc = unicodedata.normalize('NFC', self.name or '')
        if nfc != self.name:
            logger.warning("le nom du fichier n'est pas au format unicode NFC")
        if self.extension is None:
            self.extension = self.path.suffix.lower()
        self._actualiser_stat()

    def _actualiser_stat(self):
        stat = self.path.stat()
        self.mtime = datetime.fromtimestamp(stat.st_mtime)
        self.mode = stat.st_mode

    @staticmethod
    def convertir_date(date_str: str) -> Optional[datetime]:
        # conversion de date en texte en date objet
        if not date_str:
            logger.error("il manque une valeur pour le traitement de la date")
            return None

        date_sub = " ".join(unicodedata.normalize("NFC", date_str).split())
        elements = date_sub.split(" ")
        if len(elements) in (3, 4):
            jour, nom_mois, annee, *heure = elements
            mois = MOIS_FR.get(nom_mois.casefold().removesuffix("."))
            if mois:
                date_sub = " ".join([f"{jour}.{mois}.{annee}", *heure])

        formats = ["%d.%m.%y", "%d.%m.%Y", "%d.%m.%Y %H:%M:%S", "%d %b %Y"]
        for fmt in formats:
            try:
                date_obj = datetime.strptime(date_sub, fmt)
                logger.debug(f"conversion date: {date_sub} -> {date_obj}")
                return date_obj
            except ValueError:
                continue

        logger.error(f"format de date non reconnu: {date_str}")
        return None

    @classmethod
    def from_path(cls, path: str) -> 'Document':
        """Crée un Document à partir d'un chemin.

        Args:
            path: Chemin vers le fichier PDF

        Returns:
            Instance de Document

        Raises:
            ValueError: Si le fichier n'existe pas ou n'est pas un PDF
        """
        path_obj = Path(path).resolve()

        if not path_obj.exists():
            raise ValueError(f"Le fichier n'existe pas: {path_obj}")

        if not path_obj.is_file():
            raise ValueError(f"Le chemin n'est pas un fichier: {path_obj}")

        if path_obj.suffix.lower() != '.pdf':
            raise ValueError(f"Le fichier n'est pas un PDF: {path_obj}")

        logger.debug(f"document créé: {path_obj}")
        return cls(path_obj)

    def extract_text(self, classeur: Optional[Classeur] = None) -> Optional[str]:
        """Sélectionne la méthode pour ce classeur sans changer le choix de la CLI."""
        self.texte = None
        self.extracteur_utilise = None
        if self.extension != '.pdf':
            logger.error("le fichier n'est pas un PDF")
            return None

        methode = self.extracteur or (classeur.config.extracteur if classeur else None) or "mac"
        if methode not in ("simple", "tolerant", "mac"):
            logger.warning("extracteur inconnu %s, utilisation de SwiftOCR", methode)
            methode = "mac"

        self.texte = self._extraire(methode)
        if not self.texte and methode != "mac":
            logger.info("aucun texte avec %s, essai avec SwiftOCR", methode)
            methode = "mac"
            self.texte = self._extraire(methode)
        self.extracteur_utilise = methode
        return self.texte

    @property
    def texte_disponible(self) -> bool:
        """Au moins une méthode a produit du texte pour ce document."""
        return any(self._cache.values())

    def _extraire(self, methode: str) -> Optional[str]:
        """Mémorise aussi les essais sans texte pour éviter de les répéter."""
        if methode not in self._cache:
            logger.debug("extraction avec %s (maximum %s pages)", methode, self.pages)
            brut = self.extract_text_swift() if methode == "mac" else self.extract_text_pdf(methode)
            texte = " ".join((brut or "").split()).replace("’", "'")
            self._cache[methode] = unicodedata.normalize("NFC", texte) or None
        return self._cache[methode]

    def extract_text_pdf(self, methode: str) -> Optional[str]:
        """Extrait le texte du PDF en mode simple ou tolerant avec pdfplumber.
        Le classement examine au maximum les trois premières pages.

        Returns:
            Texte extrait du PDF, ou None en cas d'erreur
        """
        try:
            import pdfplumber
            with pdfplumber.open(self.path) as pdf:
                texte_extrait = ''
                for page in pdf.pages[:self.pages]:
                    if methode == "simple":
                        texte_extrait += page.extract_text_simple()
                    else:
                        texte_extrait += page.extract_text(
                            x_tolerance=4,  # tolérance horizontale pour grouper les caractères
                            y_tolerance=1,  # tolérance verticale
                            layout=True
                        )
                if texte_extrait == '':
                    return None

            return texte_extrait

        except ImportError:
            raise ImportError("Le module pdfplumber n'est pas installé")
        except Exception as e:
            logger.error(f"erreur lors de l'extraction du texte: {e}")
            return None

    def extract_text_swift(self) -> Optional[str]:
        """Utiliser le binaire local ou transmettre le chemin relatif au serveur OCR."""
        programme = Path(SWIFTOCR).expanduser()
        if programme.is_file():
            resultat = subprocess.run(
                [str(programme), str(self.path), "--lang", "fr-FR", "--pages", str(self.pages)],
                capture_output=True, text=True,
            )
            if resultat.returncode:
                logger.error("échec de SwiftOCR — %s", resultat.stderr)
                return None
            return resultat.stdout

        source = Path(SOURCE).expanduser().resolve()
        if not self.path.is_relative_to(source):
            logger.error("SwiftOCR introuvable et fichier hors du dossier SOURCE %s", source)
            return None

        donnees = {"file": str(self.path.relative_to(source)), "lang": "fr-FR", "pages": str(self.pages)}
        requete = urllib.request.Request(
            SWIFTOCR_URL, data=json.dumps(donnees).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(requete) as reponse:
                if reponse.status != 200:
                    logger.error("réponse HTTP inattendue du serveur OCR — %s", reponse.status)
                    return None
                resultat = json.loads(reponse.read())
        except (OSError, ValueError) as erreur:
            logger.error("échec de la requête OCR — %s", erreur)
            return None
        if not isinstance(resultat, dict) or resultat.get("returncode") != 0:
            logger.error("échec du traitement par le serveur OCR")
            return None
        return resultat.get("stdout")

    def extract_pattern_values(self, classeur: Classeur) -> bool:
        """Un champ est facultatif uniquement si toutes ses références portent un ?."""
        facultatifs = set()
        obligatoires = set()
        for source, cle in classeur.get_nom_fichier():
            if source == "values":
                if cle.endswith("?"):
                    facultatifs.add(cle[:-1])
                else:
                    obligatoires.add(cle)

        self.pattern_values = {}
        self.patterns_ok = False
        for cle, motif in classeur.get_patterns().items():
            expression = re.compile(motif)
            if not expression.groups:
                raise ValueError(f"Le motif '{cle}' doit contenir un groupe de capture")
            match = expression.search(self.texte or "")
            valeur = match.group(1) if match else None
            self.pattern_values[cle] = valeur if valeur and valeur.strip() else None

        facultatifs.discard("timestamp")
        obligatoires.update(self.pattern_values.keys() - facultatifs)
        manquants = sorted(cle for cle in obligatoires if not self.pattern_values.get(cle))
        if manquants:
            logger.error("Champs obligatoires absents : %s", ", ".join(manquants))
        self.patterns_ok = not manquants
        return self.patterns_ok

    def check_nom_fichier(self, classeur: Classeur) -> Optional[str]:
        """Assemble les éléments présents avant de transformer le nom complet."""
        if self.pattern_values is None:
            return None

        parties = []
        for source, cle in classeur.get_nom_fichier():
            if source == "values":
                partie = self.pattern_values.get(cle.removesuffix("?"))
                if not partie and cle.endswith("?"):
                    continue
            elif source == "texte_fixe":
                textes = classeur.config.texte_fixe
                partie = textes.get(cle) if isinstance(textes, dict) else None
                if not isinstance(partie, str) or not partie.strip():
                    raise ValueError(f"Valeur manquante ou invalide pour texte_fixe.{cle}")
            else:
                partie = classeur.get_config()[source][cle]
            if not partie:
                return None
            parties.append(partie)

        nom = " ".join(parties)
        if not nom:
            return None
        for avant, apres in classeur.get_transform().items():
            nom = nom.replace(avant, apres)

        nom = re.sub(r'[<>:"/\\|?*]', '_', nom)[:100].strip()
        return unicodedata.normalize("NFC", nom + ".pdf") if nom else None

    def check_classeur(self, classeur) -> bool:
        self.classeur_ok = (self.path.parent == classeur.path)
        return self.classeur_ok

    def check_timestamp(self) -> bool:
        date = (self.pattern_values or {}).get("timestamp")
        self.timestamp_fichier_ok = bool(date and self.mtime == self.convertir_date(date))
        return self.timestamp_fichier_ok

    def check_permissions(self) -> bool:
        self.permission_fichier_ok = self.mode == MODE
        return self.permission_fichier_ok

    def _nom_conforme(self, classeur: Classeur) -> bool:
        if not self.nom_fichier:
            return False
        nom = unicodedata.normalize("NFC", self.path.name)
        if nom == self.nom_fichier:
            return True
        # Un suffixe de collision reste valable tant que le nom initial est occupé.
        base = Path(self.nom_fichier).stem
        return (
            self.classeur_ok
            and re.fullmatch(re.escape(base) + r" \(([2-9]|[1-9]\d+)\)\.pdf", nom) is not None
            and (classeur.path / self.nom_fichier).exists()
        )

    def classement(self, classeur: Classeur) -> bool:
        self.nom_fichier = None
        if self.extract_pattern_values(classeur):
            self.nom_fichier = self.check_nom_fichier(classeur)
        return self._verifier_classement(classeur)

    def _verifier_classement(self, classeur: Classeur) -> bool:
        self._actualiser_stat()
        self.check_classeur(classeur)
        self.nom_fichier_ok = self._nom_conforme(classeur)
        self.check_timestamp()
        self.check_permissions()
        return (self.classeur_ok and self.nom_fichier_ok
                and self.timestamp_fichier_ok and self.permission_fichier_ok)

    @staticmethod
    def _appliquer_metadonnees(chemin: Path, date: datetime):
        stat = chemin.stat()
        cible = int(date.timestamp()) * 1_000_000_000
        if stat.st_mtime_ns != cible:
            os.utime(chemin, ns=(stat.st_atime_ns, cible))
        if stat.st_mode != MODE:
            chemin.chmod(0o400)
        resultat = chemin.stat()
        if resultat.st_mtime_ns != cible or resultat.st_mode != MODE:
            raise OSError("Date ou permissions non appliquées")

    def _corriger_sur_place(self, date: datetime):
        avant = self.path.stat()
        try:
            self._appliquer_metadonnees(self.path, date)
        except OSError:
            apres = self.path.stat()
            if apres.st_mtime_ns != avant.st_mtime_ns:
                os.utime(self.path, ns=(avant.st_atime_ns, avant.st_mtime_ns))
            if apres.st_mode != avant.st_mode:
                self.path.chmod(avant.st_mode & 0o7777)
            raise

    def _deplacer(self, cible: Path, date: datetime) -> Path:
        """Créer exclusivement la destination, y compris entre volumes distincts."""
        initial = self.path.stat()
        destination = cible
        numero = 1
        while True:
            try:
                fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                break
            except FileExistsError:
                numero += 1
                destination = cible.with_name(f"{cible.stem} ({numero}).pdf")

        try:
            with os.fdopen(fd, "wb") as sortie, self.path.open("rb") as source:
                shutil.copyfileobj(source, sortie)
                sortie.flush()
                os.fsync(sortie.fileno())
            if destination.stat().st_size != initial.st_size:
                raise OSError("Copie incomplète")
            shutil.copystat(self.path, destination)
            self._appliquer_metadonnees(destination, date)
            actuel = self.path.stat()
            if (not os.path.samestat(initial, actuel) or actuel.st_size != initial.st_size
                    or actuel.st_mtime_ns != initial.st_mtime_ns):
                raise OSError("Le fichier source a changé pendant la copie")
        except BaseException:
            destination.unlink(missing_ok=True)
            raise

        # Une interruption après la suppression de la source doit laisser la copie intacte.
        try:
            self.path.unlink()
        except OSError:
            if self.path.exists():
                destination.unlink(missing_ok=True)
            raise
        return destination

    def ranger(self, classeur: Classeur) -> bool:
        """Valider avant écriture et conserver la source en cas d'échec de copie."""
        nom = self.nom_fichier
        date = self.convertir_date((self.pattern_values or {}).get("timestamp"))
        if (not date or not nom or Path(nom).name != nom
                or not nom.endswith(".pdf") or not nom[:-4].strip()
                or not classeur.path.is_dir()):
            return False

        if self._verifier_classement(classeur):
            return True
        if self.classeur_ok and self.nom_fichier_ok:
            self._corriger_sur_place(date)
        else:
            self.path = self._deplacer(classeur.path / nom, date)
            self.name = self.path.stem
            self.extension = self.path.suffix

        if not self._verifier_classement(classeur):
            return False
        try:
            os.utime(classeur.get_config_path())
        except OSError as erreur:
            logger.warning("Impossible d’actualiser la date du classeur : %s", erreur)
        return True

    def __str__(self) -> str:
        return f"Document({self.name}{self.extension})"

    def __repr__(self) -> str:
        return f"Document(path='{self.path}', name='{self.name}', extension='{self.extension}')"
