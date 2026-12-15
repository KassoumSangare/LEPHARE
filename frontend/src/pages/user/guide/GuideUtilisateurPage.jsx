import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowRight, BookOpen, Lightbulb, Printer, Search, X } from 'lucide-react';
import { securiteApi } from '../../../api/endpoints';
import { useAuth } from '../../../context/AuthContext';
import { useToast } from '../../../context/ToastContext';
import { DROIT_GUIDE } from '../../../utils/droits';
import { messageErreurApi } from '../../../utils/financeUtils';
import { surParametrage } from '../../../utils/parametrage';
import { chercherDansGuide, ecranOuvert, guideDuProfil } from './contenuGuide';
import { imprimerGuide } from './impressionGuide';
import { avecEspaces, morceaux } from './texteGuide';

/* =========================================================================
   GUIDE D'UTILISATION (/user/guide) : les consignes que les droits de l'utilisateur permettent, partie par partie.
   Avec « Consulter les rôles et droits », le guide de chaque profil se relit ici ; avec « Gérer les rôles », il s'active
   ici aussi, partie par partie (mêmes droits que dans Administration > Rôles, groupe « Guides »).
   ========================================================================= */

const Texte = ({ children }) => morceaux(children).map((m, i) => (
  m.libelle ? <strong key={i}>{m.texte}</strong> : <React.Fragment key={i}>{m.texte}</React.Fragment>
));

const Interrupteur = ({ actif, libelle, desactive, onChange }) => (
  <button type="button" role="switch" aria-checked={actif} aria-label={libelle} title={libelle} disabled={desactive}
    className="guide-interrupteur" onClick={() => onChange(!actif)}><span /></button>
);

const Consigne = ({ consigne, droits, onOuvrir }) => (
  <article className="guide-consigne">
    <h3>{consigne.titre}</h3>
    <ol>
      {consigne.etapes.map((etape) => <li key={etape}><span><Texte>{etape}</Texte></span></li>)}
    </ol>
    {consigne.retenir && <p className="guide-retenir"><Lightbulb size={15} aria-hidden="true" /><span><Texte>{consigne.retenir}</Texte></span></p>}
    {consigne.lien && ecranOuvert(consigne.lien, droits) && (
      <Link to={consigne.lien} className="guide-ecran" onClick={() => onOuvrir(consigne.lien)}>
        {avecEspaces(consigne.ecran)} <ArrowRight size={14} aria-hidden="true" />
      </Link>
    )}
  </article>
);

