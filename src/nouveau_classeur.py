"""Création interactive d'un classeur à partir d'un PDF témoin."""

import json
import re
import unicodedata
from dataclasses import asdict
from pathlib import Path

import click

from classeur import CLASSEUR_CONFIG_FILE, Classeur, ClasseurConfig
from document import MOIS_FR, Document

MOIS = "|".join(MOIS_FR)
DATE = rf"\b\d{{1,2}}(?:\.\d{{1,2}}\.(?:\d{{4}}|\d{{2}})|\s+(?:{MOIS})\.?\s+\d{{4}})\b"


def _choisir_pdf(fichiers: list[Path]) -> Path:
    if len(fichiers) == 1:
        return fichiers[0]
    for i, chemin in enumerate(fichiers, 1):
        click.echo(f"  {i}. {chemin}")
    numero = click.prompt("Numéro du PDF témoin", type=click.IntRange(1, len(fichiers)))
    return fichiers[numero - 1]


def _saisir_motifs(texte: str) -> list[str]:
    click.echo("Choisis des mots stables du document, par exemple le fournisseur et le type de facture.")
    motifs = []
    while True:
        invite = "Autre expression (Entrée pour terminer)" if motifs else "Expression à reconnaître"
        saisie = click.prompt(invite, default="", show_default=False)
        fragment = unicodedata.normalize("NFC", " ".join(saisie.split())).replace("’", "'")
        if not fragment and motifs:
            return motifs
        motif = re.escape(fragment).replace(r"\ ", " ")
        if not fragment or not re.search(motif, texte, re.IGNORECASE):
            click.echo("Expression absente du texte extrait. Vérifie la saisie ou utilise --texte.")
        elif motif not in motifs:
            motifs.append(motif)


def _choisir_date(texte: str) -> str:
    dates = [m for m in re.finditer(DATE, texte, re.IGNORECASE) if Document.convertir_date(m[0])]
    if not dates:
        raise click.ClickException("Aucune date reconnue. Vérifie le texte avec --texte ou change d’extracteur.")
    for i, date in enumerate(dates, 1):
        contexte = texte[max(0, date.start() - 45):date.start()]
        click.echo(f"  {i}. {contexte}« {date[0]} »")
    choix = click.prompt("Numéro de la date d’émission", type=click.IntRange(1, len(dates)),
                         default=1 if len(dates) == 1 else None)
    date = dates[choix - 1]
    # Suggérer un libellé court sans inclure les chiffres de la facture.
    precedent = texte[:date.start()].rstrip()
    libelle = re.search(r"[^\W\d_]+\s*[:,-]?$", precedent)
    suggestion = libelle[0] if libelle else ""
    while True:
        prefixe = click.prompt("Libellé juste avant la date (- pour la première date)",
                               default=suggestion, show_default=bool(suggestion)).strip()
        if prefixe == "-":
            prefixe = ""
        debut = re.escape(prefixe).replace(r"\ ", " ") + r"\s*" if prefixe else ""
        motif = rf"(?i){debut}({DATE})"
        resultat = re.search(motif, texte)
        if resultat and resultat.start(1) == date.start():
            return motif
        suggestion = ""
        click.echo("Ce libellé ne sélectionne pas la date choisie. Recopie les mots qui la précèdent.")


def configurer_classeur(fichiers: list[Path], base: Path, dossier: Path,
                        extracteur: str | None = None, afficher_texte: bool = False) -> None:
    """Tester les règles sur le PDF témoin avant de créer le JSON en mode exclusif."""
    cible = (base / dossier).resolve()
    if not cible.is_relative_to(base):
        raise click.UsageError("Le nouveau classeur doit se trouver dans la base.")
    fichier = cible / CLASSEUR_CONFIG_FILE
    if fichier.exists() or fichier.is_symlink():
        raise click.ClickException(f"Une configuration existe déjà dans {cible}.")

    pdf = _choisir_pdf(fichiers)
    click.echo(f"PDF témoin — {pdf.name}")
    document = Document(pdf, extracteur=extracteur or "simple")
    texte = document.extract_text()
    if not texte:
        raise click.ClickException("Aucun texte extrait du PDF témoin.")
    click.echo(f"Extracteur utilisé — {document.extracteur_utilise}")
    if afficher_texte or click.confirm("Afficher le texte extrait ?", default=False):
        click.echo(texte)

    if not re.search(DATE, texte, re.IGNORECASE):
        raise click.ClickException("Aucune date reconnue. Vérifie le texte ou change d’extracteur.")

    for existant in Classeur.find_classeurs(str(base)):
        if existant.can_identify_document(texte):
            click.echo(f"Attention, le texte correspond déjà au classeur {existant.path}.", err=True)

    titre = click.prompt("Titre fixe du fichier", default=cible.name).strip()
    if not titre:
        raise click.UsageError("Le titre ne peut pas être vide.")
    description = click.prompt("Description du classeur", default=titre)
    config = ClasseurConfig(
        description=description,
        extracteur=document.extracteur_utilise,
        identification=_saisir_motifs(texte),
        patterns={"timestamp": _choisir_date(texte)},
        texte_fixe={"titre": titre},
        nom_fichier=[["texte_fixe", "titre"], ["values", "timestamp"]],
    )
    config.valider()
    classeur = Classeur(cible, config)
    if not classeur.can_identify_document(texte) or not document.extract_pattern_values(classeur):
        raise click.ClickException("Les règles ne reconnaissent pas le PDF témoin.")
    nom = document.check_nom_fichier(classeur)
    if not nom or not document.convertir_date(document.pattern_values["timestamp"]):
        raise click.ClickException("Le nom ou la date calculés sont invalides.")

    contenu = json.dumps(asdict(config), ensure_ascii=False, indent=2) + "\n"
    click.echo(f"Configuration proposée — {fichier}\n{contenu}")
    click.echo(f"Nom proposé — {nom}")
    if not click.confirm("Créer le fichier de configuration ?", default=False):
        click.echo("Création annulée.")
        return
    cible.mkdir(parents=True, exist_ok=True)
    with fichier.open("x", encoding="utf-8") as sortie:
        sortie.write(contenu)
    click.echo(f"Classeur créé — {fichier}")
