import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, PlugZap, RefreshCw } from 'lucide-react';
import { configRefApi, customerApi, nsiaApi } from '../../../../api/endpoints';
import { MontantSaisi } from '../../../../components/common/MontantSaisi';
import { StatusBadge } from '../../../../components/common/StatusBadge';
import { estSaisieReprise } from '../../../../utils/navigationDevis';
import { qualitesSelonPersonne } from '../../../../utils/clientUtils';

/* =========================================================================
   Cotation Auto par NSIA EVO (nsia/auto.py) : « NSIA fait la loi ». Devis mono d'une affaire nouvelle chez NSIA, dans
   une catégorie cotée par la passerelle : le prix est demandé à NSIA dès que la saisie est complète, puis à chaque
   modification, sur le même devis NSIA. Passerelle en panne, fermée ou écritures non permises : barème OREOLE, signalé.
   ========================================================================= */

export const normaliser = (texte) => String(texte || '')
  .normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
  .toUpperCase().replace(/[^A-Z0-9]+/g, ' ').trim();

// Offre OREOLE → offre NSIA : libellé NSIA le plus long contenu dans celui d'OREOLE (« OFFRE AUTOMOBILE TIERS SIMPLE+SR »
// → TIERS SIMPLE), après les équivalences de noms
const EQUIVALENCES = [['TOUS RISQUES', 'TOUS DOMMAGES'], ['TIERCE COLLISION', 'DOMMAGES COLLISION']];
export const suggererOffre = (offres, libelleOreole) => {
  let cible = ` ${normaliser(libelleOreole)} `;
  EQUIVALENCES.forEach(([oreole, nsia]) => { cible = cible.replace(` ${oreole} `, ` ${nsia} `); });
  return [...(offres || [])]
    .filter((o) => cible.includes(` ${normaliser(o.libelle)} `))
    .sort((a, b) => normaliser(b.libelle).length - normaliser(a.libelle).length)[0]?.code || '';
};

// Modèle saisi dans OREOLE → modèle NSIA de la marque : même libellé, sinon libellé NSIA le plus long qu'il contient
export const suggererModele = (options, modeleOreole) => {
  const cible = normaliser(modeleOreole);
  if (!cible) return '';
  const exact = options.find((o) => normaliser(o.libelle) === cible);
  if (exact) return exact.code;
  return [...options]
    .filter((o) => normaliser(o.libelle) && ` ${cible} `.includes(` ${normaliser(o.libelle)} `))
    .sort((a, b) => normaliser(b.libelle).length - normaliser(a.libelle).length)[0]?.code || '';
};

const NEUTRES = ['NEANT', 'NON', 'AUCUN', 'AUCUNE'];
const optionNeutre = (options) => options.find((o) => NEUTRES.includes(normaliser(o.libelle)))?.code;
const optionActive = (options) => options.find((o) => !NEUTRES.includes(normaliser(o.libelle)))?.code;

// Valeur par défaut d'un champ NSIA : son code (NSIA la donne parfois en libellé, « ESSENTIEL ») ; une valeur absente de
// la liste (INDIVIDUELLE CHAUFFEUR : « NON » pour OP1 / OP2) cède la place à l'option neutre ; option unique
export const valeurParDefaut = (champ) => {
  const options = champ.options || [];
  if (!options.length) return champ.defaut;
  if (options.some((o) => o.code === champ.defaut)) return champ.defaut;
  const parLibelle = options.find((o) => normaliser(o.libelle) === normaliser(champ.defaut));
  if (champ.defaut !== '' && parLibelle) return parLibelle.code;
  if (champ.defaut !== '') return optionNeutre(options) || '';
  return options.length === 1 ? options[0].code : '';
};

// Mots significatifs d'un libellé (« PROTECTION DU CONDUCTEUR » et « PROTECTION CONDUCTEUR » se valent)
const mots = (texte) => normaliser(String(texte || '').replace(/\+/g, ' PLUS ')).split(' ').filter((m) => m.length > 2);
const contientMots = (texte, cherches) => {
  const presents = new Set(mots(texte));
  return cherches.length > 0 && cherches.every((m) => presents.has(m));
};
const ROMAINS = { I: 1, II: 2, III: 3, IV: 4, V: 5, VI: 6, VII: 7, VIII: 8, IX: 9 };

