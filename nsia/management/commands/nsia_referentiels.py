"""python manage.py nsia_referentiels : relit tous les référentiels NSIA Auto (lectures seules chez NSIA)."""

from django.core.management.base import BaseCommand, CommandError

from nsia import referentiels
from nsia.passerelle import ErreurNsia


class Command(BaseCommand):
    help = "Relit les produits, catégories, offres et formulaires NSIA Auto et réunit les listes (lecture seule chez NSIA)."

    def handle(self, *args, **options):
        try:
            rapport = referentiels.actualiser_tout()
        except ErreurNsia as erreur:
            raise CommandError(f"Relecture interrompue : {erreur.message}")
        for message in rapport["erreurs"]:
            self.stderr.write(message)
        self.stdout.write(f"{rapport['lus']} lectures, {rapport['changes']} référentiels changés, "
                          f"{rapport['listes_changees']} listes changées.")
