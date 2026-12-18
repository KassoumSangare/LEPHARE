/* Doublons possibles avant qu'un devis devienne contrat (production/doublons_contrat.py) : contrats du même client, dans la
   même branche, aux mêmes dates d'effet et d'échéance, déjà validés ou déjà encaissés. Signalement informatif : l'utilisateur
   poursuit l'enregistrement ou revient au devis ; un contrôle impossible (réseau, serveur) n'empêche pas l'enregistrement. */
import { contractApi } from '../api/endpoints';
import { confirmer } from './dialogue';

const date = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '');

/** true : enregistrer le contrat (aucun doublon, ou doublon vu et accepté) ; false : l'utilisateur revient au devis. */
export async function poursuivreMalgreDoublons(idDevis) {
  if (!Number(idDevis)) return true;
  let doublons = [];
  try {
    doublons = (await contractApi.doublonsAvantContrat(idDevis))?.Doublons || [];
  } catch {
    return true;
  }
  if (!doublons.length) return true;
  const encaisses = doublons.filter((d) => d.Situation !== 'validee').length;
  return confirmer({
    titre: 'Doublon possible',
    message: doublons.length === 1
      ? 'Ce client a déjà un contrat dans la même branche, aux mêmes dates d’effet et d’échéance.'
      : `Ce client a déjà ${doublons.length} contrats dans la même branche, aux mêmes dates d’effet et d’échéance${encaisses ? `, dont ${encaisses} encaissé${encaisses > 1 ? 's' : ''}` : ''}.`,
    liste: doublons.map((d) => ({
      titre: `Police ${d.NumeroPolice} · ${d.Branche}`,
      lignes: [
        [d.Objet, d.Compagnie].filter(Boolean).join(' · '),
        `Du ${date(d.DateEffet)} au ${date(d.DateExpiration)} · ${d.Acte}`,
      ],
      fortes: [d.Constat, d.MemeObjet],
    })),
    confirmer: 'Enregistrer quand même',
    annuler: 'Revenir au devis',
    ton: 'attention',
  });
}
