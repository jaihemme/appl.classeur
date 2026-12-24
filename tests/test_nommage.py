"""Identification et construction du nom à partir de données fictives."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from classement import classement, identifier_document
from classeur import Classeur, ClasseurConfig
from document import Document


@pytest.fixture
def cas(tmp_path):
    fichier = tmp_path / "exemple.pdf"
    fichier.touch()
    config = ClasseurConfig.from_dict({
        "identification": ["Facture"],
        "patterns": {"reference": r"REF (\w+)", "timestamp": r"(01\.02\.2025)"},
        "nom_fichier": [["identification", 0], ["values", "reference?"], ["values", "timestamp"]],
        "transform": {"AB": "Auto"},
    })
    return Document(fichier, texte="Facture 01.02.2025"), Classeur(tmp_path, config)


@pytest.mark.parametrize("suffixe,nom", [
    ("", "Facture 01.02.2025.pdf"),
    (" REF AB", "Facture Auto 01.02.2025.pdf"),
])
def test_reference_facultative(cas, suffixe, nom):
    doc, classeur = cas
    doc.texte += suffixe
    doc.classement(classeur)
    assert doc.patterns_ok
    assert doc.nom_fichier == nom


@pytest.mark.parametrize("motif", [r"Facture( X)?", r"Facture( *)"])
def test_capture_vide(cas, motif):
    doc, classeur = cas
    classeur.config.patterns["reference"] = motif
    doc.classement(classeur)
    assert doc.nom_fichier == "Facture 01.02.2025.pdf"


def test_champ_obligatoire_prioritaire(cas):
    doc, classeur = cas
    doc.classement(classeur)
    assert doc.nom_fichier
    classeur.config.nom_fichier.append(["values", "reference"])
    doc.classement(classeur)
    assert not doc.patterns_ok
    assert doc.nom_fichier is None


def test_motif_sans_capture(cas):
    doc, classeur = cas
    classeur.config.patterns["reference"] = "REF"
    with pytest.raises(ValueError, match="reference"):
        doc.extract_pattern_values(classeur)


def test_identification_invalide_puis_valide(cas):
    doc, classeur = cas
    invalide = Classeur(classeur.path, ClasseurConfig.from_dict({"identification": ["("]}))
    with patch.object(doc, "extract_text", return_value=doc.texte):
        assert identifier_document(doc, [invalide, classeur]) is classeur


def test_pas_de_rangement_si_champ_manquant(cas):
    doc, classeur = cas
    classeur.config.patterns["numero"] = r"Numéro (\d+)"
    classeur.get_config_path().write_text(json.dumps(vars(classeur.config)))
    with patch.object(Document, "extract_text_swift", return_value=doc.texte), \
            patch.object(Document, "ranger") as ranger, patch("classement.initialise_logging"):
        resultat = CliRunner().invoke(classement, [
            str(doc.path), "--base", str(classeur.path), "--ranger",
        ])
    assert resultat.exit_code == 1, resultat.output
    assert "Rangement impossible" in resultat.output
    ranger.assert_not_called()


def test_texte_fixe_depuis_json(cas):
    doc, classeur = cas
    classeur.get_config_path().write_text(json.dumps({
        "texte_fixe": {"text1": "Impôt"},
        "patterns": {"annee": r"Total payable au \d{2}\.\d{2}\.(\d{4})", "titre": "(AUTO)"},
        "nom_fichier": [["texte_fixe", "text1"], ["values", "annee"], ["values", "titre"]],
    }), encoding="utf-8")
    doc.texte = "AUTO Total payable au 31.01.2027"
    doc.classement(Classeur.from_directory(str(classeur.path)))
    assert doc.nom_fichier == "Impôt 2027 AUTO.pdf"


def test_texte_fixe_absent(cas):
    doc, classeur = cas
    classeur.config.nom_fichier.insert(0, ["texte_fixe", "text1"])
    with pytest.raises(ValueError, match="texte_fixe.*text1"):
        doc.classement(classeur)
    assert doc.nom_fichier is None
