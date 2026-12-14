import { confirmer } from '../../../utils/dialogue';

// Outils communs aux chèques de commission préenregistrés : page Préencaissement des chèques (ChequesCommissionPage.jsx) et
// encaissement d'un bordereau (CommissionDashboardPage.jsx)
export const arrondi = (n) => Math.round((Number(n) || 0) * 100) / 100;
export const montantFr = (n) => arrondi(n).toLocaleString('fr-FR', { maximumFractionDigits: 2 });

// Même n° de chèque déjà saisi sur une autre banque (banque mal choisie, ou en double dans la liste) : le serveur demande une
// confirmation, l'envoi est refait avec Confirme. Renvoie null si l'utilisateur préfère vérifier sa saisie.
export const envoyerAvecConfirmation = async (envoyer) => {
  try {
    return await envoyer({});
  } catch (err) {
    if (!err?.response?.data?.AConfirmer) throw err;
    const accord = await confirmer({
      ton: 'attention', titre: 'Même numéro sur une autre banque', message: err.response.data.error,
      confirmer: "C'est un autre chèque", annuler: 'Vérifier la saisie',
    });
    return accord ? envoyer({ Confirme: true }) : null;
  }
};
