import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, Loader2, PlugZap, RefreshCw } from 'lucide-react';
import { customerApi, nsiaApi } from '../../../../api/endpoints';
import { StatusBadge } from '../../../../components/common/StatusBadge';
import { estSaisieReprise } from '../../../../utils/navigationDevis';
import { Bandeau, aujourdhuiIso, ecartFr, etatErreur, montantFr, normaliser } from './CotationNsia';

/* =========================================================================
   Devis Voyage par NSIA (nsia/voyage.py, partenaire Cover-Edge) : « NSIA fait la loi ». Devis Voyage d'une affaire
   nouvelle chez NSIA : le devis est demandé à NSIA dès que le voyage est saisi (catégorie et destination NSIA d'après
   la formule, l'offre et la zone OREOLE), puis à chaque changement. NSIA propose des produits ; celui de l'offre OREOLE
   est retenu d'office et son prix remplace la grille. Passerelle fermée, en panne, écritures non permises ou prix
   illisible : grille OREOLE, signalée.
   ========================================================================= */

const MONDE = ['MONDE', 'MONDE_ENTIER', 'WORLDWIDE'];

// Catégorie NSIA d'après la formule et l'offre OREOLE (STANDARD, ETUDIANT, Pèlerinage)
const suggererCategorie = (categories, texte) => {
  const t = normaliser(texte);
  const trouver = (debut) => categories.find((c) => normaliser(c).startsWith(debut));
  if (/ETUDIANT/.test(t) && trouver('ETUDIANT')) return trouver('ETUDIANT');
  if (/PELERIN/.test(t) && trouver('PELERIN')) return trouver('PELERIN');
  return trouver('STANDARD') || categories[0] || '';
};

// Destination NSIA d'après l'offre et la zone OREOLE (SCHENGEN, AFRIQUE, MONDE…), sinon celle de la filiale
const suggererDestination = (destinations, texte, defaut) => {
  const t = ` ${normaliser(texte)} `;
  const parmi = (valeurs) => valeurs.find((v) => destinations.includes(v));
  if (/ SCHENGEN | EUROPE /.test(t) && parmi(['SCHENGEN'])) return 'SCHENGEN';
  if (/ AFRIQUE /.test(t) && parmi(['AFRIQUE'])) return 'AFRIQUE';
  if (/ MONDE | MONDIAL | WORLD/.test(t) && parmi(MONDE)) return parmi(MONDE);
  return destinations.includes(defaut) ? defaut : destinations[0] || '';
};

// Monde entier : NSIA ne couvre que le monde entier hors pays de résidence (plans « Worldwide excluding country of residence »)
const LIBELLES_DESTINATION = Object.fromEntries(MONDE.map((code) => [code, 'MONDE ENTIER HORS PAYS DE RÉSIDENCE']));
export const libelleDestination = (code) => LIBELLES_DESTINATION[String(code || '').toUpperCase()] || code;

const dateHeureFr = (iso) => {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return '';
  return `${d.toLocaleDateString('fr-FR')} à ${d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' }).replace(':', ' h ')}`;
};

const joursEntre = (debut, fin) => {
  if (!debut || !fin) return null;
  const [a, b] = [debut, fin].map((d) => Date.UTC(...String(d).slice(0, 10).split('-').map((x, i) => Number(x) - (i === 1 ? 1 : 0))));
  return Math.round((b - a) / 86400000) + 1;
};
const ageAuJour = (naissance) => {
  if (!naissance) return null;
  const [n, t] = [new Date(naissance), new Date()];
  return t.getFullYear() - n.getFullYear() - ((t.getMonth() < n.getMonth() || (t.getMonth() === n.getMonth() && t.getDate() < n.getDate())) ? 1 : 0);
};

/**
 * État du devis Voyage NSIA de la saisie. `concerne` : compagnie NSIA, affaire nouvelle (hors reprise). Rend les montants
 * que l'écran applique, ce que le panneau montre et ce qui retient l'enregistrement (bloquant, attente).
 */
