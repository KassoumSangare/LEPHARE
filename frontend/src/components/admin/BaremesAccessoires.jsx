import React, { useEffect, useMemo, useState } from 'react';
import { CalendarClock, Car, ClipboardList, CopyPlus, Loader2, Plus, RotateCcw, Save, ShieldCheck, Trash2, Truck } from 'lucide-react';
import { AmountInput } from '../common/AmountInput';
import { Modal } from '../common/Modal';
import { Interrupteur } from './Interrupteur';
import { parametrageApi } from '../../api/endpoints';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { confirmer } from '../../utils/dialogue';
import { messageErreurApi } from '../../utils/financeUtils';

/* =========================================================================
   BARÈMES D'ACCESSOIRES DATÉS (configuration_api/parametrage_accessoires.py, demande du 2026-12-16 : nouveau barème NSIA)
   Un barème par compagnie et date d'effet ; il s'applique aux affaires et avenants qui prennent effet à partir de cette date.
   Déjà appliqué à une quittance, il ne change plus : nouvelle version reprise de lui, à une autre date.
   ========================================================================= */

const GROUPES = [
  { titre: 'Automobile', icone: Car, cas: ['AUTO_MONO', 'AUTO_FLOTTE'] },
  { titre: 'Risques divers et cautions', icone: ShieldCheck, cas: ['RISQUES_DIVERS'] },
  { titre: 'Transport', icone: Truck, cas: ['TRANSPORT_AERIEN', 'TRANSPORT_MARITIME', 'TRANSPORT_TERRESTRE', 'TRANSPORT_CORPS_RC'] },
  { titre: 'Avenants', icone: ClipboardList, cas: ['AVENANT_CHI', 'AVENANT_CHN', 'AVENANT_ANA', 'AVENANT_INC', 'AVENANT_RES'] },
];
// Colonnes utiles à chaque type d'affaire ; les autres restent à leur valeur
const UNITES = { AUTO_FLOTTE: 'véhicule', TRANSPORT_TERRESTRE: 'camion', AVENANT_INC: 'véhicule' };
const A_TRANCHES = ['AUTO_MONO', 'RISQUES_DIVERS'];
const NOUVELLE_LIGNE = { DureeMin: null, DureeMax: null, PrimeMax: null, Montant: 0, Taux: 0, MontantUnite: 0, UnitesComprises: 0, Minimum: 0 };

const dateFr = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '');
const texte = (v) => (v === null || v === undefined ? '' : String(v).replace('.', ','));
const montant = (v) => Number(v) || 0;

const etatDuBareme = (b) => {
  if (!b.Actif) return { libelle: 'Désactivé', classe: '' };
  if (!b.DateEffet) return { libelle: 'Date d’effet à saisir', classe: 'attente' };
  return { libelle: `Dès le ${dateFr(b.DateEffet)}`, classe: 'ouverte' };
};

