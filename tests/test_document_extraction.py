#!/usr/bin/env python3
"""Tests pour l'extraction de texte des documents."""

import pytest
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ajouter le dossier src au path pour les imports
import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from document import Document
from classeur import Classeur, ClasseurConfig
from classement import identifier_document


class TestDocumentExtractTextSimple:
    """Tests pour la méthode extract_text de Document."""
    
    def test_extract_text_method_exists(self):
        """Test que la méthode extract_text existe."""
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            temp_pdf = Path(f.name)
        
        try:
            doc = Document(temp_pdf)
            assert hasattr(doc, 'texte')
            assert callable(doc.extract_text)
        finally:
            os.unlink(temp_pdf)
    
    @patch('pdfplumber.open')
    def test_extract_text_with_mock(self, mock_open):
        """Test extract_text avec un mock de pdfplumber."""
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            temp_pdf = Path(f.name)
        
        try:
            doc = Document(temp_pdf)
            
            # Configurer le mock
            mock_pdf = MagicMock()
            mock_page1 = MagicMock()
            mock_page2 = MagicMock()
            mock_classeur = MagicMock()
            mock_classeur.config = ClasseurConfig(
                description='mock description',
                identification=[],
                patterns={},
                transform={},
                nom_fichier=[],
                extracteur='simple'
            )
            mock_page1.extract_text_simple.return_value = "Page 1 text"
            mock_page2.extract_text_simple.return_value = "Page 2 text"
            mock_pdf.pages = [mock_page1, mock_page2]
            mock_open.return_value.__enter__.return_value = mock_pdf

            text = doc.extract_text(mock_classeur)
            assert text == "Page 1 textPage 2 text"
        finally:
            os.unlink(temp_pdf)
    
    @patch('pdfplumber.open')
    def test_extract_text_empty_text(self, mock_open):
        """Test extract_text quand le PDF n'a pas de texte."""
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            temp_pdf = Path(f.name)
        
        try:
            doc = Document(temp_pdf)
            
            # Configurer le mock pour retourner un texte vide
            mock_pdf = MagicMock()
            mock_page = MagicMock()
            mock_classeur = MagicMock()
            mock_classeur.config = ClasseurConfig(
                description='description',
                identification=[],
                patterns={},
                transform={},
                nom_fichier=[],
                extracteur='simple'
            )
            mock_page.extract_text_simple.return_value = ""
            mock_pdf.pages = [mock_page]
            mock_open.return_value.__enter__.return_value = mock_pdf
            
            with patch.object(doc, "extract_text_swift", return_value=None):
                text = doc.extract_text(mock_classeur)
            assert text is None
        finally:
            os.unlink(temp_pdf)
    
    def test_extract_text_exception(self, document_pdf):
        document_pdf.extracteur = "simple"
        with patch("pdfplumber.open", side_effect=OSError("PDF illisible")) as ouvrir, \
                patch.object(document_pdf, "extract_text_swift", return_value=None) as ocr:
            assert document_pdf.extract_text() is None
            ouvrir.assert_called_once_with(document_pdf.path)
            ocr.assert_called_once_with()

    def test_extract_text_import_error(self, document_pdf, monkeypatch):
        document_pdf.extracteur = "simple"
        monkeypatch.setitem(sys.modules, "pdfplumber", None)
        with pytest.raises(ImportError, match="Le module pdfplumber"):
            document_pdf.extract_text()


@pytest.mark.parametrize("mode", ["simple", "tolerant"])
def test_limite_classement_avec_ancienne_config(tmp_path, mode):
    fichier = tmp_path / "document.pdf"
    fichier.touch()
    config = ClasseurConfig.from_dict({"pages": 1, "extracteur": mode})
    pages = [MagicMock() for _ in range(4)]
    for numero, page in enumerate(pages, 1):
        page.extract_text_simple.return_value = f"{numero} "
        page.extract_text.return_value = f"{numero} "

    with patch("pdfplumber.open") as ouvrir:
        ouvrir.return_value.__enter__.return_value.pages = pages
        texte = Document(fichier).extract_text(Classeur(tmp_path, config))

    assert texte == "1 2 3"
    pages[3].extract_text_simple.assert_not_called()
    pages[3].extract_text.assert_not_called()


