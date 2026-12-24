"""Journalisation de la CLI sans modifier le journal global de Python."""

import logging

LOG_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warn": logging.WARNING,
    "error": logging.ERROR,
    "none": logging.CRITICAL + 1,
}


def setup_logging_from_cli(cli_level: str, modules: tuple[str, ...]) -> None:
    """Envoyer les diagnostics sur stderr, indépendamment du résultat de la CLI."""
    niveau = LOG_LEVELS[cli_level.lower()]
    for module in modules:
        journal = logging.getLogger(module)
        journal.setLevel(niveau)
        journal.propagate = False
        for handler in journal.handlers[:]:
            if handler.name == "classeur-cli":
                journal.removeHandler(handler)
                handler.close()
        sortie = logging.StreamHandler()
        sortie.name = "classeur-cli"
        sortie.setFormatter(logging.Formatter("%(levelname)s — %(name)s — %(message)s"))
        journal.addHandler(sortie)