const LigneRegle = ({ regle, verrou, retirable, onChange, onRetirer }) => {
  const { Cas: cas } = regle;
  const change = (cle) => (valeur) => onChange({ ...regle, [cle]: valeur });
  const nombre = (cle, unite, libelle) => (
    <span className="rb-unite" data-unite={unite}>
      <input className="form-control" inputMode="decimal" aria-label={libelle} disabled={verrou} value={texte(regle[cle])}
        onChange={(e) => change(cle)(e.target.value === '' ? null : e.target.value)} />
    </span>
  );
  return (
    <tr>
      {cas === 'AUTO_MONO' && (
        <td>
          <span className="ba-duree">
            <input className="form-control" inputMode="numeric" aria-label="Durée minimale en mois" disabled={verrou} value={texte(regle.DureeMin)} placeholder="1"
              onChange={(e) => change('DureeMin')(e.target.value === '' ? null : e.target.value)} />
            <span>à</span>
            <input className="form-control" inputMode="numeric" aria-label="Durée maximale en mois" disabled={verrou} value={texte(regle.DureeMax)} placeholder="12"
              onChange={(e) => change('DureeMax')(e.target.value === '' ? null : e.target.value)} />
            <span>mois</span>
          </span>
        </td>
      )}
      {A_TRANCHES.includes(cas) && (
        <td>{regle.PrimeMax === null ? <strong>Au-delà</strong> : (
          <AmountInput suffix="" value={regle.PrimeMax} disabled={verrou} onChange={(n) => change('PrimeMax')(montant(n))} />
        )}</td>
      )}
      <td><AmountInput suffix="" value={regle.Montant ?? 0} disabled={verrou} onChange={(n) => change('Montant')(montant(n))} /></td>
      {(cas === 'RISQUES_DIVERS' || cas === 'TRANSPORT_CORPS_RC') && (
        <>
          <td>{nombre('Taux', '%', 'Pourcentage de la prime')}</td>
          <td><AmountInput suffix="" value={regle.Minimum ?? 0} disabled={verrou} onChange={(n) => change('Minimum')(montant(n))} /></td>
        </>
      )}
      {UNITES[cas] && (
        <>
          <td><AmountInput suffix="" value={regle.MontantUnite ?? 0} disabled={verrou} onChange={(n) => change('MontantUnite')(montant(n))} /></td>
          {cas === 'AUTO_FLOTTE' && <td>{nombre('UnitesComprises', 'véh.', 'Véhicules compris')}</td>}
        </>
      )}
      {A_TRANCHES.includes(cas) && (
        <td>{retirable && !verrou && (
          <button type="button" className="btn btn-link" aria-label="Retirer cette ligne" onClick={onRetirer}><Trash2 size={15} /></button>
        )}</td>
      )}
    </tr>
  );
};

const entetes = (cas) => [
  ...(cas === 'AUTO_MONO' ? ['Durée'] : []),
  ...(A_TRANCHES.includes(cas) ? ["Prime nette jusqu'à"] : []),
  cas === 'AUTO_FLOTTE' ? 'Montant de base' : 'Accessoires',
  ...(cas === 'RISQUES_DIVERS' || cas === 'TRANSPORT_CORPS_RC' ? ['+ % de la prime', 'Minimum'] : []),
  ...(UNITES[cas] ? [`+ par ${UNITES[cas]}`] : []),
  ...(cas === 'AUTO_FLOTTE' ? ['Au-delà de'] : []),
];

