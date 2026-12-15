import { documentsAutoApi } from '../api/endpoints';
import { messageErreurDemandeEditionAttestation } from './attestationAuto';
import { downloadBlob } from './exportUtils';

/**
 * Véhicules d'un devis ou d'un contrat Automobile, mono ou flotte, au fichier Excel d'import de la plateforme NSIA
 * (production/export_risques_auto.py) ; une donnée que LEPHARE n'a pas laisse la cellule vide.
 * cible : { devis: id } ou { contrat: id } ; l'erreur levée porte le message du serveur.
 */
export const exporterRisquesAuto = async (cible) => {
  let reponse;
  try {
    reponse = await documentsAutoApi.risques(cible);
  } catch (erreur) {
    throw new Error(await messageErreurDemandeEditionAttestation(erreur));
  }
  const nom = /filename="?([^"]+)"?/.exec(reponse.headers?.['content-disposition'] || '')?.[1];
  downloadBlob(reponse.data, nom || `RISQUES_${cible.contrat || cible.devis}.xlsx`);
};
