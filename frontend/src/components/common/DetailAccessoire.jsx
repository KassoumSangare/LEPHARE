import React, { useEffect, useRef, useState } from 'react';
import { Receipt } from 'lucide-react';
import { accessoiresApi } from '../../api/endpoints';
import { Modal } from './Modal';

const montant = (v) => `${Math.round(Number(v) || 0).toLocaleString('fr-FR')} F`;
const dateFr = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '');

/**
 * Accessoire du barème daté de la compagnie, calculé par le serveur (POST /api/accessoires/calcul/) et tenu à jour avec
 * l'affaire. null tant qu'il manque une donnée, en cas d'erreur, ou si la compagnie n'a pas de barème daté à la date d'effet :
 * l'écran garde alors son fonctionnement habituel. Aucune formule n'est refaite ici.
 */
export const useAccessoireBareme = ({ idCompagnie, idProduit, idOffre, primeNette, dateEffet, dateExpiration, vehicules, cas, unites, actif = true }) => {
  const [resultat, setResultat] = useState(null);
  const prime = Math.round(Number(primeNette) || 0);
  const complet = Boolean(actif && Number(idCompagnie) && Number(idProduit) && dateEffet && prime > 0);
  useEffect(() => {
    if (!complet) { setResultat(null); return undefined; }
    let encours = true;
    const minuteur = setTimeout(() => {
      accessoiresApi.calculer({
        IdCompagnie: Number(idCompagnie), IdProduit: Number(idProduit), IdOffre: Number(idOffre) || 0, PrimeNette: prime,
        DateEffet: dateEffet, DateExpiration: dateExpiration || null, Vehicules: Number(vehicules) || 1,
        Cas: cas || undefined, Unites: Number(unites) || 1,
      })
        .then((r) => { if (encours) setResultat(r?.BaremeDate ? r : null); })
        .catch(() => { if (encours) setResultat(null); });
    }, 350);
    return () => { encours = false; clearTimeout(minuteur); };
  }, [complet, idCompagnie, idProduit, idOffre, prime, dateEffet, dateExpiration, vehicules, cas, unites]);
  return resultat;
};

/**
 * Accessoire proposé d'office dans un champ de saisie : il suit le barème tant que la personne n'a pas mis son propre
 * montant. initial : montant déjà enregistré (devis rouvert), gardé tel quel.
 */
export const useAccessoirePropose = (bareme, valeur, setValeur) => {
  const dernier = useRef(null);
  const total = bareme ? Math.round(Number(bareme.Total) || 0) : null;
  useEffect(() => {
    if (total === null) return;
    const actuel = valeur === '' || valeur === null || valeur === undefined ? null : Math.round(Number(String(valeur).replace(/\s/g, '')) || 0);
    if (actuel === null || actuel === dernier.current) setValeur(total);
    dernier.current = total;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [total]);
};

/** Bouton « Détail » d'un accessoire : branche, tranche, formule et résultat du barème, dans une petite fenêtre. */
export const DetailAccessoire = ({ detail, retenu, style }) => {
  const [ouvert, setOuvert] = useState(false);
  if (!detail) return null;
  const modifie = retenu !== undefined && retenu !== null && Math.round(Number(retenu)) !== Math.round(Number(detail.Total));
  const lignes = [
    ['Branche', detail.Branche], ['Tranche', detail.Tranche], ['Durée', detail.Duree], ['Formule', detail.Formule],
  ].filter(([, v]) => v);
  return (
    <>
      <button type="button" className="da-bouton" style={style} onClick={() => setOuvert(true)} title="Détail de l'accessoire" aria-label="Détail de l'accessoire">
        <Receipt size={13} /> Détail
      </button>
      {/* Phrase neutre, jamais le libellé interne du barème (validation, source) saisi dans l'administration */}
      <Modal isOpen={ouvert} onClose={() => setOuvert(false)} title="Accessoire"
        subtitle={detail.DateEffetBareme ? `Barème d'accessoires de la compagnie en vigueur depuis le ${dateFr(detail.DateEffetBareme)}` : "Barème d'accessoires de la compagnie"}
        maxWidth="440px">
        <dl className="da-detail">
          {lignes.map(([libelle, valeur]) => <div key={libelle}><dt>{libelle}</dt><dd>{valeur}</dd></div>)}
          <div className="da-total"><dt>Résultat</dt><dd>{montant(detail.Total)}</dd></div>
          {modifie && <div className="da-retenu"><dt>Montant retenu</dt><dd>{montant(retenu)}</dd></div>}
        </dl>
      </Modal>
    </>
  );
};