/**
 * Choix NSIA repris de la saisie LE PHARE, pour garder le même parcours : formule de sécurité routière (FORMULE I à IX
 * = OPTION 1 à 9, mêmes capitaux), assistance (mêmes noms), NSIA AUTO +, système de sécurité (alarme, GPS) et garanties
 * cochées dans l'offre (recours anticipé, recours express, protection du conducteur, individuelle chauffeur).
 */
export const choixDeLePhare = (champs, lephare) => {
  const derives = {};
  champs.forEach((c) => {
    const options = c.options || [];
    if (!options.length) return;
    if (c.variable === 'optionPersonnesTransportee') {
      const libelle = normaliser(lephare.formuleSecurite);
      const romain = libelle.match(/FORMULE ([IVX]+)\b/)?.[1];
      const valeur = !libelle || /AUCUN/.test(libelle) ? optionNeutre(options)
        : romain && options.find((o) => o.code === String(ROMAINS[romain]))?.code;
      if (valeur) derives[c.variable] = valeur;
    } else if (c.variable === 'Assistance') {
      const libelle = normaliser(String(lephare.assistance || '').replace(/\+/g, ' PLUS '));
      const valeur = !libelle || /AUCUN/.test(libelle) ? optionNeutre(options)
        : [...options].filter((o) => !NEUTRES.includes(normaliser(o.libelle)))
          .filter((o) => contientMots(libelle, mots(o.libelle)))
          .sort((a, b) => mots(b.libelle).length - mots(a.libelle).length)[0]?.code;
      if (valeur) derives[c.variable] = valeur;
    } else if (c.variable === 'nsiaautoplus') {
      derives[c.variable] = (lephare.nsiaAutoPlus ? optionActive(options) : optionNeutre(options)) || derives[c.variable];
    } else if (c.variable === 'Alarme' || c.variable === 'Gps') {
      const present = contientMots(lephare.systemeSecurite, [c.variable === 'Alarme' ? 'ALARME' : 'GPS']);
      const valeur = present ? optionActive(options) : optionNeutre(options);
      if (valeur) derives[c.variable] = valeur;
    } else if (c.garantie && optionNeutre(options) && optionActive(options)) {
      // Garantie optionnelle de NSIA : cochée dans l'offre LE PHARE ou non
      const cherches = mots(c.libelle);
      const acquise = (lephare.garanties || []).some((g) => g.acquise && contientMots(g.nom, cherches));
      derives[c.variable] = acquise ? optionActive(options) : optionNeutre(options);
    }
  });
  return derives;
};

// Catégories cotées par la passerelle (nsia/auto.py, CATEGORIES) ; la 204 relève du Pool TPV
export const CATEGORIES_NSIA = ['201', '202', '203', '205', '207', '208', '209', '210', '212'];

export const montantFr = (valeur) => `${Math.round(Number(valeur) || 0).toLocaleString('fr-FR')} F`;
export const ecartFr = (valeur) => `${Number(valeur) > 0 ? '+ ' : Number(valeur) < 0 ? '− ' : ''}${montantFr(Math.abs(Number(valeur) || 0))}`;

// Date du jour du poste (AAAA-MM-JJ) : NSIA refuse une date d'effet antérieure au jour (guide de la passerelle)
export const aujourdhuiIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
export const DATE_EFFET_PASSEE = 'La date d\'effet ne peut pas précéder aujourd\'hui pour NSIA.';

// Réponse d'erreur de nsia/views.py (_erreur_cotation) → état de l'écran
export const etatErreur = (e) => {
  const code = e?.response?.data?.code;
  const message = e?.response?.data?.error || e?.message || 'NSIA ne répond pas.';
  if (code === 'donnees') return { etat: 'donnees', message };
  if (code === 'refus') return { etat: 'refus', message };
  if (code === 'bloque') return { etat: 'panne', message };
  return { etat: 'panne', message: code === 'indisponible' ? message : `NSIA ne répond pas (${message}).` };
};

