import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeftRight, ArrowRight, CheckCircle2, Loader2, Merge, Search, Undo2, UserX, Users } from 'lucide-react';
import { correctionsApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { confirmer, saisirTexte } from '../../../utils/dialogue';
import { dateFr, fcfa, messageErreurApi, normaliserTexte } from '../../../utils/financeUtils';
import { CriteresDoublon, NIVEAUX_DOUBLON } from './CriteresDoublon';

/* =========================================================================
   FICHES CLIENTS EN DOUBLE (Administration > Corrections, customer/doublons.py et customer/fusion.py)
   Paires de fiches comparées critère par critère (pièce, date de naissance, téléphone, e-mail, adresse ; valeurs de
   remplissage ignorées), classées doublon, probable, à vérifier ou homonymes. On statue sur chaque paire :
   - c'est un doublon : comparaison côte à côte puis fusion, tout ce qui désigne la fiche en double passe sur la fiche
     gardée, qui reçoit les coordonnées qui lui manquent, le solde et l'avoir ; la fiche en double est archivée ;
   - ce n'est pas un doublon : la paire n'est plus proposée (onglet « Écartés », décision annulable).
   Motif obligatoire, trace au journal. ?garder=&fusionner= : comparaison ouverte directement (centre des corrections).
   ========================================================================= */

const ONGLETS = [['certain', 'Doublons'], ['probable', 'Probables'], ['verifier', 'À vérifier'], ['homonymes', 'Homonymes'], ['ecartes', 'Écartés']];

const Fiche = ({ titre, fiche, garder }) => (
  <article className={`fusion-fiche${garder ? ' gardee' : ' fusionnee'}`}>
    <span className="fusion-role">{titre}</span>
    <strong>{fiche.Nom || 'Sans nom'}</strong>
    <span className="corr-muet">Fiche n° {fiche.IdClient} · {fiche.Particulier ? 'Personne' : 'Entreprise'}{fiche.Statut === 'A' ? ' · archivée' : ''}</span>
    <dl>
      {fiche.Piece && <div><dt>Pièce</dt><dd>{fiche.Piece}</dd></div>}
      {Object.entries(fiche.Coordonnees || {}).map(([libelle, valeur]) => (
        <div key={libelle}><dt>{libelle}</dt><dd>{String(valeur).slice(0, 10).match(/^\d{4}-\d{2}-\d{2}$/) ? dateFr(valeur) : String(valeur)}</dd></div>
      ))}
      {(fiche.Solde !== 0 || fiche.Avoir !== 0) && <div><dt>Solde / avoir</dt><dd>{fcfa(fiche.Solde)} F / {fcfa(fiche.Avoir)} F</dd></div>}
    </dl>
    <div className="fusion-rattachements">
      {fiche.Rattachements.length
        ? fiche.Rattachements.map((r) => <span key={r.Cle}>{r.Libelle} : <strong>{r.Nombre}</strong></span>)
        : <span className="corr-muet">Aucun contrat, devis ni quittance</span>}
    </div>
  </article>
);

const resumeFiche = (f) => (
  <span>
    n° {f.IdClient} · {f.Contrats} contrat{f.Contrats > 1 ? 's' : ''}, {f.Devis} devis
    <small>{[f.Telephone, f.Naissance && `né le ${dateFr(f.Naissance)}`].filter(Boolean).join(' · ')}</small>
  </span>
);

export const FusionClientsPage = () => {
  const { success, error: toastError } = useToast();
  const [parametres, setParametres] = useSearchParams();
  const [doublons, setDoublons] = useState(null);
  const [ecartes, setEcartes] = useState(null);
  const [filtre, setFiltre] = useState('certain');
  const [recherche, setRecherche] = useState('');
  const [garder, setGarder] = useState(parametres.get('garder') || '');
  const [fusionner, setFusionner] = useState(parametres.get('fusionner') || '');
  const [apercu, setApercu] = useState(null);
  const [chargementApercu, setChargementApercu] = useState(false);
  const [motif, setMotif] = useState('');
  const [enregistrement, setEnregistrement] = useState(false);
  const [bilan, setBilan] = useState(null);

  const chargerDoublons = () => correctionsApi.doublonsClients().then(setDoublons).catch((e) => toastError(messageErreurApi(e)));
  const chargerEcartes = () => correctionsApi.doublonsEcartes().then(setEcartes).catch((e) => toastError(messageErreurApi(e)));
  const recharger = () => {
    chargerDoublons();
    chargerEcartes();
  };
  const comparer = async (g = garder, f = fusionner) => {
    if (!Number(g) || !Number(f)) return;
    setChargementApercu(true);
    setBilan(null);
    try {
      setApercu(await correctionsApi.apercuFusion(g, f));
    } catch (e) {
      setApercu(null);
      toastError(messageErreurApi(e));
    } finally {
      setChargementApercu(false);
    }
  };
  useEffect(() => {
    recharger();
    if (parametres.get('garder')) {
      setParametres({}, { replace: true });
      comparer(parametres.get('garder'), parametres.get('fusionner'));
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const choisir = (g, f) => {
    setGarder(String(g));
    setFusionner(String(f));
    setMotif('');
    comparer(g, f);
  };
  const inverser = () => choisir(fusionner, garder);

  const cherche = (...textes) => !recherche.trim() || textes.some((t) => normaliserTexte(String(t ?? '')).includes(normaliserTexte(recherche.trim())));
  const paires = useMemo(() => (doublons?.Paires || []).filter((p) => p.Niveau === filtre
    && cherche(p.Garder.Nom, p.Fusionner.Nom, p.Garder.IdClient, p.Fusionner.IdClient)), [doublons, filtre, recherche]); // eslint-disable-line react-hooks/exhaustive-deps
  const decisions = useMemo(() => (ecartes?.Decisions || []).filter((d) => cherche(d.NomA, d.NomB, d.IdClientA, d.IdClientB)),
    [ecartes, recherche]); // eslint-disable-line react-hooks/exhaustive-deps

  const fusionnerFiches = async () => {
    if (!apercu?.Garder || apercu.Refus?.length || motif.trim().length < 5) return;
    const ok = await confirmer({
      ton: 'danger',
      titre: 'Fusionner les deux fiches ?',
      message: [`La fiche n° ${apercu.Fusionner.IdClient} (${apercu.Fusionner.Nom}) sera archivée ; tout ce qu'elle porte passe sur la fiche n° ${apercu.Garder.IdClient}.`,
        ...(apercu.Avertissements || [])].join(' '),
      confirmer: 'Fusionner',
      annuler: 'Revenir',
    });
    if (!ok) return;
    setEnregistrement(true);
    try {
      const r = await correctionsApi.fusionnerClients(apercu.Garder.IdClient, apercu.Fusionner.IdClient, motif.trim());
      setBilan(r);
      setApercu(null);
      setMotif('');
      success(`Fiche n° ${r.Fusionner} fusionnée dans la fiche n° ${r.Garder}.`);
      chargerDoublons();
    } catch (e) {
      toastError(messageErreurApi(e));
    } finally {
      setEnregistrement(false);
    }
  };

  // « Ce n'est pas un doublon » : la paire n'est plus proposée
  const ecarter = async (a, b) => {
    const texte = await saisirTexte({
      titre: "Ce n'est pas un doublon",
      message: `Les fiches n° ${a} et n° ${b} sont deux clients différents : elles ne seront plus proposées comme doublon.`,
      placeholder: 'Ex. : père et fils, dates de naissance différentes', minimum: 5, confirmer: 'Enregistrer', ton: 'attention',
    });
    if (!texte) return;
    setEnregistrement(true);
    try {
      const r = await correctionsApi.ecarterDoublon(a, b, texte.trim());
      success(r.Message || 'Décision enregistrée.');
      if (apercu?.Garder && [a, b].includes(apercu.Garder.IdClient) && [a, b].includes(apercu.Fusionner.IdClient)) setApercu(null);
      recharger();
    } catch (e) {
      toastError(messageErreurApi(e));
    } finally {
      setEnregistrement(false);
    }
  };

  const annulerDecision = async (d) => {
    const texte = await saisirTexte({
      titre: 'Annuler la décision',
      message: `Les fiches n° ${d.IdClientA} et n° ${d.IdClientB} pourront de nouveau être proposées comme doublon.`,
      placeholder: 'Motif', minimum: 5, confirmer: 'Annuler la décision', ton: 'attention',
    });
    if (!texte) return;
    setEnregistrement(true);
    try {
      const r = await correctionsApi.annulerEcartDoublon(d.Id, texte.trim());
      success(r.Message || 'Décision annulée.');
      recharger();
    } catch (e) {
      toastError(messageErreurApi(e));
    } finally {
      setEnregistrement(false);
    }
  };

  const compte = (cle) => (cle === 'ecartes' ? ecartes?.Decisions?.length : doublons?.Compte?.[cle]);
  const comparaison = apercu?.Comparaison;

  return (
    <div className="corr-page">
      <header className="corr-entete">
        <span className="corr-entete-icone" aria-hidden="true"><Users size={22} /></span>
        <div>
          <h1 className="title-xl">Fiches clients en double</h1>
          <p>Comparer deux fiches, puis statuer : doublon à fusionner, ou deux clients différents.</p>
        </div>
        <Link to="/admin/corrections" className="btn btn-secondary">Centre des corrections</Link>
      </header>

      <div className="fusion-grille">
        <aside className="glass-panel fusion-groupes" aria-label="Doublons possibles">
          <div className="cs-onglets-boutons fusion-onglets" role="tablist" aria-label="Doublons">
            {ONGLETS.map(([cle, libelle]) => (
              <button key={cle} type="button" role="tab" aria-selected={filtre === cle} className={`cs-onglet${filtre === cle ? ' actif' : ''}`} onClick={() => setFiltre(cle)}>
                {libelle}{compte(cle) !== undefined ? ` (${compte(cle)})` : ''}
              </button>
            ))}
          </div>
          <label className="fusion-filtre">
            <Search size={15} aria-hidden="true" />
            <input type="search" value={recherche} onChange={(e) => setRecherche(e.target.value)} placeholder="Nom ou n° de fiche" aria-label="Filtrer les doublons" />
          </label>
          {filtre === 'homonymes' && <p className="corr-muet">Même nom, mais pièce ou date de naissance différentes : sans doute deux clients.</p>}

          {filtre !== 'ecartes' && (
            <>
              {!doublons && <p className="corr-muet"><Loader2 className="spin" size={15} /> Recherche des doublons…</p>}
              <ul>
                {paires.map((p) => (
                  <li key={p.Cle} className={`fusion-groupe${apercu?.Garder && [p.Garder.IdClient, p.Fusionner.IdClient].includes(apercu.Garder.IdClient)
                    && [p.Garder.IdClient, p.Fusionner.IdClient].includes(apercu.Fusionner.IdClient) ? ' choisie' : ''}`}>
                    <div className="fusion-groupe-tete">
                      <strong>{p.MemeNom ? p.Nom : `${p.Garder.Nom} / ${p.Fusionner.Nom}`}</strong>
                      <span className={`badge ${NIVEAUX_DOUBLON[p.Niveau].classe}`}>{NIVEAUX_DOUBLON[p.Niveau].libelle}</span>
                    </div>
                    <div className="fusion-groupe-fiche">{resumeFiche(p.Garder)}</div>
                    <div className="fusion-groupe-fiche">{resumeFiche(p.Fusionner)}</div>
                    <CriteresDoublon criteres={p.Criteres} compact />
                    <div className="fusion-paire-actions">
                      <button type="button" className="btn btn-secondary" disabled={enregistrement} onClick={() => ecarter(p.Garder.IdClient, p.Fusionner.IdClient)}>
                        <UserX size={13} /> Pas un doublon
                      </button>
                      <button type="button" className="btn btn-primary" onClick={() => choisir(p.Garder.IdClient, p.Fusionner.IdClient)}>
                        Comparer <ArrowRight size={13} />
                      </button>
                    </div>
                  </li>
                ))}
                {doublons && !paires.length && <li className="corr-muet">Aucune paire dans cette liste.</li>}
              </ul>
            </>
          )}

          {filtre === 'ecartes' && (
            <>
              {ecartes?.erreur && <p className="corr-muet"><AlertTriangle size={14} /> {ecartes.erreur}</p>}
              {!ecartes && <p className="corr-muet"><Loader2 className="spin" size={15} /> Chargement…</p>}
              <ul>
                {decisions.map((d) => (
                  <li key={d.Id} className="fusion-groupe">
                    <div className="fusion-groupe-tete">
                      <strong>{d.NomA === d.NomB ? d.NomA : `${d.NomA} / ${d.NomB}`}</strong>
                      <span className="badge badge-slate">Deux clients</span>
                    </div>
                    <div className="fusion-groupe-fiche"><span>n° {d.IdClientA} et n° {d.IdClientB}{d.Archivee ? ' · une fiche archivée depuis' : ''}
                      <small>{dateFr(d.Date)}{d.Auteur ? ` · ${d.Auteur}` : ''} · {d.Motif}</small></span></div>
                    <div className="fusion-paire-actions">
                      <button type="button" className="btn btn-secondary" disabled={enregistrement} onClick={() => annulerDecision(d)}>
                        <Undo2 size={13} /> Annuler la décision
                      </button>
                      <button type="button" className="btn btn-secondary" onClick={() => choisir(d.IdClientA, d.IdClientB)}>Comparer <ArrowRight size={13} /></button>
                    </div>
                  </li>
                ))}
                {ecartes && !ecartes.erreur && !decisions.length && <li className="corr-muet">Aucune paire écartée.</li>}
              </ul>
            </>
          )}
        </aside>

        <section className="fusion-comparaison" aria-label="Comparaison">
          <form className="glass-panel fusion-choix" onSubmit={(e) => { e.preventDefault(); comparer(); }}>
            <label>Fiche à garder n°<input className="form-control" inputMode="numeric" value={garder} onChange={(e) => setGarder(e.target.value.replace(/\D/g, ''))} /></label>
            <label>Fiche à fusionner n°<input className="form-control" inputMode="numeric" value={fusionner} onChange={(e) => setFusionner(e.target.value.replace(/\D/g, ''))} /></label>
            <button type="submit" className="btn btn-primary" disabled={!garder || !fusionner || chargementApercu}>
              {chargementApercu ? <Loader2 className="spin" size={15} /> : <Search size={15} />} Comparer
            </button>
          </form>

          {bilan && (
            <div className="glass-panel fusion-bilan" role="status">
              <CheckCircle2 size={28} aria-hidden="true" />
              <div>
                <strong>Fiche n° {bilan.Fusionner} fusionnée dans la fiche n° {bilan.Garder} ({bilan.Nom})</strong>
                <span>{bilan.Rattachements.map((r) => `${r.Libelle} : ${r.Nombre}`).join(' · ') || 'Aucune ligne à déplacer'}</span>
                {bilan.Completes.length > 0 && <span>Coordonnées reprises : {bilan.Completes.join(', ')}</span>}
                <Link to={`/user/clients/${bilan.Garder}`}>Ouvrir la fiche gardée</Link>
              </div>
            </div>
          )}

          {apercu?.Garder && (
            <div className="glass-panel fusion-apercu">
              <div className="fusion-fiches">
                <Fiche titre="Fiche gardée" fiche={apercu.Garder} garder />
                <button type="button" className="fusion-inverser" onClick={inverser} title="Garder plutôt l'autre fiche" aria-label="Inverser les deux fiches">
                  <ArrowLeftRight size={18} />
                </button>
                <Fiche titre="Fiche fusionnée puis archivée" fiche={apercu.Fusionner} />
              </div>
              {comparaison && (
                <div className="fusion-verdict">
                  {comparaison.Niveau && <span className={`badge ${NIVEAUX_DOUBLON[comparaison.Niveau].classe}`}>{NIVEAUX_DOUBLON[comparaison.Niveau].libelle}</span>}
                  {comparaison.Ecartee && <span className="badge badge-slate">Jugées différentes</span>}
                  <CriteresDoublon criteres={comparaison.Criteres} />
                </div>
              )}
              {apercu.Completes.length > 0 && <p className="corr-muet">Reprises sur la fiche gardée : {apercu.Completes.join(', ')}.</p>}
              {apercu.Avertissements?.length > 0 && (
                <ul className="fusion-avertissements" role="note">
                  {apercu.Avertissements.map((a) => <li key={a}><AlertTriangle size={13} aria-hidden="true" /> {a}</li>)}
                </ul>
              )}
              {apercu.Refus.length > 0 ? (
                <ul className="guichet-erreurs" role="alert">{apercu.Refus.map((r) => <li key={r}>{r}</li>)}</ul>
              ) : (
                <>
                  <label className="admin-motif">
                    <span>Motif de la fusion (obligatoire, conservé au journal)</span>
                    <textarea className="form-control" rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="Ex. : même client saisi deux fois à la création du devis" />
                  </label>
                  <div className="fusion-actions">
                    {!comparaison?.Ecartee && (
                      <button type="button" className="btn btn-secondary" disabled={enregistrement}
                        onClick={() => ecarter(apercu.Garder.IdClient, apercu.Fusionner.IdClient)}>
                        <UserX size={15} /> Ce n'est pas un doublon
                      </button>
                    )}
                    <button type="button" className="btn btn-primary" onClick={fusionnerFiches} disabled={enregistrement || motif.trim().length < 5}>
                      {enregistrement ? <Loader2 className="spin" size={15} /> : <Merge size={15} />}
                      Fusionner la fiche n° {apercu.Fusionner.IdClient} dans la fiche n° {apercu.Garder.IdClient}
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
          {apercu && !apercu.Garder && (
            <ul className="guichet-erreurs" role="alert">{(apercu.Refus || []).map((r) => <li key={r}><AlertTriangle size={13} /> {r}</li>)}</ul>
          )}
          {!apercu && !bilan && <p className="corr-muet fusion-vide">Choisissez une paire dans la liste ou saisissez deux numéros de fiche.</p>}
        </section>
      </div>
    </div>
  );
};

export default FusionClientsPage;