export const useCotationVoyageNsia = ({
  concerne, iddevis, dateDepart, dateRetour, dateNaissance, formuleOreole, offreOreole, zoneOreole, bareme,
}) => {
  const { pathname } = useLocation();
  const actif = Boolean(concerne) && !estSaisieReprise(pathname);
  const [preparation, setPreparation] = useState(null);
  const [categorie, setCategorie] = useState('');
  const [destination, setDestination] = useState('');
  const [cotation, setCotation] = useState(null);
  const [etat, setEtat] = useState({ etat: 'attente', message: '' });
  const [enCours, setEnCours] = useState(false);
  const [produitEnCours, setProduitEnCours] = useState(false);
  const [signatureTraitee, setSignatureTraitee] = useState(null);
  const [signatureCotee, setSignatureCotee] = useState(null);
  const [rechargement, setRechargement] = useState(0);
  const choisiRef = useRef({ categorie: false, destination: false });
  const devisChargeRef = useRef(null);

  // Catégories, destinations et limites des plans NSIA
  useEffect(() => {
    if (!actif) { setPreparation(null); return undefined; }
    let vivant = true;
    nsiaApi.preparationVoyage()
      .then((r) => { if (vivant) setPreparation(r); })
      .catch((e) => { if (vivant) setPreparation({ applicable: false, panne: true, raison: etatErreur(e).message }); });
    return () => { vivant = false; };
  }, [actif, rechargement]);
  const applicable = actif && Boolean(preparation?.applicable);
  const categories = useMemo(() => preparation?.categories || [], [preparation]);
  // Destinations que couvrent les plans NSIA de la catégorie (ETUDIANT et Pèlerinage : monde entier seul en Côte d'Ivoire)
  const destinations = useMemo(
    () => preparation?.destinations_par_categorie?.[categorie] || preparation?.destinations || [],
    [preparation, categorie],
  );

  // Devis rouvert : son devis NSIA (catégorie, destination et produit repris)
  useEffect(() => {
    if (!actif || !iddevis || devisChargeRef.current === iddevis) return;
    devisChargeRef.current = iddevis;
    nsiaApi.cotationVoyageDuDevis(iddevis).then((r) => {
      const c = r?.cotation;
      if (!c) return;
      setCotation(c);
      if (c.categorie_voyage) { setCategorie(c.categorie_voyage); choisiRef.current.categorie = true; }
      if (c.destination) { setDestination(c.destination); choisiRef.current.destination = true; }
    }).catch(() => {});
  }, [actif, iddevis]);

  // Catégorie et destination proposées d'après la saisie OREOLE tant que l'utilisateur ne les a pas choisies
  useEffect(() => {
    if (!applicable) return;
    if (!(choisiRef.current.categorie && categories.includes(categorie))) {
      setCategorie(suggererCategorie(categories, `${formuleOreole || ''} ${offreOreole || ''}`));
    }
    if (!(choisiRef.current.destination && destinations.includes(destination))) {
      setDestination(suggererDestination(destinations, `${offreOreole || ''} ${zoneOreole || ''}`, preparation?.destination_defaut));
    }
  }, [applicable, categories, categorie, destinations, formuleOreole, offreOreole, zoneOreole]); // eslint-disable-line react-hooks/exhaustive-deps

  // Contrôles faits avant d'appeler NSIA (le serveur les refait) : date de départ, âge et durée admis par les plans
  const limites = preparation?.limites?.[categorie]?.[destination] || {};
  const age = ageAuJour(dateNaissance);
  const jours = joursEntre(dateDepart, dateRetour);
  const horsPlan = !applicable ? ''
    : dateDepart && String(dateDepart).slice(0, 10) < aujourdhuiIso() ? 'La date de départ ne peut pas précéder aujourd\'hui pour NSIA.'
      : age !== null && limites.age_max != null && age > limites.age_max ? `NSIA n'assure pas ce voyage au-delà de ${limites.age_max} ans (voyageur de ${age} ans).`
        : jours !== null && limites.jours_max != null && jours > limites.jours_max ? `NSIA n'assure pas ce voyage au-delà de ${limites.jours_max} jours (${jours} jours).`
          : '';

  const demande = useMemo(() => {
    if (!applicable || !categorie || !destination || !dateDepart || !dateRetour || !dateNaissance || (jours !== null && jours < 1)) return null;
    return {
      categorie, destination, date_depart: String(dateDepart).slice(0, 10), date_retour: String(dateRetour).slice(0, 10),
      date_naissance: String(dateNaissance).slice(0, 10),
    };
  }, [applicable, categorie, destination, dateDepart, dateRetour, dateNaissance, jours]);
  // Le numéro du devis OREOLE n'entre pas dans la signature : l'enregistrement ne redemande pas un devis à NSIA
  const signature = demande ? JSON.stringify(demande) : '';

  const lancer = useCallback(async () => {
    if (!demande) return;
    const signatureDemande = signature;
    setEnCours(true);
    setSignatureTraitee(signatureDemande);
    try {
      const r = await nsiaApi.coterVoyage({
        ...demande, iddevis: iddevis || null, police: cotation?.police || '', offre_oreole: offreOreole || '',
        bareme: bareme ? { prime_nette: bareme.primeNette, accessoire: bareme.accessoire, taxe: bareme.taxe, prime_ttc: bareme.primeTtc } : null,
      });
      setCotation(r.cotation);
      setSignatureCotee(signatureDemande);
      setEtat({ etat: 'cotee', message: '' });
    } catch (e) {
      setSignatureCotee(null);
      setEtat(etatErreur(e));
    } finally {
      setEnCours(false);
    }
  }, [demande, signature, cotation, offreOreole, bareme, iddevis]);

  // Devis demandé à NSIA dès que le voyage est saisi, puis à chaque changement (un appel à la fois)
  const lancerRef = useRef(lancer);
  lancerRef.current = lancer;
  const pret = Boolean(demande) && !horsPlan;
  useEffect(() => {
    if (!pret || enCours || signature === signatureTraitee) return undefined;
    const minuterie = setTimeout(() => lancerRef.current(), 1200);
    return () => clearTimeout(minuterie);
  }, [pret, signature, enCours, signatureTraitee]);

  const cotee = applicable && etat.etat === 'cotee' && Boolean(cotation) && signatureCotee === signature;
  const prixLisible = Number(cotation?.prime_ttc) > 0;
  const active = cotee && prixLisible && !cotation?.expire;
  const attente = (actif && !preparation) || (applicable && pret && (enCours || signature !== signatureTraitee));
  // Panne, passerelle fermée ou prix illisible : grille OREOLE, signalée
  const panne = actif && !applicable && preparation
    ? (preparation.raison || 'Passerelle NSIA indisponible.')
    : applicable && etat.etat === 'panne' ? etat.message
      : cotee && !prixLisible ? 'NSIA n\'a pas donné de prix lisible pour ce voyage.'
        : '';
  // Enregistrement retenu tant que NSIA n'a pas coté le voyage (hors plan, données refusées, devis expiré)
  const bloquant = !applicable || active || panne ? ''
    : !categorie || !destination ? 'Choisissez la catégorie et la destination NSIA.'
      : horsPlan || (['donnees', 'refus'].includes(etat.etat) ? etat.message : '')
        || (cotee && cotation?.expire
          ? `Devis NSIA expiré${dateHeureFr(cotation.expire_le) ? ` le ${dateHeureFr(cotation.expire_le)}` : ''} : recotez le voyage.`
          : '');

  const montants = active ? {
    primeNette: Number(cotation.prime_nette) || 0,
    accessoire: Number(cotation.accessoires) || 0,
    taxe: Number(cotation.taxes) || 0,
    primeTtc: Number(cotation.prime_ttc) || 0,
  } : null;

  // Autre produit du même devis NSIA (sans nouvel appel à NSIA)
  const choisirProduit = useCallback(async (code) => {
    if (!cotation?.id || !code || code === cotation.produit_retenu) return;
    setProduitEnCours(true);
    try {
      const r = await nsiaApi.choisirProduitVoyage(cotation.id, code, iddevis || null);
      setCotation(r.cotation);
    } catch (e) {
      setEtat(etatErreur(e));
    } finally {
      setProduitEnCours(false);
    }
  }, [cotation, iddevis]);

  // Devis enregistré : devis NSIA rattaché et son prix imposé par le serveur, avec la TTC de la grille pour l'écart
  const rattacher = useCallback(async (iddevisEnregistre) => {
    if (!active || !cotation?.id || !iddevisEnregistre) return null;
    const ttcGrille = Math.round(Number(bareme?.primeTtc) || 0) || null;
    const r = await nsiaApi.rattacherVoyage(cotation.id, iddevisEnregistre, ttcGrille);
    setCotation(r.cotation);
    return r.cotation;
  }, [active, cotation, bareme]);

  return {
    environnement: cotation?.environnement || preparation?.environnement || '',
    actif, applicable, preparation, categories, destinations, categorie, destination, cotation, etat, enCours, produitEnCours,
    attente, active, cotee, montants, bloquant, panne, horsPlan, limites,
    baremeTtc: Math.round(Number(bareme?.primeTtc) || 0) || null,
    choisirCategorie: (c) => { choisiRef.current.categorie = true; setCategorie(c); },
    choisirDestination: (d) => { choisiRef.current.destination = true; setDestination(d); },
    choisirProduit,
    recoter: () => { if (!preparation?.applicable) setRechargement((n) => n + 1); setSignatureTraitee(null); },
    rattacher,
  };
};

