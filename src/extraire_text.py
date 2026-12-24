#!/usr/bin/env python3

import click
import locale
from pathlib import Path
from document import Document

@click.command()
@click.argument("fichier_pdf", type=click.Path(exists=True, dir_okay=False))
@click.option("-p", "--pages", type=click.IntRange(min=1), default=1, help="Nombre de pages.")
@click.option("-m", "--module", type=click.Choice(["mac", "simple", "tolerant"],
        case_sensitive=False), default="mac", show_default=True, help="Divers algorithmes")
def extraire_texte(fichier_pdf, pages, module):
    chemin: Path = Path(fichier_pdf)  # le fichier existe, vérifié par click
    print(f"Fichier: {chemin.resolve()}")
    document = Document(fichier_pdf, extracteur=module, pages=pages)
    print(f"Document: {document.name}")
    if not document.extract_text():
        raise click.ClickException("Aucun texte extrait du PDF.")
    print(f"Texte extrait avec le module '{document.extracteur_utilise}' ({document.pages} pages):"
          f"\n{document.texte}")


if __name__ == "__main__":
    locale.setlocale(locale.LC_TIME, 'fr_CH.UTF-8')
    extraire_texte()
