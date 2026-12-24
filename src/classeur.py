#!/usr/bin/env python3
"""Chargement des classeurs et identification des documents."""

import json
import logging
import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
CLASSEUR_CONFIG_FILE = "-classeur.json"


@dataclass
class ClasseurConfig:
    """Règles d'identification, d'extraction et de nommage d'un classeur."""

    description: str = "pas de description"
    identification: list[str] = field(default_factory=list)
    patterns: dict[str, str] = field(default_factory=dict)
    transform: Optional[dict[str, str]] = field(default_factory=dict)
    nom_fichier: list[list[str | int]] = field(default_factory=list)
    extracteur: Optional[str] = None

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


@dataclass
class Classeur:
    """Dossier de destination associé à un fichier -classeur.json."""

    path: Path
    config: ClasseurConfig = field(default_factory=ClasseurConfig)

    @classmethod
    def from_directory(cls, directory: str) -> Optional["Classeur"]:
        dossier = Path(directory).resolve()
        fichier = dossier / CLASSEUR_CONFIG_FILE
        if not fichier.is_file():
            return None
        try:
            data = json.loads(fichier.read_text(encoding="utf-8"))
            return cls(dossier, ClasseurConfig.from_dict(data))
        except (OSError, ValueError) as erreur:
            logger.error("lecture impossible de %s — %s", fichier, erreur)
            return None

    @classmethod
    def find_classeurs(cls, base_dir: str) -> list["Classeur"]:
        """Visiter la base puis ses sous-dossiers par ordre alphabétique."""
        base = Path(base_dir).resolve()
        if not base.is_dir():
            logger.warning("dossier de base introuvable %s", base)
            return []

        classeurs = []
        for root, dirs, files in os.walk(base):
            dirs.sort()
            if CLASSEUR_CONFIG_FILE in files:
                classeur = cls.from_directory(root)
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
