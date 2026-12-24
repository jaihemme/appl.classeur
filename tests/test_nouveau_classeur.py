"""Création interactive en environnement temporaire."""

import json
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from classement import classement
from classeur import CLASSEUR_CONFIG_FILE, Classeur
from document import Document


@pytest.fixture
def exemple(tmp_path, monkeypatch):
    base = tmp_path / "base"
    base.mkdir()
    pdf = tmp_path / "source.pdf"
    pdf.write_bytes(b"%PDF-test")
    monkeypatch.setattr("classement.initialise_logging", lambda log: None)
    monkeypatch.setattr(Document, "extract_text_pdf", lambda self, mode:
                        "ACME (SA) Facture Échéance 15.01.2027 Émission 30 nov. 2026")
    return pdf, base


def lancer(exemple, saisie, *options, dossier="Factures/ACME"):
    pdf, base = exemple
    return CliRunner().invoke(classement, [
        str(pdf), "--base", str(base), "--nouveau-classeur", dossier, *options
    ], input=saisie)


REPONSES = "n\nFacture ACME\n\nACME (SA)\nFacture\n\n2\nÉmission\n"


def test_creation_et_reutilisation(exemple):
    pdf, base = exemple
    avant = pdf.stat()
    resultat = lancer(exemple, REPONSES + "y\n")
    assert resultat.exit_code == 0, resultat.output
    assert "Facture ACME 30 nov. 2026.pdf" in resultat.output
    assert pdf.read_bytes() == b"%PDF-test"
    assert pdf.stat().st_mtime_ns == avant.st_mtime_ns
    assert pdf.stat().st_mode == avant.st_mode
    classeur, = Classeur.find_classeurs(str(base))
    assert classeur.config.extracteur == "simple"
    assert classeur.path == base / "Factures" / "ACME"
    assert not classeur.can_identify_document("ACME SA Facture")
    doc = Document(pdf, texte="ACME (SA) Facture Échéance 29.03.2027 Émission 25.02.2027")
    assert classeur.can_identify_document(doc.texte)
    doc.classement(classeur)
    assert doc.nom_fichier == "Facture ACME 25.02.2027.pdf"


def test_annulation(exemple):
    resultat = lancer(exemple, REPONSES + "n\n")
    assert resultat.exit_code == 0, resultat.output
    assert not list(exemple[1].iterdir())


def test_pas_ecrasement(exemple):
    fichier = exemple[1] / CLASSEUR_CONFIG_FILE
    fichier.write_text("{}")
    resultat = lancer(exemple, "", dossier=".")
    assert resultat.exit_code == 1
    assert "existe déjà" in resultat.output
    assert fichier.read_text() == "{}"


@pytest.mark.parametrize("option", ["--valider", "--ranger"])
def test_modes_exclusifs(exemple, option):
    assert lancer(exemple, "", option).exit_code == 2


def test_hors_base(exemple):
    assert lancer(exemple, "", dossier="../ailleurs").exit_code == 2
    assert not (exemple[1].parent / "ailleurs").exists()


def test_sans_texte(exemple, monkeypatch):
    monkeypatch.setattr(Document, "extract_text_swift", lambda self: None)
    assert lancer(exemple, "", "-e", "mac").exit_code == 1
    assert not list(exemple[1].iterdir())


def test_choix_pdf_et_repli_ocr(exemple, monkeypatch):
    pdf, base = exemple
    source = pdf.parent / "entree"
    source.mkdir()
    (source / "a.pdf").touch()
    (source / "b.pdf").touch()
    monkeypatch.setattr(Document, "extract_text_pdf", lambda self, mode: None)
    monkeypatch.setattr(Document, "extract_text_swift", lambda self: f"Facture {self.name} 01.02.2027")
    resultat = lancer((source, base), "2\n\n\nFacture b\n\n\n\ny\n", "--texte")
    assert resultat.exit_code == 0, resultat.output
    data = json.loads((base / "Factures/ACME" / CLASSEUR_CONFIG_FILE).read_text())
    assert data["extracteur"] == "mac"
    assert data["identification"] == ["Facture b"]
