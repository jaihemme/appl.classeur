#!/usr/bin/env python3

import locale
import logging
import os
from collections import Counter
from pathlib import Path
from typing import Optional

import click

from classeur import Classeur
from document import Document
from logging_config import LOG_LEVELS, setup_logging_from_cli
from nouveau_classeur import configurer_classeur


logger = logging.getLogger(__name__)


def trouver_base_recherche(base: Optional[str], source: str) -> Path:
    """Par défaut, chercher les classeurs à partir du dossier de la source."""
    if base:
        return Path(base).resolve()
    chemin = Path(source).resolve()
    if chemin.is_file():
        return chemin.parent
    return chemin if chemin.is_dir() else Path.cwd()


def trouver_fichiers_pdf(source: str, recursif: bool = False) -> list[Path]:
    """Lister les PDF par ordre de chemin, sans suivre les liens du dossier."""
    chemin = Path(source).resolve()
    if chemin.is_file():
        if chemin.suffix.lower() != ".pdf":
            raise ValueError(f"Le fichier source n'est pas un PDF: {chemin}")
        return [chemin]
    if not chemin.is_dir():
        raise ValueError(f"La source n'est ni un fichier ni un dossier: {chemin}")

    def signaler_erreur(erreur):
        raise erreur

    fichiers = []
    for dossier, _, noms in os.walk(chemin, onerror=signaler_erreur):
        for nom in noms:
            fichier = Path(dossier) / nom
            if fichier.suffix.lower() == ".pdf" and not fichier.is_symlink() and fichier.is_file():
                fichiers.append(fichier)
        if not recursif:
            break
    if not fichiers:
        raise ValueError(f"Aucun fichier PDF trouvé dans le dossier: {chemin}")
    return sorted(fichiers)


def identifier_document(document: Document, classeurs: list[Classeur],
                        afficher_texte: bool = False) -> Optional[Classeur]:
    """Afficher sur demande chaque extraction utilisée, une fois par méthode."""
    methodes = set()
    for classeur in classeurs:
        texte = document.extract_text(classeur)
        if not texte:
            continue
        if afficher_texte and document.extracteur_utilise not in methodes:
            click.echo(f"  Texte extrait ({document.extracteur_utilise})\n{texte}")
            methodes.add(document.extracteur_utilise)
        if classeur.can_identify_document(texte):
            return classeur

    return None


def traiter_document(document: Document, classeurs: list[Classeur], ranger: bool, texte: bool) -> str:
    classeur = identifier_document(document, classeurs, texte)
    if classeur is None:
        if not document.texte_disponible:
            raise ValueError("Aucun texte extrait du PDF.")
        click.echo("  Aucun classeur correspondant.", err=True)
        return "non identifiés"

    click.echo(f"  Classeur — {classeur.get_description()}")
    if document.classement(classeur):
        click.echo("  ✅ Document déjà conforme.")
        return "conformes"

    date = (document.pattern_values or {}).get("timestamp")
    if not document.nom_fichier or not date:
        raise ValueError("Rangement impossible, vérifie les champs obligatoires et le modèle du nom.")
    if document.convertir_date(date) is None:
        raise ValueError("Rangement impossible, la date extraite est invalide.")

    corrections = []
    if not document.nom_fichier_ok:
        corrections.append(f"nom attendu « {document.nom_fichier} »")
    if not document.classeur_ok:
        corrections.append(f"dossier attendu « {classeur.path} »")
    if not document.timestamp_fichier_ok:
        corrections.append("date de modification")
    if not document.permission_fichier_ok:
        corrections.append("permissions")
    click.echo("  À corriger — " + ", ".join(corrections))
    if not ranger:
        return "à corriger"
    if not document.ranger(classeur):
        raise ValueError("Rangement impossible, vérifie le fichier et le dossier cible.")
    click.echo(f"  ✅ Document rangé dans {document.path}")
    return "rangés"


@click.command()
@click.argument("source", required=False, type=click.Path(exists=True))
@click.option("-l", "--log", type=click.Choice(tuple(LOG_LEVELS), case_sensitive=False),
              default="none", show_default=True, help="Niveau de journalisation.")
@click.option("-b", "--base", type=click.Path(exists=True, file_okay=False),
              help="Dossier de base des classeurs.")
@click.option("-e", "--extracteur", type=click.Choice(["mac", "simple", "tolerant"], case_sensitive=False),
              help="Méthode d’extraction prioritaire.")