def test_limite_swiftocr_et_diagnostic(tmp_path, monkeypatch):
    from click.testing import CliRunner
    from extraire_text import extraire_texte

    fichier = tmp_path / "document.pdf"
    fichier.touch()
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "swiftocr").touch()
    monkeypatch.setattr("document.SWIFTOCR", "~/swiftocr")
    with patch("document.subprocess.run") as lancer:
        lancer.return_value = MagicMock(returncode=0, stdout="texte", stderr="")
        Document(fichier).extract_text(Classeur(tmp_path, ClasseurConfig.from_dict({})))
        assert lancer.call_args.args[0][0] == str(tmp_path / "swiftocr")
        assert lancer.call_args.args[0][-2:] == ["--pages", "3"]

        resultat = CliRunner().invoke(extraire_texte, [str(fichier), "--pages", "5"])
        assert resultat.exit_code == 0, resultat.output
        assert lancer.call_args.args[0][-2:] == ["--pages", "5"]


def classeur_test(path, methode, motif="facture"):
    return Classeur(path, ClasseurConfig.from_dict({
        "extracteur": methode, "identification": [motif],
    }))


@pytest.fixture
def document_pdf(tmp_path):
    fichier = tmp_path / "exemple.pdf"
    fichier.touch()
    return Document(fichier)


def test_cache_par_methode(document_pdf, tmp_path):
    simple = classeur_test(tmp_path, "simple")
    tolerant = classeur_test(tmp_path, "tolerant")
    with patch.object(document_pdf, "extract_text_pdf", side_effect=["  l’impôt  ", "facture"]) as pdf:
        assert identifier_document(document_pdf, [simple, tolerant]) is tolerant
        assert document_pdf.texte == "facture"
        assert document_pdf.extract_text(simple) == "l'impôt"
        assert document_pdf.texte == "l'impôt"
        assert [appel.args for appel in pdf.call_args_list] == [("simple",), ("tolerant",)]


def test_priorite_cli_et_cache_ocr(document_pdf, tmp_path):
    document_pdf.extracteur = "simple"
    with patch.object(document_pdf, "extract_text_pdf", return_value="   ") as pdf, \
            patch.object(document_pdf, "extract_text_swift", return_value="scan") as ocr:
        for methode in ("mac", "tolerant"):
            assert document_pdf.extract_text(classeur_test(tmp_path, methode)) == "scan"
            assert document_pdf.extracteur == "simple"
            assert document_pdf.extracteur_utilise == "mac"
        pdf.assert_called_once_with("simple")
        ocr.assert_called_once_with()


def test_poursuite_apres_echec_ocr(document_pdf, tmp_path):
    mac = classeur_test(tmp_path, "mac")
    simple = classeur_test(tmp_path, "simple")
    tolerant = classeur_test(tmp_path, "tolerant")
    with patch.object(document_pdf, "extract_text_pdf", side_effect=[None, "facture"]) as pdf, \
            patch.object(document_pdf, "extract_text_swift", return_value=None) as ocr:
        assert identifier_document(document_pdf, [simple, mac, tolerant]) is tolerant
        assert document_pdf.extract_text(simple) is None
        assert document_pdf.texte is None
        assert pdf.call_count == 2
        ocr.assert_called_once_with()


def test_service_ocr(document_pdf, tmp_path, monkeypatch):
    import json

    monkeypatch.setattr("document.SWIFTOCR", str(tmp_path / "absent"))
    monkeypatch.setattr("document.SOURCE", str(tmp_path))
    with patch("document.urllib.request.urlopen") as ouvrir:
        reponse = ouvrir.return_value.__enter__.return_value
        reponse.status = 200
        reponse.read.return_value = b'{"returncode": 0, "stdout": "texte"}'
        assert document_pdf.extract_text() == "texte"
        requete = ouvrir.call_args.args[0]
        assert requete.get_method() == "POST"
        assert json.loads(requete.data) == {"file": "exemple.pdf", "lang": "fr-FR", "pages": "3"}


def test_erreur_service_ocr(document_pdf, tmp_path, monkeypatch):
    from urllib.error import HTTPError

    monkeypatch.setattr("document.SWIFTOCR", str(tmp_path / "absent"))
    monkeypatch.setattr("document.SOURCE", str(tmp_path))
    erreur = HTTPError("http://localhost/ocr", 403, "refus", {}, None)
    with patch("document.urllib.request.urlopen", side_effect=erreur):
        assert document_pdf.extract_text_swift() is None
