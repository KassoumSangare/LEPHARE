import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft, ArrowRight, Ban, Banknote, CheckCircle2, ChevronDown, Download, History, Loader2, Pencil, Plus, Search, Send,
} from 'lucide-react';
import { financeApi, settingsApi } from '../../../api/endpoints';
import { ChoixBanque } from '../../../components/cash/BanqueModal';
import { envoyerImagesCheque, ImagesCheque } from '../../../components/cash/ImagesCheque';
import { Anime, nombre, pluriel } from '../../../components/common/Cockpit';
import { MontantSaisi } from '../../../components/common/MontantSaisi';
import { useAuth } from '../../../context/AuthContext';
import { useToast } from '../../../context/ToastContext';
import { saisirTexte } from '../../../utils/dialogue';
import { exportToExcel } from '../../../utils/exportUtils';
import { valeursDistinctes } from '../../../utils/filtresAffaires';
import { aujourdhui, correspondRecherche, dateFr, messageErreurApi } from '../../../utils/financeUtils';
import { trierParLibelle } from '../../../utils/sortUtils';
import { ChequeReconnu } from './ChequeReconnu';
import { arrondi, envoyerAvecConfirmation, montantFr, useChequeReconnu } from './chequesOutils';

// Préencaissement des chèques de commission (demandes du 2026-12-14 : préenregistrer un chèque débité au fur et à mesure, puis
// « trop compliqué à utiliser, fais un design moderne »). Une seule page, trois vues, sans fenêtre ni onglet :
//   /admin/cheques-commissions                  les chèques, en cartes
//   /admin/cheques-commissions?cheque=nouveau   saisie sur un chèque dessiné (compagnie, montant, banque, n°)
//   /admin/cheques-commissions?cheque=<id>      le chèque et les commissions à cocher ; son solde diminue à chaque case cochée
// Montants calculés d'office, au plus le solde du chèque : aucun dépassement possible. Serveur : production/cheques_commission.py.
const francsChq = (n) => `${montantFr(n)} F`;
const somme = (liste, cle) => arrondi(liste.reduce((s, x) => s + (Number(x[cle]) || 0), 0));
const sommeParts = (parts) => arrondi([...parts.values()].reduce((s, v) => s + v, 0));
const termine = (c) => c.Solde <= 0;
const MontantAnime = ({ valeur, duree = 350 }) => <Anime valeur={valeur} format={francsChq} duree={duree} entier={Number.isInteger(valeur)} />;

const Recherche = ({ valeur, onChange, placeholder, libelle }) => (
  <label className="chq-recherche">
    <Search size={16} aria-hidden="true" />
    <input type="search" className="form-control" value={valeur} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={libelle} />
  </label>
);

// ------------------------------------------------------------------ chèque dessiné
// enCours : montant des commissions cochées, pas encore débité (le solde affiché en tient compte)
const CarteCheque = ({ cheque, enCours = 0, action }) => {
  const annule = cheque.Statut === 'ANNULE';
  const part = (n) => `${cheque.Montant > 0 ? Math.min(100, (n * 100) / cheque.Montant) : 0}%`;
  let libelle = 'Reste à utiliser';
  if (annule) libelle = 'Chèque annulé';
  else if (termine(cheque)) libelle = 'Entièrement utilisé';
  else if (enCours > 0) libelle = 'Restera sur le chèque';
  const contenu = (
    <>
      <span className="chq-carte-tete">
        <span className="chq-banque">{cheque.Banque}</span>
        <span className="chq-numero">N° {cheque.Numero}</span>
      </span>
      <span className="chq-carte-solde">
        <span className="chq-libelle">{libelle}</span>
        <strong>{annule ? francsChq(cheque.Montant) : <MontantAnime valeur={arrondi(cheque.Solde - enCours)} />}</strong>
      </span>
      <span className="chq-barre" role="img" aria-label={`Utilisé : ${francsChq(cheque.Debite + enCours)} sur ${francsChq(cheque.Montant)}`}>
        <span className="utilise" style={{ width: part(cheque.Debite) }} />
        <span className="en-cours" style={{ width: part(enCours) }} />
      </span>
      <span className="chq-carte-pied">
        <span>{cheque.Compagnie}</span>
        <span>sur {francsChq(cheque.Montant)}</span>
      </span>
    </>
  );
  const classe = `chq-carte${annule ? ' annule' : termine(cheque) ? ' epuise' : ''}`;
  return action ? (
    <button type="button" className={classe} onClick={action} aria-label={`Ouvrir le chèque ${cheque.Numero}, ${cheque.Compagnie}`}>
      {contenu}
      <span className="chq-ouvrir" aria-hidden="true">{termine(cheque) ? 'Voir' : 'Utiliser'} <ArrowRight size={15} /></span>
    </button>
  ) : <div className={`${classe} grande`}>{contenu}</div>;
};