/**
 * État de la cotation NSIA du devis en saisie. `concerne` : devis mono d'une affaire nouvelle chez NSIA (hors reprise,
 * renouvellement, incorporation). Rend ce que l'écran Auto applique (montants), affiche (panneau) et contrôle avant
 * l'enregistrement (bloquant, enCours).
 */
export const useCotationNsia = ({
  concerne, categorie, idclient, idmarque, iddevis, vehicule, periode, nsiaAutoPlus, modeleOreole, offreOreole,
  formuleSecurite, assistance, systemeSecurite, garantiesLePhare, baremeOreole,
}) => {
  const { pathname } = useLocation();
  const actif = Boolean(concerne) && !estSaisieReprise(pathname) && CATEGORIES_NSIA.includes(String(categorie || ''));
  const [preparation, setPreparation] = useState(null);
  const [offre, setOffre] = useState('');
  const [garanties, setGaranties] = useState([]);
  const [choix, setChoix] = useState({});
  const [cotation, setCotation] = useState(null);
  const [etat, setEtat] = useState({ etat: 'attente', message: '' });
  const [enCours, setEnCours] = useState(false);
  const [signatureTraitee, setSignatureTraitee] = useState(null);
  const [signatureCotee, setSignatureCotee] = useState(null);
  const [rechargement, setRechargement] = useState(0);
  const [qualites, setQualites] = useState([]);
  const [civilite, setCivilite] = useState({ enCours: false, erreur: '' });
  const offreChoisieRef = useRef(false);
  const devisChargeRef = useRef(null);

  // Devis rouvert : sa cotation NSIA (même devis NSIA aux recalculs, choix repris)
  useEffect(() => {
    if (!actif || !iddevis || devisChargeRef.current === iddevis) return;
    devisChargeRef.current = iddevis;
    nsiaApi.cotationDuDevis(iddevis).then((r) => {
      const c = r?.cotation;
      if (!c) return;
      setCotation(c);
      setOffre(c.offre);
      offreChoisieRef.current = true;
      setChoix(c.choix?.champs || {});
      setGaranties(c.choix?.garanties || []);
    }).catch(() => {});
  }, [actif, iddevis]);

  // Offres et champs NSIA de la catégorie (et modèles de la marque)
  useEffect(() => {
    if (!actif) { setPreparation(null); return undefined; }
    let vivant = true;
    const minuterie = setTimeout(() => {
      nsiaApi.preparationAuto({ categorie, idclient: idclient || undefined, idmarque: idmarque || undefined })
        .then((r) => { if (vivant) setPreparation({ ...r, pour: idclient || null }); })
        .catch((e) => { if (vivant) setPreparation({ applicable: false, panne: true, raison: etatErreur(e).message, pour: idclient || null }); });
    }, 300);
    return () => { vivant = false; clearTimeout(minuterie); };
  }, [actif, categorie, idclient, idmarque, rechargement]);

  const applicable = actif && Boolean(preparation?.applicable);
  // Préparation faite pour le souscripteur affiché (type de personne, civilité)
  const prepare = Boolean(preparation) && (preparation.pour ?? null) === (idclient || null);
  const civiliteManquante = applicable && prepare && Boolean(idclient) && Boolean(preparation?.civilite_manquante);

  // Civilités et types d'entreprise proposés quand la fiche du souscripteur n'en a pas
  useEffect(() => {
    if (!civiliteManquante || qualites.length) return;
    configRefApi.getQualites().then((liste) => setQualites(Array.isArray(liste) ? liste : [])).catch(() => {});
  }, [civiliteManquante, qualites.length]);
  const offres = useMemo(() => preparation?.offres || [], [preparation]);
  const champs = useMemo(() => preparation?.champs || [], [preparation]);
  const offreNsia = offres.find((o) => o.code === offre) || null;

  // Offre proposée d'après celle d'OREOLE tant que l'utilisateur n'en a pas choisi une
  useEffect(() => {
    if (!applicable) return;
    if (offreChoisieRef.current && offres.some((o) => o.code === offre)) return;
    setOffre(suggererOffre(offres, offreOreole));
  }, [applicable, offres, offreOreole]); // eslint-disable-line react-hooks/exhaustive-deps

  // Valeurs par défaut des champs NSIA, modèle d'après celui saisi
  useEffect(() => {
    if (!applicable) return;
    setChoix((avant) => {
      const suivant = { ...avant };
      champs.forEach((c) => {
        const codes = (c.options || []).map((o) => o.code);
        const valable = suivant[c.variable] !== undefined && (!codes.length || codes.includes(suivant[c.variable]));
        if (c.variable === 'modele' && !valable) suivant.modele = suggererModele(c.options || [], modeleOreole) || valeurParDefaut(c);
        else if (!valable) suivant[c.variable] = valeurParDefaut(c);
      });
      return suivant;
    });
  }, [applicable, champs, modeleOreole]);

  // Choix tirés de la saisie LE PHARE : ils priment et ne sont pas redemandés dans le panneau
  const garantiesCochees = JSON.stringify((garantiesLePhare || []).map((g) => [g.nom, Boolean(g.acquise)]));
  const derives = useMemo(() => choixDeLePhare(champs, {
    formuleSecurite, assistance, systemeSecurite, nsiaAutoPlus, garanties: JSON.parse(garantiesCochees).map(([nom, acquise]) => ({ nom, acquise })),
  }), [champs, formuleSecurite, assistance, systemeSecurite, nsiaAutoPlus, garantiesCochees]);
  const choixEnvoyes = useMemo(() => ({ ...choix, ...derives }), [choix, derives]);
  const champsAChoisir = useMemo(() => champs.filter((c) => derives[c.variable] === undefined), [champs, derives]);

  const manquants = useMemo(() => (applicable
    ? champs.filter((c) => c.obligatoire && (choixEnvoyes[c.variable] === undefined || choixEnvoyes[c.variable] === '')).map((c) => c.libelle)
    : []), [applicable, champs, choixEnvoyes]);

  const demande = useMemo(() => {
    if (!applicable || !offre || !idclient) return null;
    return {
      categorie, idclient, iddevis: iddevis || null, offre, garanties: offreNsia?.combinaison ? garanties : [], choix: choixEnvoyes,
      vehicule, periode,
    };
  }, [applicable, offre, idclient, categorie, iddevis, offreNsia, garanties, choixEnvoyes, vehicule, periode]);
  const signature = demande ? JSON.stringify(demande) : '';

  const lancer = useCallback(async () => {
    if (!demande) return;
    const signatureDemande = signature;
    setEnCours(true);
    setSignatureTraitee(signatureDemande);
    try {
      const r = await nsiaApi.coterAuto({
        // Devis enregistré pendant la saisie : la cotation lui est rattachée, le recalcul se fait sur ce devis
        ...demande, iddevis: demande.iddevis || cotation?.iddevis || null,
        police: cotation?.police || '', identifiant_risque: cotation?.identifiant_risque || '',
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
  }, [demande, signature, cotation]);

  // Prix demandé à NSIA dès que la saisie est complète, puis à chaque changement (un appel à la fois)
  const lancerRef = useRef(lancer);
  lancerRef.current = lancer;
  // Date d'effet passée : rien n'est demandé à NSIA (nsia/auto.py la refuse aussi)
  const dateEffetPassee = applicable && Boolean(periode?.dateEffet) && String(periode.dateEffet).slice(0, 10) < aujourdhuiIso();
  const pret = Boolean(demande) && !manquants.length && prepare && !civiliteManquante && !dateEffetPassee;
  useEffect(() => {
    if (!pret || enCours || signature === signatureTraitee) return undefined;
    const minuterie = setTimeout(() => lancerRef.current(), 1200);
    return () => clearTimeout(minuterie);
  }, [pret, signature, enCours, signatureTraitee]);

  const active = applicable && etat.etat === 'cotee' && Boolean(cotation) && signatureCotee === signature;
  const attente = (actif && !prepare) || (applicable && pret && (enCours || signature !== signatureTraitee));
  // Enregistrement retenu tant que NSIA n'a pas coté la saisie (données à compléter, refus) ; panne : barème OREOLE
  const bloquant = !applicable || active || etat.etat === 'panne' ? ''
    : !idclient ? ''
      : civiliteManquante ? 'Renseignez la civilité du souscripteur.'
      : dateEffetPassee ? DATE_EFFET_PASSEE
      : !offre ? 'Choisissez l\'offre NSIA.'
        : manquants.length ? `À compléter pour la cotation NSIA : ${manquants.join(', ')}.`
        : ['donnees', 'refus'].includes(etat.etat) ? etat.message : '';
  const panne = actif && !applicable && preparation
    ? (preparation.raison || 'Passerelle NSIA indisponible.')
    : applicable && etat.etat === 'panne' ? etat.message : '';

  const montants = active ? {
    pn: Number(cotation.prime_nette) || 0,
    accessoire: Number(cotation.accessoires) || 0,
    taxe: Number(cotation.taxes) || 0,
    fga: Number(cotation.fga) || 0,
    cedeao: Number(cotation.cedeao) || 0,
    ttc: Number(cotation.prime_ttc) || 0,
  } : null;

  // Devis enregistré : cotation rattachée, avec la prime TTC du barème OREOLE de la même saisie (écart des fiches)
  const rattacher = useCallback(async (iddevisEnregistre) => {
    const bareme = Math.round(Number(baremeOreole) || 0) || null;
    if (!cotation?.id || !iddevisEnregistre) return;
    if (Number(cotation.iddevis) === Number(iddevisEnregistre) && (bareme === null || cotation.bareme_oreole === bareme)) return;
    try {
      const r = await nsiaApi.rattacherCotation(cotation.id, iddevisEnregistre, bareme);
      setCotation(r.cotation);
    } catch (e) {
      console.warn('Cotation NSIA non rattachée au devis', e);
    }
  }, [cotation, baremeOreole]);

  // Civilité choisie sur l'écran du devis : enregistrée sur la fiche du client (droit « Modifier un client »), puis cotation
  const enregistrerCivilite = useCallback(async (idqualite) => {
    const qualite = qualites.find((q) => Number(q.IdQualite) === Number(idqualite));
    if (!qualite || !idclient) return;
    setCivilite({ enCours: true, erreur: '' });
    try {
      await customerApi.patchClient(idclient, Number(qualite.TypePersonne) === 2
        ? { IdQualite: qualite.IdQualite, Particulier: 'F' } : { IdQualite: qualite.IdQualite });
      setCivilite({ enCours: false, erreur: '' });
      setSignatureTraitee(null);
      setRechargement((n) => n + 1);
    } catch (e) {
      setCivilite({ enCours: false, erreur: e?.response?.data?.error || e?.response?.data?.detail || 'Fiche du client non modifiée.' });
    }
  }, [qualites, idclient]);

  return {
    // Recette ou production : badge du panneau (la cotation garde l'environnement où elle a été faite)
    environnement: cotation?.environnement || preparation?.environnement || '',
    actif, applicable, preparation, offres, offre, offreNsia, champs: champsAChoisir, choix, garanties, cotation, etat, enCours, attente,
    active, montants, bloquant, panne, manquants, idclient, civiliteManquante, qualites, civilite, enregistrerCivilite,
    baremeOreole: Math.round(Number(baremeOreole) || 0) || null, dateEffetPassee,
    choisirOffre: (code) => { offreChoisieRef.current = true; setOffre(code); setGaranties([]); },
    choisir: (variable, valeur) => setChoix((avant) => ({ ...avant, [variable]: valeur })),
    basculerGarantie: (code) => setGaranties((avant) => (avant.includes(code) ? avant.filter((c) => c !== code) : [...avant, code])),
    recoter: () => { setSignatureTraitee(null); },
    rattacher,
  };
};

export const Bandeau = ({ ton, icone: Icone, titre, children, action }) => {
  const couleurs = {
    succes: ['rgba(16, 185, 129, 0.45)', 'rgba(16, 185, 129, 0.08)', '#059669'],
    alerte: ['rgba(245, 158, 11, 0.45)', 'rgba(245, 158, 11, 0.08)', '#d97706'],
    panne: ['rgba(239, 68, 68, 0.45)', 'rgba(239, 68, 68, 0.08)', '#dc2626'],
    neutre: ['rgba(59, 130, 246, 0.35)', 'rgba(59, 130, 246, 0.06)', '#2563eb'],
  }[ton];
  return (
    <div role={ton === 'panne' ? 'alert' : 'status'} style={{
      display: 'flex', gap: '0.75rem', alignItems: 'flex-start', padding: '0.8rem 1rem', borderRadius: 10,
      border: `1px solid ${couleurs[0]}`, background: couleurs[1], transition: 'background 200ms, border-color 200ms',
    }}>
      <Icone size={18} color={couleurs[2]} style={{ flexShrink: 0, marginTop: 1 }} />
      <div style={{ flex: 1, fontSize: '0.85rem' }}>
        <div style={{ fontWeight: 700 }}>{titre}</div>
        {children && <div style={{ marginTop: 2, color: 'var(--text-secondary)' }}>{children}</div>}
      </div>
      {action}
    </div>
  );
};

const ChoixCivilite = ({ nsia }) => (
  <select className="form-control" style={{ width: 'auto', minWidth: 210 }} value="" disabled={nsia.civilite.enCours}
    onChange={(e) => e.target.value && nsia.enregistrerCivilite(Number(e.target.value))}>
    <option value="">Choisir</option>
    <optgroup label="Civilité">
      {qualitesSelonPersonne(nsia.qualites, false).map((q) => <option key={q.IdQualite} value={q.IdQualite}>{q.Libelle}</option>)}
    </optgroup>
    <optgroup label="Type entreprise">
      {qualitesSelonPersonne(nsia.qualites, true).map((q) => <option key={q.IdQualite} value={q.IdQualite}>{q.Libelle}</option>)}
    </optgroup>
  </select>
);

// Retour à l'écran Client quand le prix NSIA attend le souscripteur
export const BoutonClient = ({ onChoisirClient }) => (onChoisirClient ? (
  <button type="button" className="btn btn-secondary" onClick={onChoisirClient} style={{ whiteSpace: 'nowrap' }}>Choisir le souscripteur</button>
) : null);

/** État de la cotation NSIA : appliquée, en cours, à compléter, refusée ou passerelle en panne (barème OREOLE). */
export const EtatCotationNsia = ({ nsia, onChoisirClient }) => {
  if (!nsia?.actif) return null;
  const { cotation, active, attente, panne, bloquant, applicable, idclient } = nsia;
  const recoter = applicable && idclient && !nsia.enCours && !nsia.dateEffetPassee && (
    <button type="button" className="btn btn-secondary" onClick={nsia.recoter} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
      <RefreshCw size={14} /> Recoter
    </button>
  );
  if (panne) {
    return <Bandeau ton="panne" icone={AlertTriangle} titre="Passerelle NSIA indisponible : devis calculé au barème OREOLE." action={recoter}>{panne}</Bandeau>;
  }
  if (!applicable) {
    return <Bandeau ton="neutre" icone={PlugZap} titre="Cotation NSIA en préparation…" />;
  }
  if (nsia.civiliteManquante) {
    return (
      <Bandeau ton="alerte" icone={AlertTriangle} titre="Civilité du souscripteur à renseigner" action={<ChoixCivilite nsia={nsia} />}>
        {nsia.civilite.erreur || null}
      </Bandeau>
    );
  }
  if (attente) {
    return <Bandeau ton="neutre" icone={RefreshCw} titre="Cotation NSIA en cours…" />;
  }
  if (bloquant) {
    return <Bandeau ton="alerte" icone={AlertTriangle} titre="Cotation NSIA à reprendre" action={recoter}>{bloquant}</Bandeau>;
  }
  if (active) {
    return (
      <Bandeau ton="succes" icone={CheckCircle2} titre={`Prix NSIA appliqué : devis NSIA ${cotation.police}`} action={recoter}>
        {`Prime nette ${montantFr(cotation.prime_nette)}, accessoires ${montantFr(cotation.accessoires)}, taxes ${montantFr(cotation.taxes)}, `
          + `FGA ${montantFr(cotation.fga)}, CEDEAO ${montantFr(cotation.cedeao)}, TTC ${montantFr(cotation.prime_ttc)}.`
          + (nsia.baremeOreole ? ` Barème OREOLE ${montantFr(nsia.baremeOreole)}, écart ${ecartFr(Number(cotation.prime_ttc) - nsia.baremeOreole)}.` : '')}
      </Bandeau>
    );
  }
  if (!idclient) {
    return <Bandeau ton="neutre" icone={PlugZap} titre="Prix NSIA demandé dès que le souscripteur est choisi." action={<BoutonClient onChoisirClient={onChoisirClient} />} />;
  }
  return null;
};

/** Choix propres à NSIA (offre, garanties d'une combinaison libre, modèle, options) et état de la cotation. */
export const PanneauCotationNsia = ({ nsia, onChoisirClient }) => {
  if (!nsia?.actif) return null;
  const { applicable, offres, offre, offreNsia, champs, choix, garanties } = nsia;
  return (
    <div className="glass-panel" style={{ padding: '1rem 1.1rem', borderRadius: 12, display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 800, color: '#2563eb', textTransform: 'uppercase', fontSize: '0.85rem', letterSpacing: '0.04em' }}>
        <PlugZap size={16} /> Cotation NSIA
        {nsia.environnement === 'recette' && <StatusBadge label="Recette" color="amber" />}
      </div>
      <EtatCotationNsia nsia={nsia} onChoisirClient={onChoisirClient} />
      {applicable && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '0.75rem' }}>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label">Offre NSIA</label>
            <select className="form-control" value={offre} onChange={(e) => nsia.choisirOffre(e.target.value)}>
              <option value="">Choisir</option>
              {offres.map((o) => <option key={o.code} value={o.code}>{o.libelle}</option>)}
            </select>
          </div>
          {champs.map((c) => (
            <div key={c.variable} className="form-group" style={{ margin: 0 }}>
              <label className="form-label">{c.libelle}{c.obligatoire ? ' *' : ''}</label>
              {c.options.length > 0 ? (
                <select className="form-control" value={choix[c.variable] ?? ''} onChange={(e) => nsia.choisir(c.variable, e.target.value)}>
                  <option value="">Choisir</option>
                  {c.options.map((o) => <option key={o.code} value={o.code}>{o.libelle}</option>)}
                </select>
              ) : c.type === 'amount' ? (
                <MontantSaisi value={choix[c.variable] ?? ''} decimales={false} onChange={(v) => nsia.choisir(c.variable, v === null ? '' : String(v))} />
              ) : (
                <input className="form-control" type={c.type === 'date' ? 'date' : c.type === 'number' ? 'number' : 'text'}
                  value={choix[c.variable] ?? ''} onChange={(e) => nsia.choisir(c.variable, e.target.value)} />
              )}
            </div>
          ))}
        </div>
      )}
      {applicable && offreNsia?.combinaison && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem 1.1rem' }}>
          {offreNsia.garanties.map((g) => (
            <label key={g.code} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.82rem', cursor: g.obligatoire ? 'default' : 'pointer' }}>
              <input type="checkbox" checked={g.obligatoire || garanties.includes(g.code)} disabled={g.obligatoire}
                onChange={() => nsia.basculerGarantie(g.code)} />
              {g.libelle}
            </label>
          ))}
        </div>
      )}
    </div>
  );
};

export default PanneauCotationNsia;
