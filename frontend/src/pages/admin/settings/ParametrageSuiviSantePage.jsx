import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Activity, BellRing, HeartHandshake, Landmark, Loader2, Lock, Users, Wallet } from 'lucide-react';
import { EnTeteParametrage, SectionParametrage } from '../../../components/admin/EnTeteParametrage';
import { LigneParametre } from '../../../components/admin/LigneParametre';
import { parametrageApi } from '../../../api/endpoints';
import { aLeDroit } from '../../../utils/droits';
import { messageErreurApi } from '../../../utils/financeUtils';
import { chargerParametrage } from '../../../utils/parametrage';
import { useToast } from '../../../context/ToastContext';

/* =========================================================================
   Réglages RAFAS et consommations santé (demande du 2026-12-17 : « augmente la possibilité d'action en tant qu'admin »).
   Valeurs qui étaient écrites dans le code (sante/rafas_modeles.py, sante/consommations*.py), réglages rafas.* et consommations.*
   de lephare_parametre (migration production 0262). Chaque partie se modifie avec le droit de son domaine, contrôlé aussi par le
   serveur (autorisations/garde.py, droit_reglage) : RAFAS = rafas.manage, consommations = consommations.fraude ; sans lui, lecture.
   ========================================================================= */

const ONGLETS = [
  {
    id: 'rafas', libelle: 'RAFAS', icone: HeartHandshake, droit: 'rafas.manage', libelleDroit: 'Gérer les conventions RAFAS et leur fonds',
    sections: [
      { groupe: 'rafas_fonds', titre: 'Fonds et honoraires', icone: Wallet, description: 'Proposés à chaque nouvel exercice ; un exercice garde ses propres valeurs.' },
      { groupe: 'rafas_colleges', titre: 'Collèges', icone: Users, description: "Proposés à chaque nouveau collège d'une convention." },
      { groupe: 'rafas_alertes', titre: 'Alertes et analyse', icone: BellRing, description: 'Contrôles du gestionnaire et analyse des dépenses.' },
      { groupe: 'rafas_convention', titre: 'Nouvelle convention', icone: Landmark, description: "Conditions proposées à la création d'une convention." },
    ],
  },
  {
    id: 'consommations', libelle: 'Consommations santé', icone: Activity, droit: 'consommations.fraude', libelleDroit: 'Détecter et instruire les anomalies santé',
    sections: [
      { groupe: 'consommations', titre: 'Seuils des contrôles', icone: BellRing, description: 'Oreole Santé et MINENE Santé.' },
    ],
  },
];

export const ParametrageSuiviSantePage = () => {
  const { error: toastError } = useToast();
  const [parametresUrl, setParametresUrl] = useSearchParams();
  const onglet = ONGLETS.find((o) => o.id === parametresUrl.get('onglet')) || ONGLETS[0];
  const [parametres, setParametres] = useState(null);

  useEffect(() => {
    parametrageApi.getParametres().then(setParametres)
      .catch((err) => { setParametres([]); toastError(`Réglages non chargés : ${messageErreurApi(err)}`); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const parGroupe = useMemo(() => {
    const groupes = {};
    (parametres || []).forEach((p) => { (groupes[p.Groupe] = groupes[p.Groupe] || []).push(p); });
    Object.values(groupes).forEach((l) => l.sort((a, b) => a.Ordre - b.Ordre));
    return groupes;
  }, [parametres]);

  const remplacer = (p) => {
    setParametres((liste) => liste.map((x) => (x.Cle === p.Cle ? p : x)));
    chargerParametrage(true);
  };

  const modifiable = aLeDroit(onglet.droit);
  const sections = onglet.sections.filter((s) => parGroupe[s.groupe]?.length);

  return (
    <div style={{ padding: '1.5rem' }}>
      <EnTeteParametrage
        icone={HeartHandshake}
        titre="Réglages RAFAS et consommations santé"
        description="Valeurs proposées aux nouvelles conventions RAFAS, alertes et seuils des contrôles des consommations santé."
        usage="Chaque modification s'applique aussitôt et est inscrite au journal d'audit. Les conventions et exercices déjà enregistrés gardent leurs valeurs."
      />

      <div style={{ display: 'flex', gap: '0.4rem', marginBottom: '1rem', flexWrap: 'wrap' }}>
        {ONGLETS.map((o) => (
          <button key={o.id} type="button" onClick={() => setParametresUrl({ onglet: o.id })}
            className={`btn ${onglet.id === o.id ? 'btn-primary' : 'btn-secondary'}`} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <o.icone size={15} /> {o.libelle}
          </button>
        ))}
      </div>

      {!modifiable && parametres && (
        <p className="reglages-lecture-seule"><Lock size={14} aria-hidden="true" /> Consultation seule : droit « {onglet.libelleDroit} » requis pour modifier.</p>
      )}
      {!parametres && <div style={{ color: 'var(--text-muted)' }}><Loader2 size={15} className="spin" /> Chargement…</div>}
      {parametres && !sections.length && (
        <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>
          Ces réglages apparaissent après la migration production 0262 ; d'ici là, les valeurs d'origine s'appliquent.
        </p>
      )}
      {sections.map((s) => (
        <SectionParametrage key={s.groupe} icone={s.icone} titre={s.titre} description={s.description}>
          {parGroupe[s.groupe].map((p) => (
            <LigneParametre key={p.Cle} parametre={p} onEnregistre={remplacer} lectureSeule={!modifiable} lignes={4} />
          ))}
        </SectionParametrage>
      ))}
      {onglet.id === 'consommations' && sections.length > 0 && (
        <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
          Délais de carence contrôlés : ceux de <Link to="/admin/settings/oreole-sante?onglet=surprimes">Réglages Oreole Santé</Link> et
          de <Link to="/admin/settings/sante">Réglages Santé MINENE</Link>.
        </p>
      )}
    </div>
  );
};

export default ParametrageSuiviSantePage;