// ------------------------------------------------------------------ vue 1 : les chèques
const ListeCheques = ({ cheques, onOuvrir, onNouveau }) => {
  const { peut } = useAuth();
  const [termines, setTermines] = useState(false);
  const [recherche, setRecherche] = useState('');
  const [compagnie, setCompagnie] = useState('');
  const compagnies = valeursDistinctes(cheques || [], (c) => c.Compagnie);
  const liste = (cheques || []).filter((c) => !compagnie || c.Compagnie === compagnie);
  const enCours = liste.filter((c) => !termine(c));
  const finis = liste.filter(termine);
  const affiches = (termines ? finis : enCours)
    .filter((c) => correspondRecherche(recherche, [c.Numero, c.Banque, c.Compagnie, c.Notes, c.Montant, c.Solde]));
  const boutonNouveau = peut('commissions.validate') && (
    <button type="button" className="btn btn-primary chq-principal" onClick={onNouveau}><Plus size={18} /> Nouveau chèque</button>
  );
  const exporter = () => exportToExcel({
    filename: `Cheques_Commissions_${aujourdhui()}`,
    title: 'CHÈQUES DE COMMISSION',
    subtitle: `Situation au ${dateFr(aujourdhui())}${compagnie ? ` - ${compagnie}` : ''}`,
    headers: ['N° du chèque', 'Banque', 'Compagnie', 'Reçu le', 'Montant', 'Débité', 'Solde', 'Statut'],
    rows: liste.map((c) => [c.Numero, c.Banque, c.Compagnie, dateFr(c.DateReception), montantFr(c.Montant), montantFr(c.Debite), montantFr(c.Solde), c.LibelleStatut]),
  });

  return (
    <>
      <header className="chq-accueil">
        <div>
          <h1>Préencaissement des chèques</h1>
          <p><strong><MontantAnime valeur={somme(enCours, 'Solde')} duree={700} /></strong> à utiliser sur {pluriel(enCours.length, 'chèque', 'chèques')}</p>
        </div>
        {liste.length > 0 && boutonNouveau}
      </header>

      {liste.length > 0 && (
        <div className="chq-outils">
          <div className="cockpit-segments" role="group" aria-label="Chèques affichés">
            {[[false, 'En cours', enCours], [true, 'Terminés', finis]].map(([cle, libelle, groupe]) => (
              <button key={libelle} type="button" aria-pressed={termines === cle} className={termines === cle ? 'actif' : ''} onClick={() => setTermines(cle)}>
                {libelle} <span className="cm-compte">{nombre(groupe.length)}</span>
              </button>
            ))}
          </div>
          {compagnies.length > 1 && (
            <select className={`form-control chq-filtre${compagnie ? ' fa-actif' : ''}`} value={compagnie} onChange={(e) => setCompagnie(e.target.value)} aria-label="Compagnie">
              <option value="">Toutes les compagnies</option>
              {compagnies.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          )}
          {(liste.length > 6 || recherche) && <Recherche valeur={recherche} onChange={setRecherche} placeholder="N°, banque, compagnie…" libelle="Rechercher un chèque" />}
          <button type="button" className="chq-lien droite" onClick={exporter}><Download size={15} /> Excel</button>
        </div>
      )}

      {cheques === null && <div className="chq-grille" aria-busy="true">{[0, 1, 2].map((i) => <div key={i} className="chq-carte chq-attente" />)}</div>}
      {affiches.length > 0 && <div className="chq-grille">{affiches.map((c) => <CarteCheque key={c.IdCheque} cheque={c} action={() => onOuvrir(c.IdCheque)} />)}</div>}
      {cheques !== null && !affiches.length && (
        <div className="chq-panneau chq-vide">
          <span className="chq-vide-icone" aria-hidden="true"><Banknote size={30} /></span>
          <strong>{recherche ? 'Aucun chèque trouvé' : termines ? 'Aucun chèque terminé' : 'Aucun chèque en cours'}</strong>
          {!liste.length && boutonNouveau}
        </div>
      )}
    </>
  );
};

// ------------------------------------------------------------------ vue 2 : saisie (ou correction) sur un chèque dessiné
const SaisieCheque = ({ cheque = null, compagnies, banques, onRetour, onEnregistre, onOuvrir }) => {
  const { success, error: toastError } = useToast();
  const [saisie, setSaisie] = useState({
    IdCompagnie: String(cheque?.IdCompagnie || ''), IdBanque: String(cheque?.IdBanque || ''), Numero: cheque?.Numero || '', Montant: cheque?.Montant ?? null,
    DateCheque: cheque?.DateCheque || '', DateReception: cheque?.DateReception || aujourdhui(), Notes: cheque?.Notes || '',
  });
  const [envoi, setEnvoi] = useState(false);
  // Image du chèque (photo ou PDF) : jointe une fois le chèque enregistré
  const [images, setImages] = useState([]);
  const fige = cheque?.Debite > 0; // déjà débité : compagnie, banque et n° ne changent plus
  const poser = (cle, valeur) => setSaisie((s) => ({ ...s, [cle]: valeur }));
  const champ = (cle) => (e) => poser(cle, e.target.value);
  // Nouveau chèque dont le n° est déjà préenregistré : ouvert pour être débité, plutôt que saisi une seconde fois
  const reconnu = useChequeReconnu(cheque ? '' : saisie.Numero);
  const memeCheque = reconnu.cheques.some((c) => String(c.IdBanque) === String(saisie.IdBanque));

  const enregistrer = async (e) => {
    e.preventDefault();
    setEnvoi(true);
    try {
      const resultat = await envoyerAvecConfirmation((accord) => (cheque
        ? financeApi.corrigerChequeCommission(cheque.IdCheque, { ...saisie, ...accord })
        : financeApi.preenregistrerCheque({ ...saisie, ...accord })));
      if (!resultat) return;
      success(cheque ? `Chèque ${resultat.Numero} corrigé.` : `Chèque ${resultat.Numero} de ${francsChq(resultat.Montant)} enregistré.`);
      if (!cheque && images.length) {
        const echecs = await envoyerImagesCheque('commission', resultat.IdCheque, images);
        if (echecs.length) toastError(`Image du chèque non enregistrée (${echecs.map((x) => x.erreur).join(', ')}) : joignez-la depuis la fiche du chèque.`);
      }
      onEnregistre(resultat);
    } catch (err) {
      toastError(`Chèque non enregistré : ${messageErreurApi(err)}`);
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <form className="chq-saisie" onSubmit={enregistrer}>
      <button type="button" className="chq-lien" onClick={onRetour}><ArrowLeft size={16} /> Retour</button>
      <h1>{cheque ? `Corriger le chèque ${cheque.Numero}` : 'Nouveau chèque'}</h1>
      <div className="chq-papier">
        <div>
          <label htmlFor="chq-compagnie">Compagnie</label>
          <select id="chq-compagnie" className="form-control" required disabled={fige} value={saisie.IdCompagnie} onChange={champ('IdCompagnie')}>
            <option value="">Choisir</option>
            {trierParLibelle(compagnies, (c) => c.RaisonSociale).map((c) => <option key={c.IdCompagnie ?? c.id} value={c.IdCompagnie ?? c.id}>{c.RaisonSociale}</option>)}
          </select>
        </div>
        <div className="chq-montant">
          <label htmlFor="chq-montant">Montant</label>
          <MontantSaisi id="chq-montant" required suffixe="F" placeholder="0" value={saisie.Montant ?? ''} onChange={(v) => poser('Montant', v)} />
        </div>
        <div>
          <label htmlFor="chq-banque">Banque</label>
          {fige ? <input id="chq-banque" className="form-control" disabled value={cheque.Banque} /> : (
            <ChoixBanque id="chq-banque" banques={banques} required value={saisie.IdBanque} onChange={(v) => poser('IdBanque', v)} />
          )}
        </div>
        <div className="chq-no">
          <label htmlFor="chq-numero">N° du chèque</label>
          <input id="chq-numero" className="form-control" required maxLength={50} autoComplete="off" disabled={fige} value={saisie.Numero} onChange={champ('Numero')} />
        </div>
      </div>
      {reconnu.cheques.map((c) => (
        <ChequeReconnu key={c.IdCheque} cheque={c} ton={termine(c) ? 'alerte' : 'reconnu'} titre={termine(c) ? 'Chèque déjà débité en entier' : 'Chèque déjà préenregistré'}>
          <button type="button" className="btn btn-secondary" onClick={() => onOuvrir(c.IdCheque)}>{termine(c) ? 'Voir ce chèque' : 'Débiter ce chèque'}</button>
        </ChequeReconnu>
      ))}
      {reconnu.dejaEncaisse && <p className="chq-deja" role="status">{reconnu.dejaEncaisse}</p>}
      {!cheque && <ImagesCheque origine="commission" enAttente={images} setEnAttente={setImages} />}
      <details className="chq-plus" open={Boolean(cheque)}>
        <summary><ChevronDown size={16} aria-hidden="true" /> Dates et observations</summary>
        <div>
          <div>
            <label htmlFor="chq-reception">Reçu le</label>
            <input id="chq-reception" type="date" className="form-control" required max={aujourdhui()} value={saisie.DateReception} onChange={champ('DateReception')} />
          </div>
          <div>
            <label htmlFor="chq-date">Date du chèque</label>
            <input id="chq-date" type="date" className="form-control" value={saisie.DateCheque} onChange={champ('DateCheque')} />
          </div>
          <div className="large">
            <label htmlFor="chq-notes">Observations</label>
            <input id="chq-notes" className="form-control" maxLength={500} value={saisie.Notes} onChange={champ('Notes')} />
          </div>
        </div>
      </details>
      <button type="submit" className="btn btn-primary chq-principal" disabled={envoi || memeCheque}>
        {envoi ? <Loader2 size={18} className="spin" /> : <CheckCircle2 size={18} />} {cheque ? 'Enregistrer' : 'Enregistrer le chèque'}
      </button>
    </form>
  );
};

// ------------------------------------------------------------------ vue 3 : les commissions réglées par le chèque
// Commissions réclamées de la compagnie, par bordereau : une case coche tout le bordereau, ses lignes se déplient au besoin
const Commissions = ({ cheque, onCocher, onDebite }) => {
  const { success, error: toastError } = useToast();
  const navigate = useNavigate();
  const [lignes, setLignes] = useState(null);
  const [parts, setParts] = useState(new Map()); // IdDetailReversement -> montant réglé
  const [ouverts, setOuverts] = useState(new Set());
  const [recherche, setRecherche] = useState('');
  const [produit, setProduit] = useState('');
  const [edition, setEdition] = useState(null); // { id, valeur } : montant en cours de modification
  const [complement, setComplement] = useState({ DatePaiement: aujourdhui(), Notes: '' });
  const [envoi, setEnvoi] = useState(false);

  useEffect(() => {
    let annule = false;
    financeApi.commissions({ compagnie: cheque.IdCompagnie, statut: 'RECLAMEES' })
      .then((r) => {
        if (annule) return;
        const liste = (r.Lignes || []).filter((l) => l.Reste > 0 && l.IdReclamation);
        setLignes(liste);
        // Un seul bordereau : ses commissions sont visibles d'emblée
        if (new Set(liste.map((l) => l.IdReclamation)).size === 1) setOuverts(new Set([liste[0].IdReclamation]));
      })
      .catch((err) => {
        if (annule) return;
        setLignes([]);
        toastError(`Commissions indisponibles : ${messageErreurApi(err)}`);
      });
    return () => { annule = true; };
  }, [cheque.IdCheque, cheque.IdCompagnie, cheque.Debite]); // eslint-disable-line react-hooks/exhaustive-deps

  const total = sommeParts(parts);
  const restant = arrondi(cheque.Solde - total);
  useEffect(() => { onCocher(total); }, [total]); // eslint-disable-line react-hooks/exhaustive-deps

  const branches = [...new Map((lignes || []).map((l) => [l.IdProduit, l.Assurance || l.Branche])).entries()].sort((a, b) => a[1].localeCompare(b[1], 'fr'));
  const visibles = (lignes || []).filter((l) => (!produit || String(l.IdProduit) === produit) && correspondRecherche(recherche, [l.Client, l.NumeroPolice, l.NumeroQuittance, l.Reclamation, l.Reste]));
  const groupes = [];
  visibles.forEach((l) => {
    let g = groupes.find((x) => x.id === l.IdReclamation);
    if (!g) {
      g = { id: l.IdReclamation, reference: l.Reclamation, date: l.DateReclamation, lignes: [] };
      groupes.push(g);
    }
    g.lignes.push(l);
  });
  groupes.sort((a, b) => a.id - b.id);
  const aCocher = visibles.filter((l) => !parts.has(l.IdDetailReversement));

  // Cochées dans l'ordre, chacune à son reste dû, la dernière à ce qui reste sur le chèque
  const cocher = (cibles) => setParts((p) => {
    const suivant = new Map(p);
    let disponible = arrondi(cheque.Solde - sommeParts(p));
    cibles.forEach((l) => {
      if (suivant.has(l.IdDetailReversement) || disponible <= 0) return;
      const part = arrondi(Math.min(l.Reste, disponible));
      suivant.set(l.IdDetailReversement, part);
      disponible = arrondi(disponible - part);
    });
    return suivant;
  });
  const decocher = (cibles) => setParts((p) => {
    const suivant = new Map(p);
    cibles.forEach((l) => suivant.delete(l.IdDetailReversement));
    return suivant;
  });
  // Montant modifié : au plus le reste dû et le solde du chèque ; vide ou nul, la commission est décochée
  const validerMontant = (l) => {
    if (edition?.id !== l.IdDetailReversement) return;
    const part = arrondi(Math.min(edition.valeur || 0, l.Reste, restant + (parts.get(l.IdDetailReversement) || 0)));
    if (part > 0) setParts((p) => new Map(p).set(l.IdDetailReversement, part)); else decocher([l]);
    setEdition(null);
  };
  const basculerGroupe = (id) => setOuverts((o) => {
    const suivant = new Set(o);
    if (suivant.has(id)) suivant.delete(id); else suivant.add(id);
    return suivant;
  });

  const debiter = async () => {
    setEnvoi(true);
    try {
      const resultat = await financeApi.debiterCheque(cheque.IdCheque, {
        ...complement, Affaires: [...parts].map(([IdDetailReversement, Montant]) => ({ IdDetailReversement, Montant })),
      });
      success(`${francsChq(total)} débités sur ${pluriel(parts.size, 'commission', 'commissions')}.`);
      setParts(new Map());
      onDebite(resultat);
    } catch (err) {
      toastError(`Chèque non débité : ${messageErreurApi(err)}`);
    } finally {
      setEnvoi(false);
    }
  };

  if (lignes === null) return <div className="chq-panneau chq-chargement"><Loader2 size={20} className="spin" /> Chargement des commissions…</div>;
  if (!lignes.length) {
    return (
      <div className="chq-panneau chq-vide">
        <span className="chq-vide-icone" aria-hidden="true"><Send size={28} /></span>
        <strong>Aucune commission réclamée à {cheque.Compagnie}</strong>
        <button type="button" className="btn btn-secondary chq-principal" onClick={() => navigate('/admin/commissions')}>Réclamer des commissions <ArrowRight size={17} /></button>
      </div>
    );
  }
  return (
    <div className="chq-panneau">
      <div className="chq-panneau-tete">
        <h2>Que règle ce chèque ?</h2>
        {parts.size > 0 && <button type="button" className="chq-lien" onClick={() => setParts(new Map())}>Tout décocher</button>}
        {aCocher.length > 0 && restant > 0 && <button type="button" className="chq-lien" onClick={() => cocher(aCocher)}>Tout cocher</button>}
      </div>
      {(lignes.length > 8 || branches.length > 1) && (
        <div className="chq-outils">
          {lignes.length > 8 && <Recherche valeur={recherche} onChange={setRecherche} placeholder="Client, police, quittance, bordereau…" libelle="Rechercher une commission" />}
          {branches.length > 1 && (
            <select className={`form-control chq-filtre${produit ? ' fa-actif' : ''}`} value={produit} onChange={(e) => setProduit(e.target.value)} aria-label="Produit">
              <option value="">Tous les produits</option>
              {branches.map(([id, libelle]) => <option key={id} value={String(id)}>{libelle}</option>)}
            </select>
          )}
        </div>
      )}
      <div className="chq-groupes">
        {groupes.map((g) => {
          const cochees = g.lignes.filter((l) => parts.has(l.IdDetailReversement));
          const tout = cochees.length === g.lignes.length;
          const reste = somme(g.lignes, 'Reste');
          const pris = arrondi(cochees.reduce((s, l) => s + parts.get(l.IdDetailReversement), 0));
          const ouvert = ouverts.has(g.id) || Boolean(recherche || produit);
          return (
            <section key={g.id} className={`chq-groupe${cochees.length ? ' choisi' : ''}`}>
              <div className="chq-groupe-tete">
                <label>
                  <input type="checkbox" checked={tout} disabled={!cochees.length && restant <= 0} aria-label={`Bordereau ${g.reference}`}
                    ref={(el) => { if (el) el.indeterminate = cochees.length > 0 && !tout; }}
                    onChange={() => (tout || (cochees.length > 0 && restant <= 0) ? decocher(g.lignes) : cocher(g.lignes))} />
                  <span className="texte">
                    <strong>Bordereau {g.reference}</strong>
                    <span>{pluriel(g.lignes.length, 'commission', 'commissions')}{g.date ? ` - ${dateFr(g.date)}` : ''}</span>
                  </span>
                  <span className="montant">{francsChq(pris || reste)}{pris > 0 && pris < reste && <small>sur {francsChq(reste)}</small>}</span>
                </label>
                <button type="button" className={`chq-deplier${ouvert ? ' ouvert' : ''}`} onClick={() => basculerGroupe(g.id)} aria-expanded={ouvert}
                  aria-label={`Commissions du bordereau ${g.reference}`}><ChevronDown size={18} /></button>
              </div>
              {ouvert && (
                <ul>
                  {g.lignes.map((l) => {
                    const id = l.IdDetailReversement;
                    const part = parts.get(id);
                    const cochee = part !== undefined;
                    return (
                      <li key={id} className={cochee ? 'choisi' : restant <= 0 ? 'bloque' : undefined}>
                        <label>
                          <input type="checkbox" checked={cochee} disabled={!cochee && restant <= 0} onChange={() => (cochee ? decocher([l]) : cocher([l]))} />
                          <span className="texte"><strong>{l.Client || l.NumeroPolice}</strong><span>{l.NumeroPolice} - quittance {l.NumeroQuittance}</span></span>
                        </label>
                        {cochee && edition?.id === id && (
                          <MontantSaisi className="form-control chq-edition" autoFocus value={edition.valeur} aria-label={`Montant réglé, quittance ${l.NumeroQuittance}`}
                            onChange={(v) => setEdition({ id, valeur: v })} onBlur={() => validerMontant(l)}
                            onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }} />
                        )}
                        {cochee && edition?.id !== id && (
                          <button type="button" className="montant" onClick={() => setEdition({ id, valeur: part })} title="Modifier le montant" aria-label={`${francsChq(part)}, modifier le montant`}>
                            <span>{francsChq(part)}{part < l.Reste && <small>sur {francsChq(l.Reste)}</small>}</span><Pencil size={13} aria-hidden="true" />
                          </button>
                        )}
                        {!cochee && <span className="montant">{francsChq(l.Reste)}</span>}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          );
        })}
        {!groupes.length && <div className="chq-vide"><strong>Aucune commission trouvée</strong></div>}
      </div>
      <details className="chq-plus">
        <summary><ChevronDown size={16} aria-hidden="true" /> Date et observations</summary>
        <div>
          <div>
            <label htmlFor="chq-debit">Date du règlement</label>
            <input id="chq-debit" type="date" className="form-control" min={cheque.DateReception} value={complement.DatePaiement}
              onChange={(e) => setComplement((c) => ({ ...c, DatePaiement: e.target.value }))} />
          </div>
          <div className="large">
            <label htmlFor="chq-obs">Observations</label>
            <input id="chq-obs" className="form-control" maxLength={500} value={complement.Notes} onChange={(e) => setComplement((c) => ({ ...c, Notes: e.target.value }))} />
          </div>
        </div>
      </details>
      <div className="chq-barre-action">
        <button type="button" className="btn btn-primary chq-principal" disabled={!parts.size || envoi || edition !== null} onClick={debiter}>
          {envoi ? <Loader2 size={18} className="spin" /> : parts.size > 0 && <CheckCircle2 size={18} />}
          {parts.size ? `Débiter ${francsChq(total)}` : 'Cochez les commissions réglées'}
        </button>
      </div>
    </div>
  );
};

const Historique = ({ cheque, onAnnuler }) => {
  const { peut } = useAuth();
  if (!cheque.Debits?.length) return null;
  return (
    <section className="chq-panneau chq-historique">
      <h2><History size={17} aria-hidden="true" /> Déjà débité</h2>
      {cheque.Debits.map((d) => (
        <details key={d.IdPaiement} className={d.Annule ? 'annule' : undefined}>
          <summary>
            <span className="texte"><strong>{dateFr(d.DatePaiement)}</strong><span>{d.Annule ? `Annulé : ${d.MotifAnnulation}` : pluriel(d.Affaires.length, 'commission', 'commissions')}</span></span>
            <span className="montant">{francsChq(d.Montant)}</span>
            <ChevronDown size={16} aria-hidden="true" />
          </summary>
          <ul>
            {d.Affaires.map((a) => (
              <li key={a.NumeroQuittance}>
                <span className="texte"><strong>{a.Client || a.NumeroPolice}</strong><span>quittance {a.NumeroQuittance}{a.Bordereau ? ` - bordereau ${a.Bordereau}` : ''}</span></span>
                <span className="montant">{francsChq(a.Montant)}</span>
              </li>
            ))}
          </ul>
          <div className="chq-historique-pied">
            <span>{[d.Reference, d.Auteur, d.Notes].filter(Boolean).join(' - ')}</span>
            {!d.Annule && peut('commissions.cancel') && <button type="button" className="chq-lien danger" onClick={() => onAnnuler(d)}>Annuler ce débit</button>}
          </div>
        </details>
      ))}
    </section>
  );
};

const UtiliserCheque = ({ cheque, onRetour, onCorriger, onChange }) => {
  const { peut } = useAuth();
  const { success, error: toastError } = useToast();
  const [enCours, setEnCours] = useState(0);
  const actif = cheque.Solde > 0 && peut('commissions.validate');
  // Annulation du chèque ou d'un débit : motif, puis fiche à jour
  const annuler = async ({ envoyer, fait, ...boite }) => {
    const motif = await saisirTexte({ ton: 'danger', message: "Motif de l'annulation :", minimum: 5, annuler: 'Revenir', ...boite });
    if (motif === null) return;
    try {
      onChange(await envoyer(motif));
      success(fait);
    } catch (err) {
      toastError(messageErreurApi(err));
    }
  };
  const annulerCheque = () => annuler({
    titre: `Annuler le chèque ${cheque.Numero} ?`, placeholder: 'Chèque rendu, impayé, saisi par erreur…', confirmer: 'Annuler le chèque',
    envoyer: (motif) => financeApi.annulerChequeCommission(cheque.IdCheque, motif), fait: `Chèque ${cheque.Numero} annulé.`,
  });
  const annulerDebit = (d) => annuler({
    titre: `Annuler le débit de ${francsChq(d.Montant)} ?`, placeholder: 'Mauvaise commission, montant erroné…', confirmer: 'Annuler le débit',
    consequences: `${francsChq(d.Montant)} reviennent sur le chèque.`,
    envoyer: (motif) => financeApi.annulerDebitCheque(cheque.IdCheque, d.IdPaiement, motif), fait: `Débit de ${francsChq(d.Montant)} annulé.`,
  });

  return (
    <>
      <button type="button" className="chq-lien" onClick={onRetour}><ArrowLeft size={16} /> Tous les chèques</button>
      <div className="chq-fiche">
        <aside>
          <CarteCheque cheque={cheque} enCours={actif ? enCours : 0} />
          <div className="chq-infos">
            <span>Reçu le {dateFr(cheque.DateReception)}{cheque.EnregistrePar ? ` - ${cheque.EnregistrePar}` : ''}</span>
            {cheque.Notes && <span>{cheque.Notes}</span>}
            {cheque.Statut === 'ANNULE' && <span>Annulé le {dateFr(cheque.AnnuleLe)} : {cheque.MotifAnnulation}</span>}
          </div>
          <ImagesCheque origine="commission" idObjet={cheque.IdCheque} />
          {cheque.Statut !== 'ANNULE' && (
            <div className="chq-gestion">
              {peut('commissions.validate') && <button type="button" className="chq-lien" onClick={onCorriger}><Pencil size={14} /> Corriger</button>}
              {peut('commissions.cancel') && cheque.Statut === 'DISPONIBLE' && <button type="button" className="chq-lien danger" onClick={annulerCheque}><Ban size={14} /> Annuler le chèque</button>}
            </div>
          )}
        </aside>
        <div className="chq-contenu">
          {actif && <Commissions cheque={cheque} onCocher={setEnCours} onDebite={onChange} />}
          {cheque.Statut === 'SOLDE' && (
            <div className="chq-panneau chq-vide reussi">
              <span className="chq-vide-icone" aria-hidden="true"><CheckCircle2 size={32} /></span>
              <strong>Chèque entièrement utilisé</strong>
              <button type="button" className="btn btn-secondary chq-principal" onClick={onRetour}>Tous les chèques</button>
            </div>
          )}
          <Historique cheque={cheque} onAnnuler={annulerDebit} />
        </div>
      </div>
    </>
  );
};

// ------------------------------------------------------------------ page
export const ChequesCommissionPage = () => {
  const { error: toastError } = useToast();
  const [params, setParams] = useSearchParams();
  const vue = params.get('cheque');
  const [cheques, setCheques] = useState(null);
  const [cheque, setCheque] = useState(null);
  const [correction, setCorrection] = useState(false);
  const [compagnies, setCompagnies] = useState([]);
  const [banques, setBanques] = useState([]);
  const aller = (id) => setParams(id ? { cheque: String(id) } : {});

  useEffect(() => {
    settingsApi.getCompanies().then((l) => setCompagnies(Array.isArray(l) ? l : [])).catch(() => {});
    settingsApi.getBanques().then((l) => setBanques(Array.isArray(l) ? l : [])).catch(() => {});
  }, []);
  // Liste relue à chaque retour ; chèque relu à son ouverture, sauf s'il vient d'être enregistré
  useEffect(() => {
    let annule = false;
    setCorrection(false);
    if (!vue) {
      setCheque(null);
      financeApi.chequesCommission({}).then((r) => { if (!annule) setCheques(r.Cheques || []); }).catch((err) => {
        if (annule) return;
        setCheques((c) => c || []);
        toastError(`Chèques indisponibles : ${messageErreurApi(err)}`);
      });
    } else if (vue !== 'nouveau' && String(cheque?.IdCheque) !== vue) {
      setCheque(null);
      financeApi.chequeCommission(vue).then((c) => { if (!annule) setCheque(c); }).catch((err) => {
        if (annule) return;
        toastError(`Chèque indisponible : ${messageErreurApi(err)}`);
        aller(null);
      });
    }
    return () => { annule = true; };
  }, [vue]); // eslint-disable-line react-hooks/exhaustive-deps

  let contenu;
  if (!vue) contenu = <ListeCheques cheques={cheques} onOuvrir={aller} onNouveau={() => aller('nouveau')} />;
  else if (vue === 'nouveau') {
    contenu = (
      <SaisieCheque compagnies={compagnies} banques={banques} onRetour={() => aller(null)} onOuvrir={aller}
        onEnregistre={(c) => { setCheque(c); setParams({ cheque: String(c.IdCheque) }, { replace: true }); }} />
    );
  } else if (!cheque) contenu = <div className="chq-chargement"><Loader2 size={20} className="spin" /> Chargement…</div>;
  else if (correction) {
    contenu = (
      <SaisieCheque cheque={cheque} compagnies={compagnies} banques={banques} onRetour={() => setCorrection(false)}
        onEnregistre={(c) => { setCheque(c); setCorrection(false); }} />
    );
  } else contenu = <UtiliserCheque cheque={cheque} onRetour={() => aller(null)} onCorriger={() => setCorrection(true)} onChange={setCheque} />;

  return (
    <div className="cockpit chq">
      <div key={`${vue || 'liste'}${correction ? '-correction' : ''}`} className="chq-vue">{contenu}</div>
    </div>
  );
};

export default ChequesCommissionPage;
