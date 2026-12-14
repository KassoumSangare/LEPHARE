import { useEffect, useState } from 'react';
import { financeApi } from '../../../api/endpoints';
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

// N° de chèque en cours de saisie reconnu par le serveur (zéros de tête, espaces et ponctuation ignorés) : chèques préenregistrés
// qui le portent, ou message du règlement déjà encaissé avec ce n°. numero vide : rien à chercher.
const RIEN = { numero: '', cheques: [], dejaEncaisse: '' };
export const useChequeReconnu = (numero) => {
  const saisi = String(numero || '').trim();
  const [resultat, setResultat] = useState(RIEN);
  useEffect(() => {
    if (!saisi) { setResultat(RIEN); return undefined; }
    let annule = false;
    const minuterie = setTimeout(() => {
      financeApi.chequesCommission({ numero: saisi })
        .then((r) => { if (!annule) setResultat({ numero: saisi, cheques: r.Cheques || [], dejaEncaisse: r.DejaEncaisse || '' }); })
        // Recherche impossible : la saisie continue, le serveur reconnaît le chèque à l'enregistrement
        .catch(() => { if (!annule) setResultat({ ...RIEN, numero: saisi }); });
    }, 300);
    return () => { annule = true; clearTimeout(minuterie); };
  }, [saisi]);
  const aJour = resultat.numero === saisi;
  return { ...(aJour ? resultat : RIEN), enCours: Boolean(saisi) && !aJour };
};