/** État du devis Voyage NSIA : appliqué, en cours, à reprendre ou grille OREOLE (panne, prix illisible). */
export const EtatCotationVoyageNsia = ({ nsia }) => {
  if (!nsia?.actif) return null;
  const { cotation, active, attente, panne, bloquant, applicable } = nsia;
  const recoter = !nsia.enCours && !nsia.horsPlan && (
    <button type="button" className="btn btn-secondary" onClick={nsia.recoter} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
      <RefreshCw size={14} /> Recoter
    </button>
  );
  if (panne) {
    return <Bandeau ton="panne" icone={AlertTriangle} titre="Cotation NSIA non disponible : devis calculé à la grille OREOLE." action={recoter}>{panne}</Bandeau>;
  }
  if (!applicable) return <Bandeau ton="neutre" icone={PlugZap} titre="Cotation NSIA en préparation…" />;
  if (attente) return <Bandeau ton="neutre" icone={RefreshCw} titre="Cotation NSIA en cours…" />;
  if (bloquant) return <Bandeau ton="alerte" icone={AlertTriangle} titre="Cotation NSIA à reprendre" action={applicable && recoter}>{bloquant}</Bandeau>;
  if (active) {
    return (
      <Bandeau ton="succes" icone={CheckCircle2} titre={`Prix NSIA appliqué : ${cotation.libelle_offre || cotation.offre || 'produit NSIA'}`} action={recoter}>
        {`Prime nette ${montantFr(cotation.prime_nette)}, accessoire ${montantFr(cotation.accessoires)}, taxe ${montantFr(cotation.taxes)}, `
          + `TTC ${montantFr(cotation.prime_ttc)}.`
          + (nsia.baremeTtc ? ` Grille OREOLE ${montantFr(nsia.baremeTtc)}, écart ${ecartFr(Number(cotation.prime_ttc) - nsia.baremeTtc)}.` : '')}
      </Bandeau>
    );
  }
  return null;
};

