#!/usr/bin/env python3

import click
import locale
import logging
import os
from collections import Counter
from pathlib import Path
from typing import Optional
from classeur import Classeur
from document import Document
from logging_config import setup_logging_from_cli


logger = logging.getLogger(__name__)


def trouver_base_recherche(base: Optional[str], source: str) -> Path:
    """Détermine le dossier de base pour la recherche des classeurs.
    
    Args:
        base: Dossier de base fourni en argument (peut être None)
        source: Argument SOURCE (fichier ou dossier)
        
    Returns:
        Chemin absolu du dossier où chercher les classeurs
        Si la base n'est pas donnée explicitement, on prend le dossier de la source
    """
    if base:
        return Path(base).resolve()
    
    source_path = Path(source).resolve()
    
    if source_path.is_file():
        return source_path.parent
    elif source_path.is_dir():
        return source_path
    else:
        return Path.cwd()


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
@click.argument("source", type=click.Path(exists=True)) # type: ignore
@click.option("-l", "--log", type=click.Choice(["info", "warn", "error", "debug", "none"], # type: ignore
        case_sensitive=False), default="none", show_default=True, help="niveau de journalisation")
@click.option("-b", "--base", type=click.Path(exists=True, file_okay=False), help="dossier de base des classeurs") # type: ignore
@click.option("-e", "--extracteur", type=click.Choice(["mac", "simple", "tolerant"], # type: ignore
        case_sensitive=False), show_default=True, help="choix du module d'extraction") # type: ignore
@click.option("-r", "--ranger", is_flag=True, help="range le(s) document(s) dans le classeur identifié")
@click.option("-t", "--texte", is_flag=True, help="affiche le texte extrait")
@click.option("--recursif", is_flag=True, help="inclure les PDF des sous-dossiers")
def classement(source: str, log: str, base: Optional[str], extracteur: Optional[str],
               ranger: bool, texte: bool, recursif: bool):
    """Contrôle les trois premières pages des PDF de SOURCE. Utiliser --ranger pour les classer."""
    initialise_logging(log)
    base_recherche = trouver_base_recherche(base, source)
    classeurs = Classeur.find_classeurs(str(base_recherche))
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
    if bilan["non identifiés"] or bilan["erreurs"]:
        raise click.exceptions.Exit(1)


def initialise_logging(log):
    setup_logging_from_cli(
        log,
        module_levels={"classeur": log, "document": log}
    )


if __name__ == "__main__":
    locale.setlocale(locale.LC_TIME, 'fr_CH.UTF-8')
    classement()