const FicheBareme = ({ bareme, libelles, modifiable, onEnregistre, onSupprime, onNouvelleVersion }) => {
  const { success, error: toastError } = useToast();
  const initial = useMemo(() => ({ Libelle: bareme.Libelle, DateEffet: bareme.DateEffet || '', Actif: bareme.Actif, OffresExclues: bareme.OffresExclues, Regles: bareme.Regles }), [bareme]);
  const [saisie, setSaisie] = useState(initial);
  const [envoi, setEnvoi] = useState(false);
  useEffect(() => setSaisie(initial), [initial]);
  const modifie = JSON.stringify(saisie) !== JSON.stringify(initial);
  const fige = bareme.Quittances > 0;
  const verrou = fige || !modifiable;
  const changer = (cle, valeur) => setSaisie((s) => ({ ...s, [cle]: valeur }));
  const changerRegle = (i, regle) => changer('Regles', saisie.Regles.map((r, k) => (k === i ? regle : r)));

  const enregistrer = async () => {
    const dateChangee = saisie.DateEffet && saisie.DateEffet !== initial.DateEffet;
    if (dateChangee && saisie.Actif && !(await confirmer({
      ton: 'attention', titre: `Appliquer ce barème dès le ${dateFr(saisie.DateEffet)} ?`,
      message: 'Les affaires et avenants qui prennent effet à partir de cette date suivront ce barème. Ceux déjà émis ne changent pas.',
      confirmer: 'Appliquer à cette date', annuler: 'Revenir',
    }))) return;
    setEnvoi(true);
    try {
      const maj = await parametrageApi.modifierBaremeAccessoires(bareme.Id, { ...saisie, DateEffet: saisie.DateEffet || null });
      onEnregistre(maj);
      success(`« ${maj.Libelle} » enregistré.`);
    } catch (e) {
      toastError(messageErreurApi(e));
    } finally {
      setEnvoi(false);
    }
  };
  const supprimer = async () => {
    if (!(await confirmer({ ton: 'danger', titre: `Supprimer « ${bareme.Libelle} » ?`, message: 'Il n’a servi à aucune quittance. L’ancien barème reste appliqué.', confirmer: 'Supprimer', annuler: 'Garder' }))) return;
    try {
      await parametrageApi.supprimerBaremeAccessoires(bareme.Id);
      onSupprime(bareme.Id);
      success('Barème supprimé.');
    } catch (e) {
      toastError(messageErreurApi(e));
    }
  };

  return (
    <div className="ba-fiche" key={bareme.Id}>
      <div className="glass-panel ba-entete">
        <label className="rb-champ"><span className="rb-champ-libelle">Nom</span>
          <input className="form-control" maxLength={120} disabled={!modifiable} value={saisie.Libelle} onChange={(e) => changer('Libelle', e.target.value)} /></label>
        <label className="rb-champ"><span className="rb-champ-libelle">Date d’effet</span>
          <input type="date" className={`form-control${!saisie.DateEffet ? ' ba-a-saisir' : ''}`} disabled={verrou} value={saisie.DateEffet} onChange={(e) => changer('DateEffet', e.target.value)} /></label>
        <label className="rb-champ"><span className="rb-champ-libelle">Offres exclues, n°</span>
          <input className="form-control" maxLength={250} disabled={verrou} value={saisie.OffresExclues} onChange={(e) => changer('OffresExclues', e.target.value)} /></label>
        <div className="rb-champ"><span className="rb-champ-libelle">Appliqué</span>
          <span className="ba-actif"><Interrupteur actif={saisie.Actif} desactive={!modifiable} libelle="Barème appliqué" onChange={(v) => changer('Actif', v)} /></span></div>
        {bareme.Source && <p className="rb-discret ba-source">{bareme.Source}</p>}
        {fige && <p className="rb-discret ba-source">Appliqué à {bareme.Quittances.toLocaleString('fr-FR')} quittance{bareme.Quittances > 1 ? 's' : ''} : montants figés.</p>}
      </div>

      <div className="ba-groupes">
        {GROUPES.map(({ titre, icone: Icone, cas }) => (
          <section key={titre} className="glass-panel ba-groupe" aria-label={titre}>
            <h3><Icone size={16} /> {titre}</h3>
            {cas.map((code) => {
              const lignes = saisie.Regles.map((r, i) => ({ r, i })).filter(({ r }) => r.Cas === code);
              return (
                <div key={code} className="ba-cas">
                  <div className="ba-cas-titre">
                    <span>{libelles[code] || code}{!lignes.length && <em>{code.startsWith('AVENANT') ? 'Sans montant fixe' : 'Ancien barème'}</em>}</span>
                    <Interrupteur actif={lignes.length > 0} desactive={verrou} libelle={`${libelles[code]} au barème daté`}
                      onChange={(v) => changer('Regles', v
                        ? [...saisie.Regles, ...(initial.Regles.some((r) => r.Cas === code) ? initial.Regles.filter((r) => r.Cas === code) : [{ ...NOUVELLE_LIGNE, Cas: code }])]
                        : saisie.Regles.filter((r) => r.Cas !== code))} />
                  </div>
                  {lignes.length > 0 && <div className="table-wrapper">
                    <table className="rb-table">
                      <thead><tr>{entetes(code).map((t) => <th key={t}>{t}</th>)}{A_TRANCHES.includes(code) && <th aria-label="Retirer" />}</tr></thead>
                      <tbody>
                        {lignes.map(({ r, i }) => (
                          <LigneRegle key={i} regle={r} verrou={verrou} retirable={r.PrimeMax !== null || r.DureeMax !== null}
                            onChange={(regle) => changerRegle(i, regle)} onRetirer={() => changer('Regles', saisie.Regles.filter((_, k) => k !== i))} />
                        ))}
                      </tbody>
                    </table>
                  </div>}
                  {A_TRANCHES.includes(code) && !verrou && lignes.length > 0 && (
                    <button type="button" className="btn btn-link ba-ajout" onClick={() => {
                      const plafonds = lignes.map(({ r }) => Number(r.PrimeMax) || 0);
                      changer('Regles', [...saisie.Regles, { ...NOUVELLE_LIGNE, Cas: code, PrimeMax: Math.max(...plafonds) + 1000000 }]);
                    }}><Plus size={14} /> Ajouter une tranche</button>
                  )}
                </div>
              );
            })}
          </section>
        ))}
      </div>

      {modifiable && (
        <div className="ba-barre">
          <button type="button" className="btn btn-secondary" onClick={() => onNouvelleVersion(bareme)}><CopyPlus size={15} /> Nouvelle version</button>
          {!fige && <button type="button" className="btn btn-secondary" onClick={supprimer}><Trash2 size={15} /> Supprimer</button>}
          <span className="ba-espace" />
          {modifie && <button type="button" className="btn btn-secondary" onClick={() => setSaisie(initial)}><RotateCcw size={15} /> Annuler</button>}
          <button type="button" className="btn btn-primary" onClick={enregistrer} disabled={!modifie || envoi} aria-busy={envoi}>
            {envoi ? <Loader2 size={15} className="spin" /> : <Save size={15} />} Enregistrer
          </button>
        </div>
      )}
    </div>
  );
};

