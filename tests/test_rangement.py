"""Essais de rangement sur des PDF fictifs isolés."""

import os
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from classeur import Classeur, ClasseurConfig
from document import Document

DATE = datetime(2025, 2, 1).timestamp()


@pytest.fixture
def cas(tmp_path):
    cible = tmp_path / "classeur"
    cible.mkdir()
    config = ClasseurConfig.from_dict({
        "patterns": {"titre": "(Facture)", "timestamp": r"(\S+)$"},
        "nom_fichier": [["values", "titre"]],
    })
    classeur = Classeur(cible, config)
    classeur.get_config_path().write_text("{}")
    fichier = tmp_path / "Facture.pdf"
    fichier.write_bytes(b"%PDF-test")
    return Document(fichier, texte="Facture 01.02.2025"), classeur


def etat(fichier):
    stat = fichier.stat()
    return fichier.read_bytes(), stat.st_mode, stat.st_mtime_ns, stat.st_ino


def test_mauvais_dossier_et_second_passage(cas):
    doc, classeur = cas
    source = doc.path
    os.utime(source, (DATE, DATE))
    source.chmod(0o400)
    assert not doc.classement(classeur)
    assert not doc.classeur_ok
    assert doc.ranger(classeur)
    assert not source.exists()
    assert doc.path == classeur.path / "Facture.pdf"
    assert doc.path.read_bytes() == b"%PDF-test"
    assert doc.classement(classeur)
    with patch("os.utime") as utime, patch.object(Path, "chmod") as chmod:
        assert doc.ranger(classeur)
        utime.assert_not_called()
        chmod.assert_not_called()


@pytest.mark.parametrize("mode,date", [(0o400, 100), (0o600, DATE), (0o600, 100)])
def test_correction_sur_place(cas, mode, date):
    doc, classeur = cas
    fichier = doc.path.rename(classeur.path / doc.path.name)
    fichier.chmod(mode)
    os.utime(fichier, (date, date))
    inode = fichier.stat().st_ino
    doc = Document(fichier, texte=doc.texte)
    assert not doc.classement(classeur)
    assert doc.ranger(classeur)
    assert doc.path == fichier
    assert fichier.stat().st_ino == inode
    assert fichier.stat().st_mtime == DATE
    assert fichier.stat().st_mode & 0o777 == 0o400
    assert doc.classement(classeur)


def test_collision_multiple(cas):
    doc, classeur = cas
    for nom in ("Facture.pdf", "Facture (2).pdf"):
        (classeur.path / nom).write_bytes(b"original")
    doc.classement(classeur)
    assert doc.ranger(classeur)
    assert doc.path.name == "Facture (3).pdf"
    assert doc.name == "Facture (3)"
    assert doc.path.read_bytes() == b"%PDF-test"
    assert Document(doc.path, texte=doc.texte).classement(classeur)
    for nom in ("Facture.pdf", "Facture (2).pdf"):
        assert (classeur.path / nom).read_bytes() == b"original"


@pytest.mark.parametrize("texte", ["Facture 31.02.2025", "Autre 01.02.2025", ""])
def test_donnees_invalides(cas, texte):
    doc, classeur = cas
    avant = etat(doc.path)
    doc.texte = texte
    doc.classement(classeur)
    assert not doc.ranger(classeur)
    assert etat(doc.path) == avant
    assert not list(classeur.path.glob("*.pdf"))


@pytest.mark.parametrize("fonction", ["shutil.copyfileobj", "shutil.copystat", "os.fsync"])
def test_echec_deplacement(cas, fonction):
    doc, classeur = cas
    avant = etat(doc.path)
    doc.classement(classeur)
    with patch(fonction, side_effect=OSError("échec simulé")), pytest.raises(OSError):
        doc.ranger(classeur)
    assert etat(doc.path) == avant
    assert not list(classeur.path.glob("*.pdf"))


def test_restauration_date_si_chmod_echoue(cas):
    doc, classeur = cas
    fichier = doc.path.rename(classeur.path / doc.path.name)
    fichier.chmod(0o600)
    avant = etat(fichier)
    doc = Document(fichier, texte=doc.texte)
    doc.classement(classeur)
    with patch.object(Path, "chmod", side_effect=PermissionError), pytest.raises(PermissionError):
        doc.ranger(classeur)
    assert etat(fichier) == avant


def test_copie_tronquee(cas):
    doc, classeur = cas
    doc.classement(classeur)
    avant = etat(doc.path)
    with patch("shutil.copyfileobj"), pytest.raises(OSError, match="incomplète"):
        doc.ranger(classeur)
    assert etat(doc.path) == avant
    assert not list(classeur.path.glob("*.pdf"))


def test_source_remplacee_pendant_copie(cas):
    doc, classeur = cas
    doc.classement(classeur)

    def remplacer(source, sortie):
        sortie.write(source.read())
        autre = doc.path.with_name("nouvelle.pdf")
        autre.write_bytes(b"nouvelle version")
        autre.replace(doc.path)

    with patch("shutil.copyfileobj", remplacer), pytest.raises(OSError, match="changé"):
        doc.ranger(classeur)
    assert doc.path.read_bytes() == b"nouvelle version"
    assert not list(classeur.path.glob("*.pdf"))
