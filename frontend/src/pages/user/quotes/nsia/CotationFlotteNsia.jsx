import React, { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, PlugZap, RefreshCw, SlidersHorizontal } from 'lucide-react';
import { nsiaApi } from '../../../../api/endpoints';
import { MontantSaisi } from '../../../../components/common/MontantSaisi';
import { StatusBadge } from '../../../../components/common/StatusBadge';
import { estSaisieReprise } from '../../../../utils/navigationDevis';
import {
  Bandeau, BoutonClient, CATEGORIES_NSIA, DATE_EFFET_PASSEE, aujourdhuiIso, choixDeLePhare, etatErreur, montantFr, suggererModele,
  suggererOffre, valeurParDefaut,
} from './CotationNsia';

/* =========================================================================
   Cotation NSIA d'une flotte Auto (nsia/auto.py) : « NSIA fait la loi ». Tous les véhicules partent dans une même
   cotation NSIA (un risque par véhicule, chacun avec sa catégorie, son offre et ses options), demandée dès que la flotte
   est complète puis à chaque changement. NSIA rend le prix de chaque véhicule et le total ; le serveur l'impose au devis
   véhicule par véhicule à l'enregistrement (nsia/imposition.py). Même parcours que le devis mono : offre, modèle et options
   proposés d'après la saisie LE PHARE. Passerelle en panne, fermée, écritures non permises, véhicule hors passerelle
   (Pool TPV) ou flotte mêlant voitures et deux-roues : barème OREOLE, signalé.
   ========================================================================= */

