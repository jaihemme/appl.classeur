#!/usr/bin/env python3
"""Chargement des classeurs et identification des documents."""

import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
CLASSEUR_CONFIG_FILE = "-classeur.json"


Signaler = Callable[[int, str], None]


def _objet_sans_doublons(paires: list[tuple[str, object]]) -> dict:
    """Vérifier chaque objet JSON avant que le décodeur écrase une clé répétée."""
    objet = {}
    for cle, valeur in paires:
        if cle in objet:
            raise ValueError(f"clé dupliquée « {cle} »")
        objet[cle] = valeur
    return objet


def _verifier_motif(motif: str, champ: str, *, capture: bool = False) -> None:
    if not isinstance(motif, str) or not motif.strip():
        raise ValueError(f"{champ} doit être une expression non vide")
    try:
        expression = re.compile(motif, 0 if capture else re.IGNORECASE)
    except (re.error, OverflowError, RecursionError) as erreur:
        raise ValueError(f"{champ} — expression invalide ({erreur})") from erreur
    if capture and not expression.groups:
        raise ValueError(f"{champ} doit contenir un groupe de capture")


@dataclass
class ClasseurConfig:
    """Règles d'identification, d'extraction et de nommage d'un classeur."""

    description: str = "pas de description"
    identification: list[str] = field(default_factory=list)
    patterns: dict[str, str] = field(default_factory=dict)
    transform: Optional[dict[str, str]] = field(default_factory=dict)
    nom_fichier: list[list[str | int]] = field(default_factory=list)
    extracteur: Optional[str] = None
    texte_fixe: dict[str, str] = field(default_factory=dict)

    def __getitem__(self, key):
        if key not in self.__dataclass_fields__:
            raise KeyError(key)
        return getattr(self, key)

    @classmethod
    def from_dict(cls, data: dict) -> "ClasseurConfig":
        """Ignorer les anciennes clés comme pages et garder les valeurs par défaut."""
        if not isinstance(data, dict):
            raise ValueError("La configuration doit être un objet JSON")
        return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data})

    def valider(self) -> None:
        """Vérifier la structure et les références sans lire de document."""
        if not isinstance(self.description, str):
            raise ValueError("description doit être une chaîne")
        if self.extracteur not in (None, "mac", "simple", "tolerant"):
            raise ValueError("extracteur doit valoir mac, simple ou tolerant")
        if not isinstance(self.identification, list):
            raise ValueError("identification doit être une liste")
        for i, motif in enumerate(self.identification):
            _verifier_motif(motif, f"identification[{i}]")

        for champ in ("patterns", "texte_fixe", "transform"):
            valeurs = self[champ]
            if champ == "transform" and valeurs is None:
                continue
            if not isinstance(valeurs, dict):
                raise ValueError(f"{champ} doit être un objet JSON")
            for cle, valeur in valeurs.items():
                if not cle or not isinstance(valeur, str):
                    raise ValueError(f"{champ}.{cle} doit associer une clé non vide à une chaîne")
                if champ == "patterns":
                    _verifier_motif(valeur, f"patterns.{cle}", capture=True)

        if not isinstance(self.nom_fichier, list):
            raise ValueError("nom_fichier doit être une liste")
        for i, element in enumerate(self.nom_fichier):
            champ = f"nom_fichier[{i}]"
            if not isinstance(element, list) or len(element) != 2:
                raise ValueError(f"{champ} doit contenir une source et une clé")
            source, cle = element
            if source == "identification":
                if type(cle) is not int or not 0 <= cle < len(self.identification):
                    raise ValueError(f"{champ} — indice identification invalide ({cle!r})")
            elif source == "values":
                if not isinstance(cle, str) or cle.removesuffix("?") not in self.patterns:
                    raise ValueError(f"{champ} — référence absente de patterns ({cle!r})")
            elif source == "texte_fixe":
                if not isinstance(cle, str) or not self.texte_fixe.get(cle, "").strip():
                    raise ValueError(f"{champ} — texte_fixe absent ou vide ({cle!r})")
            else:
                raise ValueError(f"{champ} — source inconnue ({source!r})")


@dataclass
class Classeur:
    """Dossier de destination associé à un fichier -classeur.json."""

    path: Path
    config: ClasseurConfig = field(default_factory=ClasseurConfig)

    @classmethod
    def from_directory(cls, directory: str, signaler: Signaler = logger.log) -> Optional["Classeur"]:
        dossier = Path(directory).resolve()
        fichier = dossier / CLASSEUR_CONFIG_FILE
        if not fichier.is_file():
            return None
        try:
            data = json.loads(fichier.read_text(encoding="utf-8"), object_pairs_hook=_objet_sans_doublons)
            config = ClasseurConfig.from_dict(data)
            for cle in sorted(data.keys() - config.__dataclass_fields__.keys() - {"commentaires"}):
                raison = "clé obsolète" if cle == "pages" else "clé inconnue"
                signaler(logging.WARNING, f"{fichier} — {raison} « {cle} » ignorée")
            config.valider()
        except (OSError, ValueError, RecursionError) as erreur:
            signaler(logging.ERROR, f"{fichier} — classeur écarté — {erreur}")
            return None

        # Une configuration partielle reste utilisable pour tester l'identification.
        if not config.identification:
            signaler(logging.WARNING, f"{fichier} — identification vide, aucun document identifiable")
        manquants = []
        if not config.nom_fichier:
            manquants.append("nom_fichier")
        if "timestamp" not in config.patterns:
            manquants.append("patterns.timestamp")
        if manquants:
            signaler(logging.WARNING, f"{fichier} — rangement impossible sans {', '.join(manquants)}")
        return cls(dossier, config)

    @classmethod
    def find_classeurs(cls, base_dir: str, signaler: Signaler = logger.log) -> list["Classeur"]:
        """Visiter la base puis ses sous-dossiers par ordre alphabétique."""
        base = Path(base_dir).resolve()
        if not base.is_dir():
            signaler(logging.WARNING, f"dossier de base introuvable {base}")
            return []

        def erreur_parcours(erreur: OSError) -> None:
            raise erreur

        classeurs = []
        for root, dirs, files in os.walk(base, onerror=erreur_parcours):
            dirs.sort()
            if CLASSEUR_CONFIG_FILE in files:
                classeur = cls.from_directory(root, signaler)
                if classeur:
                    classeurs.append(classeur)
        return classeurs

    def get_config_path(self) -> Path:
        return self.path / CLASSEUR_CONFIG_FILE

    def get_description(self) -> str:
        return self.config.description

    def get_identification(self) -> list[str]:
        return self.config.identification or []

    def get_patterns(self) -> dict[str, str]:
        return self.config.patterns or {}

    def get_config(self) -> ClasseurConfig:
        return self.config

    def get_transform(self) -> dict[str, str]:
        return self.config.transform or {}

    def get_nom_fichier(self) -> list[list[str | int]]:
        return self.config.nom_fichier

    def can_identify_document(self, texte: str) -> bool:
        """Exiger au moins un motif et une correspondance pour chaque motif."""
        motifs = self.get_identification()
        for motif in motifs:
            try:
                if not re.search(motif, texte, re.IGNORECASE):
                    logger.debug("motif absent dans %s — %r", self.path, motif)
                    return False
            except (re.error, TypeError) as erreur:
                logger.error("motif invalide dans %s — %s", self.path, erreur)
                return False
        return bool(motifs)

    def __str__(self) -> str:
        return f"Classeur({self.path.name}: {self.get_description()})"
