"""Validation des fichiers JSON avant toute extraction de texte."""

import json
import logging
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from classement import classement
from classeur import CLASSEUR_CONFIG_FILE, Classeur
from document import Document


@pytest.fixture
def config():
    return {
        "identification": ["Facture"],
        "patterns": {"timestamp": r"(01\.02\.2025)", "ref": r"Réf (\d+)"},
        "texte_fixe": {"titre": "Test"},
        "nom_fichier": [["identification", 0], ["texte_fixe", "titre"], ["values", "ref?"]],
        "transform": {"Test": ""},
        "commentaires": ["Note 1", "Note 2"],
    }


def charger(dossier, contenu):
    fichier = dossier / CLASSEUR_CONFIG_FILE
    fichier.write_text(contenu, encoding="utf-8")
    diagnostics = []
    classeur = Classeur.from_directory(str(dossier), lambda niveau, msg: diagnostics.append((niveau, msg)))
    assert fichier.read_text(encoding="utf-8") == contenu
    return classeur, diagnostics


def test_configuration_complete(tmp_path, config):
    classeur, diagnostics = charger(tmp_path, json.dumps(config))
    assert classeur is not None
    assert diagnostics == []


@pytest.mark.parametrize("cle,valeur", [("pages", 1), ("images", False), ("extractuer", "mac")])
def test_cle_ignoree_signalee(tmp_path, config, cle, valeur):
    config[cle] = valeur
    classeur, diagnostics = charger(tmp_path, json.dumps(config))
    assert classeur is not None
    assert len(diagnostics) == 1
    niveau, message = diagnostics[0]
    assert niveau == logging.WARNING
    assert cle in message


@pytest.mark.parametrize("contenu,detail", [
    ('{"commentaires":"A","commentaires":"B"}', "commentaires"),
    ('{"patterns":{"ref":"(A)","ref":"(B)"}}', "ref"),
    ('{"identification":', "line 1"),
    ("[]", "objet JSON"),
])
def test_json_invalide(tmp_path, contenu, detail):
    classeur, diagnostics = charger(tmp_path, contenu)
    assert classeur is None
    assert diagnostics[0][0] == logging.ERROR
    assert detail in diagnostics[0][1]


@pytest.mark.parametrize("cle,valeur,detail", [
    ("description", 42, "description"),
    ("extracteur", "inconnu", "extracteur"),
    ("identification", "Facture", "liste"),
    ("identification", ["("], "identification[0]"),
    ("identification", [None], "identification[0]"),
    ("patterns", [], "objet JSON"),
    ("patterns", {"ref": "("}, "patterns.ref"),
    ("patterns", {"ref": "(?:abc)"}, "groupe de capture"),
    ("transform", {"a": 1}, "transform.a"),
    ("texte_fixe", {"titre": " "}, "texte_fixe"),
    ("nom_fichier", [["values"]], "nom_fichier[0]"),
    ("nom_fichier", [["values", "ref_absente?"]], "patterns"),
    ("nom_fichier", [["values", "absente"]], "patterns"),
    ("nom_fichier", [["identification", 1]], "indice"),
    ("nom_fichier", [["identification", -1]], "indice"),
    ("nom_fichier", [["identification", False]], "indice"),
    ("nom_fichier", [["texte_fixe", "absent"]], "texte_fixe"),
    ("nom_fichier", [["inconnue", 0]], "source inconnue"),
])
def test_regle_invalide(tmp_path, config, cle, valeur, detail):
    config[cle] = valeur
    classeur, diagnostics = charger(tmp_path, json.dumps(config))
    assert classeur is None
    niveau, message = diagnostics[0]
    assert niveau == logging.ERROR
    assert str(tmp_path / CLASSEUR_CONFIG_FILE) in message
    assert detail in message


def test_configuration_partielle(tmp_path):
    classeur, diagnostics = charger(tmp_path, '{"identification":["Facture"]}')
    assert classeur.can_identify_document("Facture")
    assert diagnostics[0][0] == logging.WARNING
    assert "patterns.timestamp" in diagnostics[0][1]


