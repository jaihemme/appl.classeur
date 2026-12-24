"""Tests de la CLI avec des documents fictifs et un OCR simulé."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from classement import classement, trouver_fichiers_pdf
from document import Document
from extraire_text import extraire_texte


@pytest.fixture
def lot(tmp_path, monkeypatch):
    monkeypatch.setattr("classement.initialise_logging", lambda niveau: None)
    source = tmp_path / "in"
    base = tmp_path / "base"
    source.mkdir()
    base.mkdir()
    (source / "a.pDf").write_bytes(b"%PDF-test")
    config = {
        "identification": ["Facture"],
        "patterns": {"timestamp": r"(\d+\.\d+\.\d+)"},
        "nom_fichier": [["identification", 0]],
    }
    (base / "-classeur.json").write_text(json.dumps(config))
    return source, base


def lancer(lot, *options):
    source, base = lot
    return CliRunner().invoke(classement, [str(source), "--base", str(base), *options])


@pytest.mark.parametrize("options", [[], ["-t"], ["--texte"]])
def test_controle_et_texte(lot, options):
    source, base = lot
    fichier = source / "a.pDf"
    avant = fichier.stat()
    with patch.object(Document, "extract_text_swift", return_value="Facture confidentielle 01.02.2025"):
        resultat = lancer(lot, *options)
    assert resultat.exit_code == 0, resultat.output
    assert ("confidentielle" in resultat.output) == bool(options)
    assert "à corriger 1" in resultat.output
    assert fichier.stat().st_mtime_ns == avant.st_mtime_ns
    assert fichier.stat().st_mode == avant.st_mode
    assert not list(base.glob("*.pdf"))


def test_recursion_explicite(lot):
    source, _ = lot
    dossier = source / "archives"
    dossier.mkdir()
    (dossier / "b.PDF").touch()
    (dossier / "c.pdf").touch()
    (source / "lien.pdf").symlink_to(dossier / "c.pdf")
    assert trouver_fichiers_pdf(str(source)) == [source / "a.pDf"]
    with patch.object(Document, "extract_text_swift", return_value="Facture 01.02.2025"):
        resultat = lancer(lot, "--recursif")
    assert resultat.exit_code == 0
    assert "3 PDF" in resultat.output
    assert "à corriger 3" in resultat.output


def test_lot_mixte_continue_apres_erreur(lot):
    source, base = lot
    for nom in ["b.PDF", "c.pdf", "d.Pdf"]:
        (source / nom).touch()
    essais = [OSError("lecture impossible"), None, "Autre", "Facture 01.02.2025"]
    with patch.object(Document, "extract_text_swift", side_effect=essais):
        resultat = lancer(lot, "--ranger")
    assert resultat.exit_code == 1
    assert "lecture impossible" in resultat.output
    assert "Aucun texte extrait" in resultat.output
    assert "rangés 1 · non identifiés 1 · erreurs 2" in resultat.output
    assert (base / "Facture.pdf").exists()
    assert sorted(p.name for p in source.iterdir()) == ["a.pDf", "b.PDF", "c.pdf"]


def test_non_identifie_et_texte_unique(lot):
    _, base = lot
    autre = base / "autre"
    autre.mkdir()
    (autre / "-classeur.json").write_text('{"identification":["Quittance"]}')
    with patch.object(Document, "extract_text_swift", return_value="Inconnu") as ocr:
        resultat = lancer(lot, "--texte")
    assert resultat.exit_code == 1
    assert resultat.output.count("Inconnu") == 1
    assert "non identifiés 1 · erreurs 0" in resultat.output
    ocr.assert_called_once_with()


def test_date_invalide(lot):
    with patch.object(Document, "extract_text_swift", return_value="Facture 31.02.2025"):
        resultat = lancer(lot)
    assert resultat.exit_code == 1
    assert "date extraite est invalide" in resultat.output


def test_options_invalides(lot):
    fichier = str(lot[0] / "a.pDf")
    assert lancer(lot, "--base", fichier).exit_code == 2
    assert CliRunner().invoke(extraire_texte, [fichier, "-p", "0"]).exit_code == 2


def test_diagnostic_vide(lot):
    with patch.object(Document, "extract_text_swift", return_value=None):
        resultat = CliRunner().invoke(extraire_texte, [str(lot[0] / "a.pDf")])
    assert resultat.exit_code == 1
    assert "Aucun texte extrait" in resultat.output


def test_journalisation_reactivable_sans_doublons(capsys):
    import logging
    from logging_config import setup_logging_from_cli

    journal = logging.getLogger("test_classeur_cli")
    for niveau in ("none", "info", "info"):
        setup_logging_from_cli(niveau, (journal.name,))
        journal.info("essai")
    sortie = capsys.readouterr()
    assert sortie.out == ""
    assert sortie.err.count("essai") == 2


def test_diagnostic_refuse_non_pdf(tmp_path):
    fichier = tmp_path / "exemple.txt"
    fichier.touch()
    resultat = CliRunner().invoke(extraire_texte, [str(fichier)])
    assert resultat.exit_code == 2