@click.option("-r", "--ranger", is_flag=True, help="Appliquer les corrections proposées.")
@click.option("-t", "--texte", is_flag=True, help="Afficher le texte extrait.")
@click.option("--recursif", is_flag=True, help="Inclure les PDF des sous-dossiers.")
@click.option("--valider", is_flag=True, help="Vérifier tous les -classeur.json de la base sans lire de PDF.")
@click.option("--nouveau-classeur", type=click.Path(file_okay=False, path_type=Path),
              metavar="DOSSIER", help="Créer un classeur dans la base à partir d’un PDF témoin.")
def classement(source: Optional[str], log: str, base: Optional[str], extracteur: Optional[str],
               ranger: bool, texte: bool, recursif: bool, valider: bool, nouveau_classeur: Optional[Path]):
    """Contrôle les trois premières pages des PDF de SOURCE ou valide les classeurs.

    SOURCE est obligatoire sauf avec --valider. Sans SOURCE ni --base,
    la validation part du dossier courant.
    """
    if nouveau_classeur is not None and (valider or ranger):
        raise click.UsageError("--nouveau-classeur est incompatible avec --valider et --ranger.")
    if valider and ranger:
        raise click.UsageError("--valider et --ranger sont incompatibles.")
    if not valider and source is None:
        raise click.UsageError("Indique une SOURCE ou utilise --valider.")
    initialise_logging(log)
    base_recherche = trouver_base_recherche(base, source or ".")
    if nouveau_classeur is not None:
        try:
            fichiers = trouver_fichiers_pdf(source, recursif)
            configurer_classeur(fichiers, base_recherche, nouveau_classeur, extracteur, texte)
        except (OSError, ValueError) as erreur:
            raise click.ClickException(str(erreur)) from erreur
        return

    erreurs_config = 0
    avertissements = 0

    def signaler(niveau: int, message: str) -> None:
        nonlocal erreurs_config, avertissements
        if niveau >= logging.ERROR:
            erreurs_config += 1
            prefixe = "Erreur"
        else:
            avertissements += 1
            prefixe = "Avertissement"
        click.echo(f"{prefixe} — {message}", err=True)

    try:
        classeurs = Classeur.find_classeurs(str(base_recherche), signaler)
    except OSError as erreur:
        raise click.ClickException(f"Parcours incomplet de la base — {erreur}") from erreur
    if valider:
        click.echo(f"Validation des classeurs — {base_recherche}")
        for classeur in classeurs:
            click.echo(f"  ✓ {classeur.get_config_path().relative_to(base_recherche)}")
        total = len(classeurs) + erreurs_config
        click.echo(f"Bilan — {total} fichiers · valides {len(classeurs)} · "
                   f"avertissements {avertissements} · erreurs {erreurs_config}")
        if not total:
            raise click.ClickException("Aucun fichier -classeur.json trouvé.")
        if erreurs_config:
            raise click.exceptions.Exit(1)
        return

    if not classeurs:
        raise click.ClickException(f"Aucun classeur valide dans {base_recherche}")
    try:
        fichiers = trouver_fichiers_pdf(source, recursif)
    except (OSError, ValueError) as erreur:
        raise click.ClickException(str(erreur)) from erreur

    click.echo(f"Classeurs trouvés dans {base_recherche}")
    for classeur in classeurs:
        click.echo(f"  - {classeur}")

    bilan = Counter()
    for fichier in fichiers:
        click.echo(f"📄 {fichier}")
        try:
            document = Document.from_path(str(fichier))
            document.extracteur = extracteur
            statut = traiter_document(document, classeurs, ranger, texte)
        except Exception as erreur:
            logger.debug("Échec du traitement de %s", fichier, exc_info=True)
            click.echo(f"  ❌ {erreur}", err=True)
            statut = "erreurs"
        bilan[statut] += 1

    categories = ("conformes", "à corriger", "rangés", "non identifiés", "erreurs")
    details = " · ".join(f"{cle} {bilan[cle]}" for cle in categories)
    click.echo(f"\nBilan — {len(fichiers)} PDF · {details}")
    if bilan["à corriger"]:
        click.echo("Utilise --ranger pour appliquer les corrections.")
    if erreurs_config:
        click.echo(f"Configurations écartées — {erreurs_config}", err=True)
    if erreurs_config or bilan["non identifiés"] or bilan["erreurs"]:
        raise click.exceptions.Exit(1)


def initialise_logging(log):
    setup_logging_from_cli(log, (__name__, "classeur", "document"))


if __name__ == "__main__":
    locale.setlocale(locale.LC_TIME, 'fr_CH.UTF-8')
    classement()
