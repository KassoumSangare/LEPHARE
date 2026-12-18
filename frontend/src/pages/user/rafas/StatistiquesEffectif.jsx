import React, { useEffect, useState } from 'react';
import { CalendarDays, FileDown, Home, Loader2, MapPin, TriangleAlert, UserMinus, UserPlus, Users } from 'lucide-react';
import { rafasApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { messageErreurApi } from '../../../utils/financeUtils';
import { Pyramide } from '../sante/consommations/graphiques';
import { Carte, Tableau, Tuile, dateFr, decimal, entier, francs, nomFichier, pct, telecharger } from './rafasCommun';

/* Statistiques de l'effectif, une entreprise à la fois (demande du 2026-12-18 : EXAT AGRICULTURE et CLUB SAINT MICHEL sont deux entreprises
   distinctes) : zone de concentration, sexe, collège AM/O ou CADRES, statut, âge, organisation par collège, mouvements (comparaison avec un
   effectif précédent, incorporations et retraits enregistrés, entrées par mois), points à vérifier. Données : GET
   /api/rafas/conventions/<id>/statistiques/ ; classeur Excel de l'entreprise affichée. */

const VUES = [
  { cle: 'zones-sexe', libelle: 'Zones et sexe', zones: true },
  { cle: 'zones-statut', libelle: 'Zones et statut', zones: true },
  { cle: 'zones-detail', libelle: 'Zones, sexe et statut', zones: true },
  { cle: 'colleges', libelle: 'Collèges' },
  { cle: 'ages', libelle: 'Âges' },
  { cle: 'organisation', libelle: 'Organisation par collège' },
  { cle: 'mouvements', libelle: 'Mouvements' },
  { cle: 'verifier', libelle: 'À vérifier' },
];
const STATUTS = { A: 'Assurés', C: 'Conjoints', E: 'Enfants', Autres: 'Autres', Total: 'Total' };
const classe = (niveau) => (niveau === 'total' ? 'rafas-ligne-total' : niveau === 'college' ? 'rafas-ligne-categorie' : undefined);
const Nb = ({ v, fort }) => <td className="cs-nombre">{fort ? <strong>{entier(v)}</strong> : entier(v)}</td>;
const Pc = ({ v }) => <td className="cs-nombre">{pct(v, 1)}</td>;

const Bascule = ({ choix, valeur, onChoix, libelle }) => (
  <div className="rafas-repartition-bascule rafas-stats-bascule" role="group" aria-label={libelle}>
    {choix.map(([cle, texte, compte]) => (
      <button key={cle} type="button" aria-pressed={valeur === cle} onClick={() => onChoix(cle)}>
        {texte}{compte ? <span className="rafas-stats-compte">{entier(compte)}</span> : null}
      </button>
    ))}
  </div>
);

// En-têtes F, M et N.R. (sexe non renseigné : personne absente des fichiers du gestionnaire)
const enTetesSexe = (nr, premier) => (
  <>
    <th className={`cs-nombre${premier ? ' rafas-groupe' : ''}`} title="Femmes">F</th><th className="cs-nombre" title="Hommes">M</th>
    {nr && <th className="cs-nombre" title="Sexe non renseigné">N.R.</th>}
  </>
);
const cellulesSexe = (d, nr, premier) => (
  <>
    <td className={`cs-nombre${premier ? ' rafas-groupe' : ''}`}>{entier(d.F)}</td><td className="cs-nombre">{entier(d.M)}</td>
    {nr && <td className="cs-nombre">{entier(d.NR)}</td>}
  </>
);

const ZonesSexe = ({ e, nr }) => {
  const largeur = (nr ? 3 : 2) + 2;
  return (
    <table className="data-table">
      <thead>
        <tr>
          <th rowSpan={2}>Zone de concentration</th>
          {e.Categories.map((c) => <th key={c} colSpan={largeur} className="rafas-groupe">{c}</th>)}
          <th colSpan={largeur + 1} className="rafas-groupe">Total</th>
        </tr>
        <tr>
          {e.Categories.map((c) => <React.Fragment key={c}>{enTetesSexe(nr, true)}<th className="cs-nombre">Total</th><th className="cs-nombre">%</th></React.Fragment>)}
          {enTetesSexe(nr, true)}<th className="cs-nombre">Total</th><th className="cs-nombre">%</th><th className="cs-nombre">Familles</th>
        </tr>
      </thead>
      <tbody>
        {e.ZonesSexe.map((z) => (
          <tr key={z.Zone} className={classe(z.Niveau)}>
            <td>{z.Zone}</td>
            {e.Categories.map((c) => {
              const x = z.ParCategorie[c];
              return <React.Fragment key={c}>{cellulesSexe(x, nr, true)}<Nb v={x.Total} fort /><Pc v={x.Part} /></React.Fragment>;
            })}
            {cellulesSexe(z, nr, true)}<Nb v={z.Total} fort /><Pc v={z.Part} /><Nb v={z.Familles} />
          </tr>
        ))}
      </tbody>
    </table>
  );
};

const ZonesStatut = ({ e }) => (
  <table className="data-table">
    <thead>
      <tr>
        <th rowSpan={2}>Zone de concentration</th>
        {e.Categories.map((c) => <th key={c} colSpan={5} className="rafas-groupe">{c}</th>)}
        <th colSpan={6} className="rafas-groupe">Total</th>
      </tr>
      <tr>
        {[...e.Categories, '*'].map((c) => (
          <React.Fragment key={c}>
            <th className="cs-nombre rafas-groupe" title="Assurés">A</th><th className="cs-nombre" title="Conjoints">C</th><th className="cs-nombre" title="Enfants">E</th>
            <th className="cs-nombre">Total</th><th className="cs-nombre">%</th>
          </React.Fragment>
        ))}
        <th className="cs-nombre">Familles</th>
      </tr>
    </thead>
    <tbody>
      {e.ZonesStatut.map((z) => (
        <tr key={z.Zone} className={classe(z.Niveau)}>
          <td>{z.Zone}</td>
          {[...e.Categories.map((c) => z.ParCategorie[c]), z].map((x, k) => (
            <React.Fragment key={k}>
              <td className="cs-nombre rafas-groupe">{entier(x.A)}</td><Nb v={x.C} /><Nb v={x.E} /><Nb v={x.Total} fort /><Pc v={x.Part} />
            </React.Fragment>
          ))}
          <Nb v={z.Familles} />
        </tr>
      ))}
    </tbody>
  </table>
);

const ZonesDetail = ({ e, nr }) => (
  <table className="data-table">
    <thead>
      <tr>
        <th rowSpan={2}>Zone de concentration</th>
        {['A', 'C', 'E'].map((s) => <th key={s} colSpan={(nr ? 3 : 2) + 1} className="rafas-groupe">{STATUTS[s]}</th>)}
        <th rowSpan={2} className="cs-nombre rafas-groupe">Total</th>
      </tr>
      <tr>{['A', 'C', 'E'].map((s) => <React.Fragment key={s}>{enTetesSexe(nr, true)}<th className="cs-nombre">Total</th></React.Fragment>)}</tr>
    </thead>
    <tbody>
      {e.ZonesSexeStatut.map((z) => (
        <tr key={z.Zone} className={classe(z.Niveau)}>
          <td>{z.Zone}</td>
          {['A', 'C', 'E'].map((s) => <React.Fragment key={s}>{cellulesSexe(z.ParStatut[s], nr, true)}<Nb v={z.ParStatut[s].Total} fort /></React.Fragment>)}
          <td className="cs-nombre rafas-groupe"><strong>{entier(z.Total)}</strong></td>
        </tr>
      ))}
    </tbody>
  </table>
);

const Colleges = ({ e, nr }) => (
  <table className="data-table">
    <thead>
      <tr><th>Collège</th><th>Statut</th>{enTetesSexe(nr, true)}<th className="cs-nombre">Total</th><th className="cs-nombre">%</th><th className="cs-nombre">Familles</th></tr>
    </thead>
    <tbody>
      {e.Colleges.map((c, i) => (
        <tr key={`${c.College}-${c.Statut}`} className={classe(c.Niveau)}>
          <td>{i === 0 || e.Colleges[i - 1].College !== c.College ? <strong>{c.College}</strong> : ''}</td><td>{STATUTS[c.Statut]}</td>
          {cellulesSexe(c, nr, true)}<Nb v={c.Total} fort /><Pc v={c.Part} /><td className="cs-nombre">{c.Familles === null ? '' : entier(c.Familles)}</td>
        </tr>
      ))}
    </tbody>
  </table>
);

const Ages = ({ e, nr, ageAu }) => {
  const tranches = e.Tranches.filter((t) => t.Niveau === 'tranche');
  return (
    <div className="cs-pile">
      <Pyramide libelleGauche="Femmes" libelleDroite="Hommes" lignes={[...tranches].reverse().map((t) => ({ cle: t.Tranche, libelle: t.Tranche, gauche: t.F, droite: t.M }))} />
      <div className="table-wrapper rafas-tableau compact rafas-repartition">
        <table className="data-table">
          <thead>
            <tr>
              <th rowSpan={2}>{`Âge au ${ageAu}`}</th>
              {e.Categories.map((c) => <th key={c} colSpan={(nr ? 3 : 2) + 1} className="rafas-groupe">{c}</th>)}
              <th colSpan={(nr ? 3 : 2) + 2} className="rafas-groupe">Total</th>
            </tr>
            <tr>
              {e.Categories.map((c) => <React.Fragment key={c}>{enTetesSexe(nr, true)}<th className="cs-nombre">Total</th></React.Fragment>)}
              {enTetesSexe(nr, true)}<th className="cs-nombre">Total</th><th className="cs-nombre">%</th>
            </tr>
          </thead>
          <tbody>
            {e.Tranches.map((t) => (
              <tr key={t.Tranche} className={classe(t.Niveau)}>
                <td>{t.Tranche}</td>
                {e.Categories.map((c) => <React.Fragment key={c}>{cellulesSexe(t.ParCategorie[c], nr, true)}<Nb v={t.ParCategorie[c].Total} fort /></React.Fragment>)}
                {cellulesSexe(t, nr, true)}<Nb v={t.Total} fort /><Pc v={t.Part} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

// Organisation par collège (feuille « ORGANISATION PAR COLLEGE » d'OREOLE) : collège, zone, familles ; les familles d'une zone s'affichent
// à son ouverture
const ZoneOrganisation = ({ z }) => {
  const [ouvert, setOuvert] = useState(false);
  return (
    <details className="rafas-org-zone" onToggle={(ev) => setOuvert(ev.currentTarget.open)}>
      <summary>
        <strong>{z.Zone}</strong>
        <span>{`${entier(z.Familles)} familles, ${entier(z.Total)} personnes : ${entier(z.A)} A, ${entier(z.C)} C, ${entier(z.E)} E ; ${entier(z.F)} F, ${entier(z.M)} M`}</span>
      </summary>
      {ouvert && (
        <Tableau compact max={25} cle={(f) => f.Cle} lignes={z.Liste} colonnes={[
          { cle: 'Adherent', libelle: 'Adhérent' },
          { cle: 'Membres', libelle: 'Membres', rendu: (f) => f.Membres.filter((m) => m.Statut !== 'A').map((m) => `${m.Nom} (${m.Statut})`).join(', ') },
          { cle: 'C', libelle: 'C', nombre: true }, { cle: 'E', libelle: 'E', nombre: true }, { cle: 'Total', libelle: 'Personnes', nombre: true },
        ]} />
      )}
    </details>
  );
};

const Organisation = ({ e }) => (
  <div className="rafas-organisation">
    {e.Organisation.map((c) => (
      <section key={c.College}>
        <h3>{c.College}<span>{`${entier(c.Familles)} familles, ${entier(c.Total)} personnes`}</span></h3>
        {c.Zones.map((z) => <ZoneOrganisation key={z.Zone} z={z} />)}
      </section>
    ))}
  </div>
);

const COLONNES_MOUVEMENT = [
  { cle: 'Libelle', libelle: '' }, { cle: 'Avant', libelle: 'Avant', nombre: true }, { cle: 'Maintenus', libelle: 'Maintenus', nombre: true },
  { cle: 'Nouveaux', libelle: 'Nouveaux', nombre: true }, { cle: 'Sortis', libelle: 'Sortis', nombre: true }, { cle: 'Apres', libelle: 'Après', nombre: true },
  { cle: 'TauxMaintien', libelle: 'Maintien', nombre: true, rendu: (l) => pct(l.TauxMaintien, 1) },
  { cle: 'TauxSortie', libelle: 'Sortie', nombre: true, rendu: (l) => pct(l.TauxSortie, 1) },
  { cle: 'TauxAdhesion', libelle: 'Adhésion', nombre: true, rendu: (l) => pct(l.TauxAdhesion, 1) },
];
const COLONNES_PERSONNE = [
  { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Adherent', libelle: 'Adhérent' }, { cle: 'Statut', libelle: 'Statut' }, { cle: 'Sexe', libelle: 'Sexe' },
  { cle: 'College', libelle: 'Collège' }, { cle: 'Zone', libelle: 'Zone' }, { cle: 'Entree', libelle: 'Entrée', rendu: (p) => dateFr(p.Entree) },
];

const Mouvements = ({ e, reference }) => {
  const [par, setPar] = useState('ParCollege');
  const [parAv, setParAv] = useState('ParMois');
  const premiere = { ParMois: 'Mois', ParCollege: 'College', ParZone: 'Zone' }[parAv];
  const c = e.Comparaison;
  const av = e.Avenants;
  return (
    <div className="cs-pile">
      {c ? (
        <section className="rafas-stats-bloc">
          <h3>{`Comparaison avec ${reference.Source === "Liste d'OREOLE" ? "la liste d'OREOLE" : "l'effectif du gestionnaire"} du ${dateFr(reference.Date)}`}</h3>
          <div className="cs-tuiles larges">
            <Tuile libelle="Avant" icone={Users} valeur={entier(c.Total.Avant)} detail={`${entier(c.Total.FamillesAvant)} familles`} />
            <Tuile libelle="Nouveaux" icone={UserPlus} ton="bon" valeur={entier(c.Total.Nouveaux)} detail={`${entier(c.Total.FamillesNouvelles)} nouveaux assurés, adhésion ${pct(c.Total.TauxAdhesion, 1)}`} />
            <Tuile libelle="Sortis" icone={UserMinus} ton={c.Total.Sortis ? 'attention' : undefined} valeur={entier(c.Total.Sortis)} detail={`${entier(c.Total.FamillesSorties)} assurés sortis, sortie ${pct(c.Total.TauxSortie, 1)}`} />
            <Tuile libelle="Après" icone={Users} valeur={entier(c.Total.Apres)} detail={`${entier(c.Total.FamillesApres)} familles, maintien ${pct(c.Total.TauxMaintien, 1)}`} />
          </div>
          <Bascule libelle="Ventilation des mouvements" valeur={par} onChoix={setPar}
            choix={[['ParCollege', 'Par collège'], ['ParZone', 'Par zone'], ['ParStatut', 'Par statut'], ['ParSexe', 'Par sexe'], ['ParTranche', "Par tranche d'âge"]]} />
          <Tableau compact cle={(l) => l.Libelle} colonnes={COLONNES_MOUVEMENT} lignes={c[par]} pied={{ ...c.Total, Libelle: 'Total' }} />
          <div className="cs-deux">
            <details className="rafas-org-zone">
              <summary><strong>{`Nouveaux : ${entier(c.Total.Nouveaux)}`}</strong></summary>
              <Tableau compact max={20} cle={(p, i) => `${p.Nom}-${i}`} colonnes={COLONNES_PERSONNE} lignes={c.Nouveaux} />
            </details>
            <details className="rafas-org-zone">
              <summary><strong>{`Sortis : ${entier(c.Total.Sortis)}`}</strong></summary>
              <Tableau compact max={20} cle={(p, i) => `${p.Nom}-${i}`} colonnes={COLONNES_PERSONNE.slice(0, -1)} lignes={c.Sortis} />
            </details>
          </div>
        </section>
      ) : <p className="cs-muet">Aucun effectif antérieur à comparer.</p>}
      <section className="rafas-stats-bloc">
        <h3>Incorporations et retraits enregistrés sur l'exercice</h3>
        {av ? (
          <>
            <div className="cs-tuiles larges">
              <Tuile libelle="Familles incorporées" icone={UserPlus} ton="bon" valeur={entier(av.Total.IncFamilles)} detail={`${entier(av.Total.IncPersonnes)} personnes, ${francs(av.Total.IncMontant)}`} />
              <Tuile libelle="Familles retirées" icone={UserMinus} valeur={entier(av.Total.RetFamilles)} detail={`${entier(av.Total.RetPersonnes)} personnes, ${francs(av.Total.RetMontant)}`} />
              <Tuile libelle="Solde" icone={Home} valeur={`${av.Total.SoldeFamilles > 0 ? '+' : ''}${entier(av.Total.SoldeFamilles)}`} detail="familles" />
            </div>
            <Bascule libelle="Ventilation des incorporations et retraits" valeur={parAv} onChoix={setParAv}
              choix={[['ParMois', 'Par mois'], ['ParCollege', 'Par collège'], ['ParZone', 'Par zone']]} />
            <Tableau compact key={parAv} cle={(l) => l[premiere]} lignes={av[parAv]} pied={parAv === 'ParZone' ? undefined : { ...av.Total, [premiere]: 'Total' }} colonnes={[
              { cle: premiere, libelle: { Mois: 'Mois', College: 'Collège', Zone: 'Zone' }[premiere] },
              { cle: 'IncFamilles', libelle: 'Familles incorporées', nombre: true }, { cle: 'IncPersonnes', libelle: 'Personnes', nombre: true },
              ...(parAv === 'ParZone' ? [] : [{ cle: 'IncMontant', libelle: 'Montant', nombre: true, rendu: (l) => francs(l.IncMontant) }]),
              { cle: 'RetFamilles', libelle: 'Familles retirées', nombre: true }, { cle: 'RetPersonnes', libelle: 'Personnes', nombre: true },
              ...(parAv === 'ParZone' ? [] : [{ cle: 'RetMontant', libelle: 'Montant', nombre: true, rendu: (l) => francs(l.RetMontant) }]),
              { cle: 'SoldeFamilles', libelle: 'Solde familles', nombre: true },
            ]} />
            <Tableau compact max={15} cle={(l) => l.Numero} lignes={av.Liste} colonnes={[
              { cle: 'Numero', libelle: 'N°' }, { cle: 'Nature', libelle: 'Nature' }, { cle: 'Date', libelle: 'Effet', rendu: (l) => dateFr(l.Date) },
              { cle: 'College', libelle: 'Collège' }, { cle: 'Familles', libelle: 'Familles', nombre: true },
              { cle: 'Montant', libelle: 'Montant', nombre: true, rendu: (l) => francs(l.Montant) }, { cle: 'Adherents', libelle: 'Adhérents' },
            ]} />
          </>
        ) : <p className="cs-muet">Aucune incorporation ni aucun retrait enregistré sur l'exercice.</p>}
      </section>
      {e.Entrees.length > 0 && (
        <section className="rafas-stats-bloc">
          <h3>Entrées par mois</h3>
          <Tableau compact max={12} cle={(l) => l.Mois} lignes={[...e.Entrees].reverse()} colonnes={[
            { cle: 'Libelle', libelle: "Mois d'entrée" },
            ...e.Categories.map((cat) => ({ cle: cat, libelle: cat, nombre: true, rendu: (l) => entier(l.ParCategorie[cat]) })),
            { cle: 'A', libelle: 'A', nombre: true }, { cle: 'C', libelle: 'C', nombre: true }, { cle: 'E', libelle: 'E', nombre: true },
            { cle: 'Total', libelle: 'Personnes', nombre: true }, { cle: 'Familles', libelle: 'Familles', nombre: true },
          ]} />
        </section>
      )}
    </div>
  );
};

const AVerifier = ({ e, stats }) => {
  const v = e.AVerifier;
  const vide = !v.Absents.length && !v.NomSeul.length && !stats.Doublons.length && !stats.Anomalies.length;
  if (vide) return <p className="cs-muet">Rien à vérifier.</p>;
  return (
    <div className="cs-pile">
      {v.Absents.length > 0 && (
        <section className="rafas-stats-bloc">
          <h3>{`Absents des fichiers du gestionnaire : ${entier(e.Synthese.Absents)}`}</h3>
          <p className="cs-muet">Personnes de la liste introuvables dans les relevés et l'effectif du gestionnaire : sexe non renseigné.</p>
          <Tableau compact max={20} cle={(p, i) => `${p.Nom}-${i}`} lignes={v.Absents} colonnes={[
            { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Adherent', libelle: 'Adhérent' }, { cle: 'Naissance', libelle: 'Naissance', rendu: (p) => dateFr(p.Naissance) },
            { cle: 'Statut', libelle: 'Statut' }, { cle: 'College', libelle: 'Collège' }, { cle: 'Zone', libelle: 'Zone' },
          ]} />
        </section>
      )}
      {v.NomSeul.length > 0 && (
        <section className="rafas-stats-bloc">
          <h3>{`Retrouvés sans la même date de naissance : ${entier(v.NomSeul.length)}`}</h3>
          <Tableau compact max={20} cle={(p, i) => `${p.Nom}-${i}`} lignes={v.NomSeul} colonnes={[
            { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Adherent', libelle: 'Adhérent' }, { cle: 'Naissance', libelle: 'Naissance dans la liste', rendu: (p) => dateFr(p.Naissance) },
            { cle: 'Zone', libelle: 'Zone' }, { cle: 'Mode', libelle: 'Retrouvé par' },
          ]} />
        </section>
      )}
      {stats.Doublons.length > 0 && (
        <section className="rafas-stats-bloc">
          <h3>{`Écrits deux fois dans la liste, comptés une fois : ${entier(stats.Doublons.length)}`}</h3>
          <Tableau compact max={20} cle={(p, i) => `${p.Ligne}-${i}`} lignes={stats.Doublons} colonnes={[
            { cle: 'Ligne', libelle: 'Ligne', nombre: true }, { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Adherent', libelle: 'Adhérent' }, { cle: 'Motif', libelle: 'Constat' },
          ]} />
        </section>
      )}
      {stats.Anomalies.length > 0 && (
        <section className="rafas-stats-bloc">
          <h3>{`Lignes de la liste à corriger : ${entier(stats.Anomalies.length)}`}</h3>
          <Tableau compact max={20} cle={(p, i) => `${p.Ligne}-${i}`} lignes={stats.Anomalies} colonnes={[
            { cle: 'Ligne', libelle: 'Ligne', nombre: true }, { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Adherent', libelle: 'Adhérent' }, { cle: 'Motif', libelle: 'Constat' },
          ]} />
        </section>
      )}
    </div>
  );
};

const libelleSituation = (s) => `${s.Source === "Liste d'OREOLE" ? "Liste d'OREOLE" : 'Effectif du gestionnaire'} du ${dateFr(s.Date)}`;

const StatistiquesEffectif = ({ id, situation, entrepriseFiltre }) => {
  const { error: toastError } = useToast();
  const [stats, setStats] = useState(null);
  const [reference, setReference] = useState('');
  // effectif analysé : d'office celui de la période ; un autre (liste d'OREOLE plus récente, effectif antérieur) se choisit dans l'en-tête
  const [choisie, setChoisie] = useState('');
  const analysee = choisie || situation;
  const [entreprise, setEntreprise] = useState('');
  const [vue, setVue] = useState('zones-sexe');
  const [export_, setExport] = useState(false);
  useEffect(() => {
    let annule = false;
    setStats(null);
    rafasApi.statistiques(id, { situation: analysee, reference }).then((r) => { if (!annule) setStats(r); }).catch((err) => toastError(messageErreurApi(err)));
    return () => { annule = true; };
  }, [id, analysee, reference, toastError]);
  useEffect(() => { setChoisie(''); setReference(''); }, [situation]);
  const liste = stats?.Entreprises || [];
  const e = liste.find((x) => x.Entreprise === entreprise) || liste.find((x) => x.Entreprise === entrepriseFiltre) || liste[0];
  const vues = e ? VUES.filter((v) => !v.zones || e.Zones.length) : VUES;
  const active = vues.some((v) => v.cle === vue) ? vue : vues[0].cle;
  const exporter = async () => {
    setExport(true);
    try {
      const r = await rafasApi.statistiquesExcel(id, { situation: analysee, reference, entreprise: e.Entreprise });
      telecharger(r.data, nomFichier(r, 'Statistiques effectif.xlsx'));
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setExport(false);
    }
  };
  if (!stats) return <Carte titre="Statistiques de l'effectif"><div className="rafas-chargement"><Loader2 size={20} className="spin" /> Calcul des statistiques…</div></Carte>;
  if (!e) return null;
  const s = e.Synthese;
  const nr = s.NR > 0;
  const aVerifier = (e.AVerifier.Absents.length ? s.Absents : 0) + e.AVerifier.NomSeul.length + stats.Doublons.length + stats.Anomalies.length;
  const autres = (stats.Situations || []).filter((x) => x.IdImport !== stats.Situation?.IdImport);
  return (
    <Carte titre="Statistiques de l'effectif" className="rafas-stats"
      sousTitre={`${libelleSituation(stats.Situation)} ; âge au ${stats.AgeAu}.`}
      actions={(
        <>
          {(stats.Situations || []).length > 1 && (
            <select className="form-control rafas-stats-reference" value={stats.Situation?.IdImport || ''} onChange={(ev) => { setChoisie(ev.target.value); setReference(''); }} aria-label="Effectif analysé">
              {stats.Situations.map((x) => <option key={x.IdImport} value={x.IdImport}>{libelleSituation(x)}</option>)}
            </select>
          )}
          {autres.length > 0 && (
            <select className="form-control rafas-stats-reference" value={reference || stats.Reference?.IdImport || 'aucun'} onChange={(ev) => setReference(ev.target.value)} aria-label="Comparer avec">
              {autres.map((x) => <option key={x.IdImport} value={x.IdImport}>{`Comparer avec : ${libelleSituation(x)}`}</option>)}
              <option value="aucun">Sans comparaison</option>
            </select>
          )}
          <button type="button" className="btn btn-secondary rafas-bouton" disabled={export_} onClick={exporter}>
            {export_ ? <Loader2 size={15} className="spin" /> : <FileDown size={15} />} Excel
          </button>
        </>
      )}>
      {liste.length > 1 && (
        <Bascule libelle="Entreprise" valeur={e.Entreprise} onChoix={setEntreprise} choix={liste.map((x) => [x.Entreprise, x.Entreprise, x.Synthese.Personnes])} />
      )}
      <div className="cs-tuiles larges rafas-stats-tuiles" key={`tuiles-${e.Entreprise}`}>
        <Tuile libelle="Personnes" icone={Users} nombre={s.Personnes} detail={`${entier(s.A)} assurés, ${entier(s.C)} conjoints, ${entier(s.E)} enfants`} />
        <Tuile libelle="Familles" icone={Home} nombre={s.Familles} detail={s.TailleFamille ? `${decimal(s.TailleFamille, 1)} personnes par famille` : undefined} />
        <Tuile libelle="Femmes et hommes" icone={Users} valeur={`${entier(s.F)} F, ${entier(s.M)} M`} detail={nr ? `${entier(s.NR)} sexe non renseigné` : `${pct(s.F / (s.F + s.M || 1), 0)} de femmes`} />
        <Tuile libelle="Zones de concentration" icone={MapPin} valeur={s.Zones ? entier(s.Zones) : 'Aucune'} detail={s.Zones ? undefined : 'Tableaux par collège'} />
        <Tuile libelle="Âge moyen" icone={CalendarDays} valeur={s.AgeMoyen === null ? '-' : `${decimal(s.AgeMoyen, 1)} ans`} />
        {s.Absents > 0 && <Tuile libelle="Absents du gestionnaire" icone={TriangleAlert} ton="attention" valeur={entier(s.Absents)} detail="à vérifier" />}
      </div>
      <Bascule libelle="Tableau affiché" valeur={active} onChoix={setVue}
        choix={vues.map((v) => [v.cle, v.libelle, v.cle === 'verifier' ? aVerifier : 0])} />
      <div className="rafas-stats-vue" key={`${e.Entreprise}-${active}`}>
        {['zones-sexe', 'zones-statut', 'zones-detail', 'colleges'].includes(active) && (
          <div className="table-wrapper rafas-tableau compact rafas-repartition">
            {active === 'zones-sexe' && <ZonesSexe e={e} nr={nr} />}
            {active === 'zones-statut' && <ZonesStatut e={e} />}
            {active === 'zones-detail' && <ZonesDetail e={e} nr={nr} />}
            {active === 'colleges' && <Colleges e={e} nr={nr} />}
          </div>
        )}
        {active === 'ages' && <Ages e={e} nr={nr} ageAu={stats.AgeAu} />}
        {active === 'organisation' && <Organisation e={e} />}
        {active === 'mouvements' && <Mouvements e={e} reference={stats.Reference} />}
        {active === 'verifier' && <AVerifier e={e} stats={stats} />}
      </div>
    </Carte>
  );
};

export default StatistiquesEffectif;