export const GuideUtilisateurPage = () => {
  const { user, droits, peut, switchSpace, rafraichirSession } = useAuth();
  const { success, error: toastError } = useToast();
  const [adresse, setAdresse] = useSearchParams();
  const [recherche, setRecherche] = useState('');
  const [roles, setRoles] = useState([]);
  const [envoi, setEnvoi] = useState(false);
  // Branches ouvertes à la saisie, lues après le premier affichage
  const [versionParametrage, setVersionParametrage] = useState(0);
  useEffect(() => surParametrage(() => setVersionParametrage((v) => v + 1)), []);

  const voitProfils = peut('roles.view');
  const gereProfils = peut('roles.manage');
  useEffect(() => {
    if (!voitProfils) return undefined;
    let actif = true;
    securiteApi.roles()
      .then((liste) => { if (actif) setRoles((liste || []).filter((r) => r.actif)); })
      .catch((err) => { if (actif) toastError(`Profils non chargés : ${messageErreurApi(err)}`); });
    return () => { actif = false; };
  }, [voitProfils]); // eslint-disable-line react-hooks/exhaustive-deps

  const changerAdresse = (valeurs) => setAdresse((p) => {
    const n = new URLSearchParams(p);
    Object.entries(valeurs).forEach(([cle, valeur]) => (valeur ? n.set(cle, valeur) : n.delete(cle)));
    return n;
  }, { replace: true });

  const mesDroits = useMemo(() => new Set(droits), [droits]);
  const profil = roles.find((r) => String(r.id) === adresse.get('profil')) || null;
  const droitsAffiches = useMemo(() => (profil ? new Set(profil.droits) : mesDroits), [profil, mesDroits]);
  const guideOuvert = droitsAffiches.has(DROIT_GUIDE);

  // Guide du profil : toutes ses parties utiles, activées ou non ; le mien : seulement celles qui me sont accordées
  const parties = useMemo(() => {
    const liste = guideDuProfil(droitsAffiches);
    return profil ? liste : liste.filter((p) => p.active);
  }, [droitsAffiches, profil, versionParametrage]); // eslint-disable-line react-hooks/exhaustive-deps
  const trouvees = useMemo(() => chercherDansGuide(parties, recherche), [parties, recherche]);
  const enRecherche = recherche.trim() !== '';
  const choisie = parties.find((p) => p.cle === adresse.get('partie')) || parties[0];
  const affichees = enRecherche ? trouvees : [choisie].filter(Boolean);
  const nomProfil = profil ? profil.libelle : user?.role_label || '';

  const ouvrirEcran = useCallback((lien) => switchSpace(lien.startsWith('/admin') ? 'admin' : 'user'), [switchSpace]);

  // Droits relus avant l'enregistrement : un réglage fait entre-temps dans Administration > Rôles est gardé
  const regler = async (codes, accorde, message) => {
    setEnvoi(true);
    try {
      const actuel = await securiteApi.role(profil.id);
      const nouveaux = new Set(actuel.droits);
      codes.forEach((code) => (accorde ? nouveaux.add(code) : nouveaux.delete(code)));
      const enregistre = await securiteApi.modifierRole(profil.id, { droits: [...nouveaux].sort() });
      setRoles((liste) => liste.map((r) => (r.id === profil.id ? { ...r, droits: enregistre.droits } : r)));
      success(message);
      rafraichirSession().catch(() => {});
    } catch (err) {
      toastError(`Guide non réglé : ${messageErreurApi(err)}`);
    } finally {
      setEnvoi(false);
    }
  };
  const reglerGuide = (accorde) => {
    // Première activation : les parties utiles au profil sont accordées avec l'onglet, à retirer ensuite une à une
    const aucune = !parties.some((p) => p.droit && p.active);
    const codes = [DROIT_GUIDE, ...(accorde && aucune ? parties.filter((p) => p.droit).map((p) => p.droit) : [])];
    regler(codes, accorde, accorde ? `Guide activé pour « ${profil.libelle} ».` : `Guide désactivé pour « ${profil.libelle} ».`);
  };
  const reglerPartie = (partie, accorde) => regler(
    [partie.droit], accorde, `Partie « ${partie.titre} » ${accorde ? 'activée' : 'désactivée'} pour « ${profil.libelle} ».`,
  );

  return (
    <div className="guide-page">
      <header className="guide-tete">
        <div>
          <h1 className="title-xl"><BookOpen size={24} aria-hidden="true" /> Guide d'utilisation</h1>
          <p>{nomProfil}</p>
        </div>
        <div className="guide-recherche">
          <Search size={16} aria-hidden="true" />
          <input type="text" className="form-control" value={recherche} onChange={(e) => setRecherche(e.target.value)}
            placeholder="Que voulez-vous faire ?" aria-label="Rechercher dans le guide" />
          {enRecherche && <button type="button" onClick={() => setRecherche('')} aria-label="Effacer la recherche"><X size={15} /></button>}
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => imprimerGuide(nomProfil, parties.filter((p) => p.active))}>
          <Printer size={16} /> Imprimer
        </button>
      </header>

      {voitProfils && roles.length > 0 && (
        <section className="guide-profils glass-panel" aria-label="Guide par profil">
          <div className="guide-puces" role="group" aria-label="Profil affiché">
            <button type="button" aria-pressed={!profil} onClick={() => changerAdresse({ profil: '', partie: '' })}>Mon guide</button>
            {roles.map((r) => (
              <button key={r.id} type="button" aria-pressed={profil?.id === r.id} onClick={() => changerAdresse({ profil: String(r.id), partie: '' })}>
                <span className={`guide-temoin${r.droits.includes(DROIT_GUIDE) ? ' actif' : ''}`} title={r.droits.includes(DROIT_GUIDE) ? 'Guide activé' : 'Guide non activé'} />
                {r.libelle}
              </button>
            ))}
          </div>
          {profil && (
            <div className="guide-activation">
              <strong>{guideOuvert ? 'Guide activé' : 'Guide non activé'}</strong>
              {gereProfils && <Interrupteur actif={guideOuvert} desactive={envoi} onChange={reglerGuide} libelle={`Guide du profil ${profil.libelle}`} />}
            </div>
          )}
        </section>
      )}

      <div className="guide-corps">
        <nav className="guide-sommaire glass-panel" aria-label="Parties du guide">
          {parties.map((partie) => {
            const Icone = partie.icone;
            const trouve = trouvees.find((p) => p.cle === partie.cle);
            const actuelle = !enRecherche && choisie?.cle === partie.cle;
            return (
              <div key={partie.cle} className={`guide-sommaire-ligne${actuelle ? ' actuelle' : ''}${partie.active ? '' : ' inactive'}`} style={{ '--ton': partie.couleur }}>
                <button type="button" aria-current={actuelle ? 'true' : undefined} onClick={() => { setRecherche(''); changerAdresse({ partie: partie.cle }); }}>
                  <Icone size={17} aria-hidden="true" />
                  <span>{partie.titre}</span>
                  <small>{enRecherche ? trouve?.consignes.length || 0 : partie.consignes.length}</small>
                </button>
                {profil && gereProfils && partie.droit && (
                  <Interrupteur actif={partie.active} desactive={envoi} onChange={(v) => reglerPartie(partie, v)} libelle={`Partie ${partie.titre}`} />
                )}
              </div>
            );
          })}
        </nav>

        <div className="guide-parties" key={`${profil?.id || 'moi'}-${enRecherche ? 'recherche' : choisie?.cle}`}>
          {affichees.map((partie) => {
            const Icone = partie.icone;
            return (
              <section key={partie.cle} className={partie.active ? '' : 'inactive'} style={{ '--ton': partie.couleur }} aria-labelledby={`guide-${partie.cle}`}>
                <h2 id={`guide-${partie.cle}`}>
                  <span className="guide-icone"><Icone size={18} aria-hidden="true" /></span>
                  {partie.titre}
                  {!partie.active && <small>Non activée pour ce profil</small>}
                </h2>
                <div className="guide-consignes">
                  {partie.consignes.map((c) => <Consigne key={c.cle} consigne={c} droits={mesDroits} onOuvrir={ouvrirEcran} />)}
                </div>
              </section>
            );
          })}
          {enRecherche && !trouvees.length && <p className="guide-vide">Aucune consigne ne correspond à « {recherche.trim()} ».</p>}
        </div>
      </div>
    </div>
  );
};

export default GuideUtilisateurPage;