const cleImmatriculation = (valeur) => String(valeur || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
const vide = (valeur) => valeur === undefined || valeur === null || valeur === '';
// Produit NSIA de la catégorie (nsia/auto.py, CATEGORIES) : la 205 est celle des deux-roues
const produitDe = (categorie) => (String(categorie) === '205' ? 'CICYLCO' : 'CIAUTO');

/**
 * vehicules : [{ cle, immatriculation, categorie, idmarque, vehicule, offreOreole, modeleOreole, formuleSecurite,
 * assistance, systemeSecurite, nsiaAutoPlus, garantiesLePhare }]
 */
export const useCotationFlotteNsia = ({ concerne, idclient, iddevis, vehicules, periode }) => {
  const { pathname } = useLocation();
  const actif = Boolean(concerne) && !estSaisieReprise(pathname) && (vehicules || []).length > 0;
  const [preparations, setPreparations] = useState({});
  const [offresChoisies, setOffresChoisies] = useState({});
  const [choixSaisis, setChoixSaisis] = useState({});
  const [cotation, setCotation] = useState(null);
  const [etat, setEtat] = useState({ etat: 'attente', message: '' });
  const [enCours, setEnCours] = useState(false);
  const [signatureTraitee, setSignatureTraitee] = useState(null);
  const [signatureCotee, setSignatureCotee] = useState(null);
  const devisChargeRef = useRef(null);
  const preparationsDemandees = useRef(new Set());

  // Véhicules hors passerelle (Pool TPV…) ou flotte de deux produits NSIA : pas de cotation NSIA, barème OREOLE signalé
  const horsPasserelle = useMemo(() => (vehicules || []).filter((v) => !CATEGORIES_NSIA.includes(String(v.categorie || ''))), [vehicules]);
  const produits = useMemo(() => new Set((vehicules || []).map((v) => produitDe(v.categorie))), [vehicules]);
  const raisonHors = !actif ? ''
    : horsPasserelle.length ? `Catégorie non cotée par la passerelle NSIA : ${horsPasserelle.map((v) => v.immatriculation || v.categorie).join(', ')}.`
      : produits.size > 1 ? 'Flotte de voitures et de deux-roues : NSIA cote un produit à la fois.' : '';
  const cotable = actif && !raisonHors;

  // Offres et champs NSIA par catégorie et marque (modèles de la marque)
  const clesPreparation = useMemo(() => (cotable
    ? [...new Set(vehicules.map((v) => `${v.categorie}|${v.idmarque || ''}`))] : []), [cotable, vehicules]);
  // Une demande par catégorie, marque et souscripteur ; la réponse d'un autre souscripteur est écartée à la lecture (pour)
  useEffect(() => {
    if (!cotable) return;
    const pour = idclient || null;
    clesPreparation.forEach((cle) => {
      const demandee = `${cle}|${pour}`;
      if ((preparations[cle] && preparations[cle].pour === pour) || preparationsDemandees.current.has(demandee)) return;
      preparationsDemandees.current.add(demandee);
      const [categorie, idmarque] = cle.split('|');
      nsiaApi.preparationAuto({ categorie, idclient: pour || undefined, idmarque: idmarque || undefined })
        .then((r) => setPreparations((avant) => ({ ...avant, [cle]: { ...r, pour } })))
        .catch((e) => setPreparations((avant) => ({ ...avant, [cle]: { applicable: false, panne: true, raison: etatErreur(e).message, pour } })))
        .finally(() => preparationsDemandees.current.delete(demandee));
    });
  }, [cotable, clesPreparation, idclient, preparations]);

  // Flotte rouverte : sa cotation NSIA (offres et options reprises, mêmes risques NSIA aux recalculs)
  useEffect(() => {
    if (!actif || !iddevis || devisChargeRef.current === iddevis) return;
    devisChargeRef.current = iddevis;
    nsiaApi.cotationDuDevis(iddevis).then((r) => {
      const c = r?.cotation;
      if (!c?.flotte) return;
      setCotation(c);
      setOffresChoisies(Object.fromEntries((c.risques || []).map((x) => [cleImmatriculation(x.cle), x.offre])));
    }).catch(() => {});
  }, [actif, iddevis]);

  const lignes = useMemo(() => (cotable ? vehicules.map((v) => {
    const prep = preparations[`${v.categorie}|${v.idmarque || ''}`];
    const offres = prep?.offres || [];
    const champs = prep?.champs || [];
    const offreChoisie = offresChoisies[v.cle];
    const offre = offres.some((o) => o.code === offreChoisie) ? offreChoisie : suggererOffre(offres, v.offreOreole);
    const saisis = choixSaisis[v.cle] || {};
    const defauts = {};
    champs.forEach((c) => {
      const codes = (c.options || []).map((o) => o.code);
      if (!vide(saisis[c.variable]) && (!codes.length || codes.includes(saisis[c.variable]))) return;
      defauts[c.variable] = c.variable === 'modele' ? (suggererModele(c.options || [], v.modeleOreole) || valeurParDefaut(c)) : valeurParDefaut(c);
    });
    const derives = choixDeLePhare(champs, { ...v, garanties: v.garantiesLePhare || [] });
    const choix = { ...defauts, ...saisis, ...derives };
    const aChoisir = champs.filter((c) => derives[c.variable] === undefined);
    const manquants = champs.filter((c) => c.obligatoire && vide(choix[c.variable])).map((c) => c.libelle);
    return { ...v, prep, offres, offre, choix, champs: aChoisir, manquants };
  }) : []), [cotable, vehicules, preparations, offresChoisies, choixSaisis]);

  const preparees = cotable && lignes.every((l) => l.prep && (l.prep.pour ?? null) === (idclient || null));
  const enPanne = lignes.find((l) => l.prep && !l.prep.applicable);
  const applicable = preparees && !enPanne;
  const civiliteManquante = applicable && Boolean(idclient) && lignes.some((l) => l.prep?.civilite_manquante);
  const dateEffetPassee = applicable && Boolean(periode?.dateEffet) && String(periode.dateEffet).slice(0, 10) < aujourdhuiIso();
  const sansOffre = lignes.filter((l) => !l.offre).map((l) => l.immatriculation);
  const manquants = lignes.flatMap((l) => l.manquants.map((m) => `${l.immatriculation} : ${m}`));

  const demande = useMemo(() => {
    if (!applicable || !idclient || sansOffre.length) return null;
    return {
      idclient, periode,
      vehicules: lignes.map((l) => ({ categorie: l.categorie, vehicule: l.vehicule, offre: l.offre, garanties: [], choix: l.choix })),
    };
  }, [applicable, idclient, sansOffre.length, periode, lignes]);
  // Le numéro du devis OREOLE n'entre pas dans la signature : l'enregistrement ne recote pas la flotte
  const signature = demande ? JSON.stringify(demande) : '';

  const lancer = useCallback(async () => {
    if (!demande) return;
    const signatureDemande = signature;
    setEnCours(true);
    setSignatureTraitee(signatureDemande);
    try {
      const r = await nsiaApi.coterAuto({ ...demande, iddevis: iddevis || cotation?.iddevis || null, police: cotation?.police || '' });
      setCotation(r.cotation);
      setSignatureCotee(signatureDemande);
      setEtat({ etat: 'cotee', message: '' });
    } catch (e) {
      setSignatureCotee(null);
      setEtat(etatErreur(e));
    } finally {
      setEnCours(false);
    }
  }, [demande, signature, cotation, iddevis]);

  // Prix demandé à NSIA dès que la flotte est complète, puis à chaque changement (un appel à la fois)
  const lancerRef = useRef(lancer);
  lancerRef.current = lancer;
  const pret = Boolean(demande) && !manquants.length && !civiliteManquante && !dateEffetPassee;
  useEffect(() => {
    if (!pret || enCours || signature === signatureTraitee) return undefined;
    const minuterie = setTimeout(() => lancerRef.current(), 1500);
    return () => clearTimeout(minuterie);
  }, [pret, signature, enCours, signatureTraitee]);

  const active = applicable && etat.etat === 'cotee' && Boolean(cotation?.flotte) && signatureCotee === signature;
  const attente = (cotable && !preparees) || (applicable && pret && (enCours || signature !== signatureTraitee));
  const panne = raisonHors
    || (cotable && preparees && enPanne ? (enPanne.prep.raison || 'Passerelle NSIA indisponible.') : '')
    || (applicable && etat.etat === 'panne' ? etat.message : '');
  const bloquant = !applicable || active || panne || !idclient ? ''
    : civiliteManquante ? 'Renseignez la civilité du souscripteur sur sa fiche.'
      : dateEffetPassee ? DATE_EFFET_PASSEE
        : sansOffre.length ? `Choisissez l'offre NSIA de : ${sansOffre.join(', ')}.`
          : manquants.length ? `À compléter pour la cotation NSIA : ${manquants.join(', ')}.`
            : ['donnees', 'refus'].includes(etat.etat) ? etat.message : '';

  const montants = active ? {
    pn: Number(cotation.prime_nette) || 0,
    accessoire: Number(cotation.accessoires) || 0,
    taxe: Number(cotation.taxes) || 0,
    fga: Number(cotation.fga) || 0,
    cedeao: Number(cotation.cedeao) || 0,
    ttc: Number(cotation.prime_ttc) || 0,
  } : null;
  const prixVehicule = useMemo(() => Object.fromEntries((active ? cotation.risques || [] : [])
    .map((r) => [cleImmatriculation(r.cle), r])), [active, cotation]);

  // Devis enregistré : prix NSIA imposé au devis par le serveur, véhicule par véhicule (lève l'erreur à afficher)
  const rattacher = useCallback(async (iddevisEnregistre) => {
    if (!active || !cotation?.id || !iddevisEnregistre) return null;
    const r = await nsiaApi.rattacherCotation(cotation.id, iddevisEnregistre, null);
    setCotation(r.cotation);
    return r.cotation;
  }, [active, cotation]);

  return {
    environnement: cotation?.environnement
      || Object.values(preparations).find((p) => p?.environnement)?.environnement || '',
    actif, applicable, lignes, cotation, etat, enCours, attente, active, montants, bloquant, panne, prixVehicule, idclient,
    choisirOffre: (cle, code) => { setOffresChoisies((avant) => ({ ...avant, [cle]: code })); },
    choisir: (cle, variable, valeur) => setChoixSaisis((avant) => ({ ...avant, [cle]: { ...(avant[cle] || {}), [variable]: valeur } })),
    recoter: () => { setPreparations({}); preparationsDemandees.current.clear(); setSignatureTraitee(null); },
    rattacher,
  };
};

const ChampNsia = ({ champ, valeur, onChange }) => (
  <div className="form-group" style={{ margin: 0 }}>
    <label className="form-label">{champ.libelle}{champ.obligatoire ? ' *' : ''}</label>
    {champ.options.length > 0 ? (
      <select className="form-control" value={valeur ?? ''} onChange={(e) => onChange(e.target.value)}>
        <option value="">Choisir</option>
        {champ.options.map((o) => <option key={o.code} value={o.code}>{o.libelle}</option>)}
      </select>
    ) : champ.type === 'amount' ? (
      <MontantSaisi value={valeur ?? ''} decimales={false} onChange={(v) => onChange(v === null ? '' : String(v))} />
    ) : (
      <input className="form-control" type={champ.type === 'date' ? 'date' : champ.type === 'number' ? 'number' : 'text'}
        value={valeur ?? ''} onChange={(e) => onChange(e.target.value)} />
    )}
  </div>
);

/** État de la cotation NSIA de la flotte. */
const EtatCotationFlotteNsia = ({ nsia, onChoisirClient }) => {
  const { cotation, active, attente, panne, bloquant, applicable } = nsia;
  const recoter = !nsia.enCours && (
    <button type="button" className="btn btn-secondary" onClick={nsia.recoter} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
      <RefreshCw size={14} /> Recoter
    </button>
  );
  if (panne) return <Bandeau ton="panne" icone={AlertTriangle} titre="Cotation NSIA non disponible : flotte calculée au barème OREOLE." action={recoter}>{panne}</Bandeau>;
  if (attente || !applicable) return <Bandeau ton="neutre" icone={RefreshCw} titre="Cotation NSIA en cours…" />;
  if (bloquant) return <Bandeau ton="alerte" icone={AlertTriangle} titre="Cotation NSIA à reprendre" action={recoter}>{bloquant}</Bandeau>;
  if (active) {
    return (
      <Bandeau ton="succes" icone={CheckCircle2} titre={`Prix NSIA appliqué : devis NSIA ${cotation.police}`} action={recoter}>
        {`Prime nette ${montantFr(cotation.prime_nette)}, accessoires ${montantFr(cotation.accessoires)}, taxes ${montantFr(cotation.taxes)}, `
          + `FGA ${montantFr(cotation.fga)}, CEDEAO ${montantFr(cotation.cedeao)}, TTC ${montantFr(cotation.prime_ttc)}.`}
      </Bandeau>
    );
  }
  if (!nsia.idclient) return <Bandeau ton="neutre" icone={PlugZap} titre="Prix NSIA demandé dès que le souscripteur est choisi." action={<BoutonClient onChoisirClient={onChoisirClient} />} />;
  return null;
};

/** Offre, modèle et options NSIA de chaque véhicule de la flotte, et prix NSIA rendus. */
export const PanneauCotationFlotteNsia = ({ nsia, onChoisirClient }) => {
  const [ouvert, setOuvert] = useState(null);
  if (!nsia?.actif) return null;
  const { lignes, applicable, prixVehicule } = nsia;
  const cellule = { padding: '0.6rem 0.8rem', verticalAlign: 'top' };
  return (
    <div className="glass-panel" style={{ padding: '1rem 1.1rem', borderRadius: 12, display: 'flex', flexDirection: 'column', gap: '0.85rem', marginBottom: '1.25rem' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 800, color: '#2563eb', textTransform: 'uppercase', fontSize: '0.85rem', letterSpacing: '0.04em' }}>
        <PlugZap size={16} /> Cotation NSIA de la flotte
        {nsia.environnement === 'recette' && <StatusBadge label="Recette" color="amber" />}
      </div>
      <EtatCotationFlotteNsia nsia={nsia} onChoisirClient={onChoisirClient} />
      {applicable && lignes.length > 0 && (
        <div style={{ overflowX: 'auto', border: '1px solid var(--border-subtle)', borderRadius: 8 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
            <thead>
              <tr style={{ color: 'var(--text-muted)', textTransform: 'uppercase', fontSize: '0.72rem', letterSpacing: '0.04em', textAlign: 'left' }}>
                <th style={cellule}>Véhicule</th>
                <th style={cellule}>Offre NSIA</th>
                <th style={cellule}>Options NSIA</th>
                <th style={{ ...cellule, textAlign: 'right' }}>Prime nette NSIA</th>
                <th style={{ ...cellule, textAlign: 'right' }}>Prime TTC NSIA</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((l) => {
                const prix = prixVehicule[l.cle];
                return (
                  <Fragment key={l.cle}>
                    <tr style={{ borderTop: '1px solid var(--border-subtle)' }}>
                      <td style={{ ...cellule, fontWeight: 700, fontFamily: 'var(--font-mono)' }}>{l.immatriculation}</td>
                      <td style={{ ...cellule, minWidth: 200 }}>
                        <select className="form-control" value={l.offre} onChange={(e) => nsia.choisirOffre(l.cle, e.target.value)}>
                          <option value="">Choisir</option>
                          {l.offres.map((o) => <option key={o.code} value={o.code}>{o.libelle}</option>)}
                        </select>
                      </td>
                      <td style={cellule}>
                        {l.champs.length > 0 && (
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setOuvert(ouvert === l.cle ? null : l.cle)}
                            style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }} aria-expanded={ouvert === l.cle}>
                            <SlidersHorizontal size={13} /> {l.manquants.length ? `${l.manquants.length} à compléter` : 'Options'}
                          </button>
                        )}
                      </td>
                      <td style={{ ...cellule, textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{prix ? montantFr(prix.prime_nette) : '-'}</td>
                      <td style={{ ...cellule, textAlign: 'right', fontFamily: 'var(--font-mono)', fontWeight: 700 }}>{prix ? montantFr(prix.prime_ttc) : '-'}</td>
                    </tr>
                    {ouvert === l.cle && (
                      <tr>
                        <td colSpan={5} style={{ ...cellule, background: 'var(--bg-surface-elevated)' }}>
                          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '0.75rem' }}>
                            {l.champs.map((c) => (
                              <ChampNsia key={c.variable} champ={c} valeur={l.choix[c.variable]} onChange={(v) => nsia.choisir(l.cle, c.variable, v)} />
                            ))}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
              {nsia.active && (
                <tr style={{ borderTop: '2px solid var(--border-subtle)', fontWeight: 800 }}>
                  <td colSpan={3} style={cellule}>TOTAL NSIA</td>
                  <td style={{ ...cellule, textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montantFr(nsia.cotation.prime_nette)}</td>
                  <td style={{ ...cellule, textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montantFr(nsia.cotation.prime_ttc)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export default PanneauCotationFlotteNsia;
