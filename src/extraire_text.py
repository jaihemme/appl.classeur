#!/usr/bin/env python3
"""Diagnostic d'extraction sans configuration de classeur."""

import locale
from pathlib import Path

import click

from document import Document


@click.command()
@click.argument("fichier_pdf", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("-p", "--pages", type=click.IntRange(min=1), default=1, show_default=True,
              help="Nombre maximal de pages à lire.")
@click.option("-m", "--module", type=click.Choice(["mac", "simple", "tolerant"], case_sensitive=False),
              default="mac", show_default=True, help="Méthode d’extraction.")
def extraire_texte(fichier_pdf: Path, pages: int, module: str):
    """Affiche le texte de FICHIER_PDF sans modifier le document."""
    if fichier_pdf.suffix.lower() != ".pdf":
        raise click.BadParameter("Un fichier PDF est attendu.", param_hint="FICHIER_PDF")
    document = Document(fichier_pdf, extracteur=module, pages=pages)
    texte = document.extract_text()
    if not texte:
        raise click.ClickException("Aucun texte extrait du PDF.")
    click.echo(f"Fichier — {document.path}")
    click.echo(f"Texte extrait avec {document.extracteur_utilise} (limite de {pages} page(s))")
    click.echo(texte)


if __name__ == "__main__":
    locale.setlocale(locale.LC_TIME, "fr_CH.UTF-8")
    extraire_texte()
