"""
Guide d'utilisation par profil (demande du 2026-12-15) : les droits cités par le guide (frontend, contenuGuide.js) existent au
catalogue, chaque partie a son droit, les écrans liés existent. Tests sans base.

    python manage.py test autorisations.tests_guides
"""

import re
from importlib import import_module
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from .catalogue import GUIDES_PROFIL, MODULES, TOUS

FRONT = Path(settings.BASE_DIR) / "frontend" / "src"
migration = import_module("autorisations.migrations.0021_guides_profils")


class GuideParProfil(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contenu = (FRONT / "pages" / "user" / "guide" / "contenuGuide.js").read_text(encoding="utf-8")
        cls.parties = set(re.findall(r"^    droit: '(guide\.\w+)',$", cls.contenu, re.M))

    def test_un_droit_par_partie(self):
        self.assertIn(("guide", "Guides"), MODULES)
        self.assertNotIn("guide.view", GUIDES_PROFIL)  # plan de l'administration : droit à part
        self.assertEqual(self.parties | {"guide.utilisateur"}, set(GUIDES_PROFIL))

    def test_droits_des_consignes_au_catalogue(self):
        cites = set(re.findall(r"'([a-z]+\.[a-z_]+)'", self.contenu))
        self.assertEqual(cites - set(TOUS), set())
        consignes = re.findall(r"^        cle: '([\w-]+)',$", self.contenu, re.M)
        self.assertEqual(len(consignes), len(set(consignes)))
        self.assertGreater(len(consignes), 90)

    def test_ecrans_lies_existants(self):
        routes = set(re.findall(r'path="([^"]+)"', (FRONT / "App.jsx").read_text(encoding="utf-8")))
        self.assertEqual(set(re.findall(r"lien: '([^']+)'", self.contenu)) - routes, set())

    def test_installation_reservee_aux_roles_techniques(self):
        """Les autres profils ne reçoivent rien : l'administrateur active leur guide."""
        droit, role, technique = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
        droit.objects.filter.return_value = ["d1", "d2"]
        role.objects.filter.return_value = [technique]
        apps = mock.MagicMock()
        apps.get_model.side_effect = lambda _app, nom: {"Droit": droit, "Role": role}[nom]
        with mock.patch.object(migration, "synchroniser_droits") as synchroniser:
            migration.accorder(apps, None)
        synchroniser.assert_called_once_with(droit)
        role.objects.filter.assert_called_once_with(code__in=["ADMIN_TECH", "DEVELOPPEUR"])
        technique.droits.add.assert_called_once_with("d1", "d2")