/** Choix propres à NSIA (catégorie, destination, produit) et état du devis NSIA. */
const EMAIL_VALIDE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const chiffres = (valeur) => String(valeur || '').replace(/\D/g, '');

/**
 * E-mail et téléphone du voyageur exigés par NSIA à la souscription (nsia/voyage.py) : demandés ici quand sa fiche n'en a
 * pas, et enregistrés sur la fiche du client, plutôt qu'un refus à la confirmation du devis.
 */
export const ComplementVoyageurNsia = ({ nsia, voyageur, onMisAJour }) => {
  const [email, setEmail] = useState('');
  const [telephone, setTelephone] = useState('');
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState('');
  const idClient = Number(voyageur?.IdClient) || 0;
  useEffect(() => { setEmail(''); setTelephone(''); setErreur(''); }, [idClient]);
  if (!nsia?.actif || !idClient) return null;
  const sansEmail = !String(voyageur.Email || '').trim();
  const sansTelephone = chiffres(voyageur.Telephone).length < 8;
  if (!sansEmail && !sansTelephone) return null;

  const enregistrer = async () => {
    if (sansEmail && !EMAIL_VALIDE.test(email.trim())) { setErreur('Saisissez une adresse e-mail valide.'); return; }
    if (sansTelephone && chiffres(telephone).length < 8) { setErreur('Saisissez un numéro de téléphone d\'au moins 8 chiffres.'); return; }
    setEnCours(true);
    setErreur('');
    const champs = {
      ...(sansEmail ? { Email: email.trim() } : {}),
      ...(sansTelephone ? { Mobile: telephone.trim() } : {}),
    };
    try {
      await customerApi.patchClient(idClient, champs);
      onMisAJour({ ...voyageur, ...(sansEmail ? { Email: champs.Email } : {}), ...(sansTelephone ? { Telephone: champs.Mobile } : {}) });
    } catch (e) {
      const corps = e?.response?.data || {};
      setErreur(corps.error || corps.detail || corps.Email?.[0] || 'Fiche du client non modifiée.');
    } finally {
      setEnCours(false);
    }
  };

  const manque = [sansEmail && 'e-mail', sansTelephone && 'téléphone'].filter(Boolean).join(' et ');
  return (
    <div style={{ marginBottom: '1rem' }}>
      <Bandeau ton="alerte" icone={AlertTriangle} titre={`${manque.charAt(0).toUpperCase()}${manque.slice(1)} du voyageur exigé${sansEmail && sansTelephone ? 's' : ''} par NSIA`}>
        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', alignItems: 'flex-end', marginTop: '0.4rem' }}>
          {sansEmail && (
            <input type="email" className="form-control" style={{ width: 'auto', minWidth: 230 }} placeholder="E-mail"
              aria-label="E-mail du voyageur" value={email} onChange={(e) => setEmail(e.target.value)} />
          )}
          {sansTelephone && (
            <input type="tel" className="form-control" style={{ width: 'auto', minWidth: 170 }} placeholder="Téléphone"
              aria-label="Téléphone du voyageur" value={telephone} onChange={(e) => setTelephone(e.target.value)} />
          )}
          <button type="button" className="btn btn-secondary" onClick={enregistrer} disabled={enCours}
            style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            {enCours ? <Loader2 size={14} className="spin" /> : <CheckCircle2 size={14} />} Enregistrer sur la fiche
          </button>
        </div>
        {erreur && <div role="alert" style={{ marginTop: '0.35rem', color: '#dc2626' }}>{erreur}</div>}
      </Bandeau>
    </div>
  );
};