export const BaremesAccessoires = () => {
  const { success, error: toastError } = useToast();
  const { peut } = useAuth();
  const [donnees, setDonnees] = useState(null);
  const [choisi, setChoisi] = useState(null);
  const [creation, setCreation] = useState(null); // { modele, Copie, IdCompagnie, Libelle, DateEffet }
  const [envoi, setEnvoi] = useState(false);
  const modifiable = peut('tarifs.update');

  useEffect(() => {
    parametrageApi.getBaremesAccessoires()
      .then((d) => { setDonnees(d); setChoisi(d.Baremes[0]?.Id ?? null); })
      .catch((e) => toastError(messageErreurApi(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const libelles = useMemo(() => Object.fromEntries((donnees?.Cas || []).map((c) => [c.Code, c.Libelle])), [donnees]);
  const compagnies = useMemo(() => Object.fromEntries((donnees?.Compagnies || []).map((c) => [c.IdCompagnie, c.RaisonSociale])), [donnees]);
  if (!donnees) return <p role="status" style={{ color: 'var(--text-muted)' }}><Loader2 size={15} className="spin" /> Chargement…</p>;
  const bareme = donnees.Baremes.find((b) => b.Id === choisi);

  const creer = async () => {
    setEnvoi(true);
    try {
      const nouveau = await parametrageApi.creerBaremeAccessoires({
        Copie: creation.Copie || null, IdCompagnie: creation.IdCompagnie, Libelle: creation.Libelle, DateEffet: creation.DateEffet || null,
        Regles: creation.Copie ? undefined : [{ ...NOUVELLE_LIGNE, Cas: 'AUTO_MONO' }],
      });
      setDonnees((d) => ({ ...d, Baremes: [nouveau, ...d.Baremes] }));
      setChoisi(nouveau.Id);
      setCreation(null);
      success(`« ${nouveau.Libelle} » créé.`);
    } catch (e) {
      toastError(messageErreurApi(e));
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <>
      <div className="ba-liste">
        {donnees.Baremes.map((b) => {
          const etat = etatDuBareme(b);
          return (
            <button key={b.Id} type="button" className={`ba-carte${b.Id === choisi ? ' actif' : ''}`} aria-pressed={b.Id === choisi} onClick={() => setChoisi(b.Id)}>
              <CalendarClock size={17} />
              <span><strong>{compagnies[b.IdCompagnie] || `Compagnie ${b.IdCompagnie}`}</strong><small>{b.Libelle}</small></span>
              <span className={`rb-pastille ${etat.classe}`}>{etat.libelle}</span>
            </button>
          );
        })}
        {modifiable && (
          <button type="button" className="ba-carte ba-nouveau" onClick={() => setCreation({ modele: null, Copie: bareme?.Id || '', IdCompagnie: '', Libelle: '', DateEffet: '' })}>
            <Plus size={17} /> Nouveau barème
          </button>
        )}
      </div>

      {bareme && (
        <FicheBareme key={bareme.Id} bareme={bareme} libelles={libelles} modifiable={modifiable}
          onEnregistre={(maj) => setDonnees((d) => ({ ...d, Baremes: d.Baremes.map((b) => (b.Id === maj.Id ? maj : b)) }))}
          onSupprime={(id) => { setDonnees((d) => ({ ...d, Baremes: d.Baremes.filter((b) => b.Id !== id) })); setChoisi(donnees.Baremes.find((b) => b.Id !== id)?.Id ?? null); }}
          onNouvelleVersion={(modele) => setCreation({ modele, Copie: modele.Id, IdCompagnie: modele.IdCompagnie, Libelle: modele.Libelle, DateEffet: '' })} />
      )}

      <Modal isOpen={Boolean(creation)} onClose={() => setCreation(null)} size="small"
        title={creation?.modele ? 'Nouvelle version du barème' : 'Nouveau barème'} subtitle={creation?.modele ? compagnies[creation.IdCompagnie] : undefined}>
        {creation && (
          <div className="ba-creation">
            {!creation.modele && (
              <label className="rb-champ"><span className="rb-champ-libelle">Montants repris de</span>
                <select className="form-control" value={creation.Copie} onChange={(e) => setCreation({ ...creation, Copie: Number(e.target.value) || '' })}>
                  <option value="">Aucun, montants à saisir</option>
                  {donnees.Baremes.map((b) => <option key={b.Id} value={b.Id}>{compagnies[b.IdCompagnie]}, {b.Libelle}</option>)}
                </select></label>
            )}
            {!creation.modele && (
              <label className="rb-champ"><span className="rb-champ-libelle">Compagnie *</span>
                <select className="form-control" value={creation.IdCompagnie} onChange={(e) => setCreation({ ...creation, IdCompagnie: Number(e.target.value) || '' })}>
                  <option value="">Choisir la compagnie</option>
                  {donnees.Compagnies.map((c) => <option key={c.IdCompagnie} value={c.IdCompagnie}>{c.RaisonSociale}</option>)}
                </select></label>
            )}
            <label className="rb-champ"><span className="rb-champ-libelle">Nom du barème *</span>
              <input className="form-control" maxLength={120} value={creation.Libelle} onChange={(e) => setCreation({ ...creation, Libelle: e.target.value })} /></label>
            <label className="rb-champ"><span className="rb-champ-libelle">Date d’effet</span>
              <input type="date" className="form-control" value={creation.DateEffet} onChange={(e) => setCreation({ ...creation, DateEffet: e.target.value })} /></label>
            <div className="rb-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setCreation(null)}>Annuler</button>
              <button type="button" className="btn btn-primary" onClick={creer} disabled={envoi || !creation.Libelle.trim() || !creation.IdCompagnie} aria-busy={envoi}>
                {envoi ? <Loader2 size={15} className="spin" /> : <Plus size={15} />} Créer
              </button>
            </div>
          </div>
        )}
      </Modal>
    </>
  );
};

export default BaremesAccessoires;