def test_cli_continue_avec_les_autres_classeurs(tmp_path, config, monkeypatch):
    base = tmp_path / "base"
    valide = base / "valide"
    valide.mkdir(parents=True)
    (base / CLASSEUR_CONFIG_FILE).write_text('{"identification":["("]}')
    (valide / CLASSEUR_CONFIG_FILE).write_text(json.dumps(config))
    pdf = tmp_path / "test.pdf"
    pdf.touch()
    monkeypatch.setattr("classement.initialise_logging", lambda niveau: None)
    monkeypatch.setattr(Document, "extract_text_swift", lambda self: "Facture 01.02.2025")
    resultat = CliRunner().invoke(classement, [str(pdf), "--base", str(base)])
    assert resultat.exit_code == 1
    assert "identification[0]" in resultat.stderr
    assert "Configurations écartées — 1" in resultat.stderr
    assert "à corriger 1" in resultat.stdout


@pytest.mark.parametrize("mode", ["base", "courant", "positionnel"])
def test_valider_sans_source_pdf(tmp_path, config, monkeypatch, mode):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("classement.initialise_logging", lambda niveau: None)
    monkeypatch.setattr("classement.trouver_fichiers_pdf", lambda *args: pytest.fail("Recherche PDF"))
    sous_dossier = tmp_path / "Factures" / "OCN"
    sous_dossier.mkdir(parents=True)
    fichier = sous_dossier / CLASSEUR_CONFIG_FILE
    fichier.write_text(json.dumps(config))
    avant = fichier.stat().st_mtime_ns
    options = {"base": ["--base", str(tmp_path)], "courant": [], "positionnel": [str(tmp_path)]}
    resultat = CliRunner().invoke(classement, ["--valider", *options[mode]])
    assert resultat.exit_code == 0, resultat.output
    assert "Factures/OCN/-classeur.json" in resultat.stdout
    assert "valides 1 · avertissements 0 · erreurs 0" in resultat.stdout
    assert fichier.stat().st_mtime_ns == avant


@pytest.mark.parametrize("invalide", [True, False])
def test_valider_bilan_et_statut(tmp_path, config, monkeypatch, invalide):
    monkeypatch.setattr("classement.initialise_logging", lambda niveau: None)
    config["pages"] = 1
    (tmp_path / CLASSEUR_CONFIG_FILE).write_text(json.dumps(config))
    if invalide:
        autre = tmp_path / "autre"
        autre.mkdir()
        (autre / CLASSEUR_CONFIG_FILE).write_text('{"patterns": [], "patterns": {}}')
    resultat = CliRunner().invoke(classement, ["--valider", "-b", str(tmp_path)])
    assert resultat.exit_code == int(invalide)
    assert "pages" in resultat.stderr
    assert f"valides 1 · avertissements 1 · erreurs {int(invalide)}" in resultat.stdout
    if invalide:
        assert "clé dupliquée" in resultat.stderr


def test_valider_aucune_configuration_valide(tmp_path, monkeypatch):
    monkeypatch.setattr("classement.initialise_logging", lambda niveau: None)
    options = ["--valider", "-b", str(tmp_path)]
    vide = CliRunner().invoke(classement, options)
    assert vide.exit_code == 1
    assert "Aucun fichier" in vide.stderr
    (tmp_path / CLASSEUR_CONFIG_FILE).write_text("{")
    invalide = CliRunner().invoke(classement, options)
    assert invalide.exit_code == 1
    assert "valides 0 · avertissements 0 · erreurs 1" in invalide.stdout


@pytest.mark.parametrize("options", [[], ["--valider", "--ranger"]])
def test_options_incompatibles_ou_source_absente(options):
    assert CliRunner().invoke(classement, options).exit_code == 2


def test_valider_dossier_inaccessible(tmp_path, monkeypatch):
    def parcours(base, onerror):
        onerror(PermissionError("accès refusé"))

    monkeypatch.setattr("classement.initialise_logging", lambda niveau: None)
    monkeypatch.setattr("classeur.os.walk", parcours)
    resultat = CliRunner().invoke(classement, ["--valider", "-b", str(tmp_path)])
    assert resultat.exit_code == 1
    assert "Parcours incomplet" in resultat.stderr