export const PanneauCotationVoyageNsia = ({ nsia }) => {
  if (!nsia?.actif) return null;
  const { applicable, categories, destinations, categorie, destination, cotation } = nsia;
  // Produits du devis NSIA de la saisie en cours seulement (autre catégorie ou destination : devis à refaire)
  const produits = nsia.cotee ? (cotation?.produits || []).filter((p) => p.code) : [];
  return (
    <div className="glass-panel" style={{ padding: '1rem 1.1rem', borderRadius: 12, display: 'flex', flexDirection: 'column', gap: '0.85rem', marginBottom: '1rem' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 800, color: '#2563eb', textTransform: 'uppercase', fontSize: '0.85rem', letterSpacing: '0.04em' }}>
        <PlugZap size={16} /> Cotation NSIA
        {nsia.environnement === 'recette' && <StatusBadge label="Recette" color="amber" />}
      </div>
      <EtatCotationVoyageNsia nsia={nsia} />
      {applicable && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '0.75rem' }}>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label">Catégorie NSIA</label>
            <select className="form-control" value={categorie} onChange={(e) => nsia.choisirCategorie(e.target.value)}>
              {!categorie && <option value="">Choisir</option>}
              {categories.map((c) => <option key={c} value={c}>{c.toUpperCase()}</option>)}
            </select>
          </div>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label">Destination NSIA</label>
            <select className="form-control" value={destination} onChange={(e) => nsia.choisirDestination(e.target.value)}>
              {!destination && <option value="">Choisir</option>}
              {destinations.map((d) => <option key={d} value={d}>{libelleDestination(d)}</option>)}
            </select>
          </div>
          {produits.length > 0 && (
            <div className="form-group" style={{ margin: 0 }}>
              <label className="form-label">Produit NSIA</label>
              <select className="form-control" value={cotation.produit_retenu || ''} disabled={nsia.produitEnCours || nsia.enCours}
                onChange={(e) => nsia.choisirProduit(e.target.value)}>
                {!cotation.produit_retenu && <option value="">Choisir</option>}
                {produits.map((p) => (
                  <option key={p.reference || p.code} value={p.code} disabled={p.prime_ttc == null}>
                    {`${p.libelle || p.code}${p.prime_ttc != null ? ` - ${montantFr(p.prime_ttc)}` : ' - indisponible'}`}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default PanneauCotationVoyageNsia;
