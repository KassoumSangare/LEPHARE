"""
Résultat des formules des classeurs exportés (demande du 2026-12-07 : « assure-toi qu'en consommation le fichier export de la partie
statistique récupère les primes, surtout en production »).

openpyxl enregistre une formule sans son résultat (<v></v>) : seul un Excel qui recalcule l'affiche. Un classeur téléchargé depuis le
serveur s'ouvre en mode protégé (fichier venu d'Internet), et les aperçus de messagerie ou de téléphone font de même : ils montrent le
résultat enregistré, sans recalculer. Les primes calculées des statistiques (prime de l'année, prime santé, prime de la période, montant
de la majoration, prime suivante, totaux) y paraissaient vides, alors que sur le poste local Excel les recalculait.

Chaque formule garde donc son résultat, calculé comme elle ; le classeur reste en recalcul à l'ouverture (fullCalcOnLoad), si bien
qu'un taux changé dans Excel met toujours les primes à jour.
"""
import io
import re
import zipfile
from decimal import Decimal
from xml.sax.saxutils import escape

# Cellule à formule écrite par openpyxl : <c r="G4" s="10"><f>E4+F4</f><v></v></c> (ou <v/>)
CELLULE = re.compile(r'<c r="(?P<ref>[A-Z]+[0-9]+)"(?P<attributs>[^>]*)><f>(?P<formule>[^<]*)</f>(?:<v\s*/>|<v></v>)</c>')


def _nombre(valeur):
    valeur = valeur if isinstance(valeur, Decimal) else Decimal(str(valeur))
    return str(int(valeur)) if valeur == valeur.to_integral_value() else repr(float(valeur))


def _inscrire_feuille(xml, valeurs):
    def inscrire(m):
        valeur = valeurs.get(m.group("ref"))
        if valeur is None:
            return m.group(0)
        attributs = m.group("attributs")
        if isinstance(valeur, str):
            attributs = re.sub(r'\s+t="[^"]*"', "", attributs) + ' t="str"'
            texte = escape(valeur)
        else:
            texte = _nombre(valeur)
        return f'<c r="{m.group("ref")}"{attributs}><f>{m.group("formule")}</f><v>{texte}</v></c>'
    return CELLULE.sub(inscrire, xml)


class Resultats:
    """Résultats des formules d'un classeur : noter() à l'écriture de chaque formule, inscrire() sur le classeur enregistré."""

    def __init__(self):
        self.feuilles = {}

    def noter(self, cellule, valeur):
        """Résultat de la formule de la cellule : nombre (Decimal, int, float) ou texte ; None : laissé à Excel."""
        self.feuilles.setdefault(id(cellule.parent), (cellule.parent, {}))[1][cellule.coordinate] = valeur
        return cellule

    def inscrire(self, contenu):
        """Classeur enregistré par openpyxl (octets), chaque formule notée avec son résultat."""
        # Chemin de chaque feuille dans l'archive, fixé par openpyxl à l'enregistrement (/xl/worksheets/sheetN.xml)
        chemins = {ws.path.lstrip("/"): valeurs for ws, valeurs in self.feuilles.values() if valeurs}
        if not chemins:
            return contenu
        entree = zipfile.ZipFile(io.BytesIO(contenu))
        flux = io.BytesIO()
        with zipfile.ZipFile(flux, "w", zipfile.ZIP_DEFLATED) as sortie:
            for info in entree.infolist():
                donnees = entree.read(info.filename)
                if info.filename in chemins:
                    donnees = _inscrire_feuille(donnees.decode("utf-8"), chemins[info.filename]).encode("utf-8")
                sortie.writestr(info, donnees)
        return flux.getvalue()
