-- v2 (migration production 0238, 2026-12-03) : un contrat Vie corrigé prend le taux de commission de son offre commerciale
-- (fn_lephare_taux_commission_vie), comme sp_confirmation_devis v5. Reste identique à la v1.
-- v1 (production 0233, demande du 2026-11-30 : « pour les branches de production où il y a importation de fichier, permets la
-- correction avec importation de fichier ») : contrat corrigé à partir de son devis, réimporté puis enregistré dans l'écran de
-- sa branche (production/correction_fichier.py). Le contrat garde son numéro de police, sa quittance (numéro, encaissements)
-- et son historique ; ses objets assurés, garanties et montants sont refaits comme sp_confirmation_devis v4 les recopie du devis
-- (détails, compléments Auto, Voyage, Santé, RC, Dommages, garanties acquises hors FGA, commission au taux de l'offre) et le
-- détail de sa quittance comme sp_generation_quittance v2. L'en-tête de la quittance et le solde du client sont alignés ensuite
-- par production/recalcul_contrat._aligner_quittance (refus si la nouvelle prime TTC est inférieure à l'encaissé).
CREATE OR REPLACE PROCEDURE public.sp_lephare_correction_contrat(IN id_devis integer, IN id_contrat integer, INOUT out_message character varying)
 LANGUAGE plpgsql
AS $procedure$
DECLARE
	var_devis RECORD;
	code_avenant character varying(5);
	v_taux_commission numeric(5,2);
	id_devis_detail int;
	id_contrat_detail int;
	var_devis_detail RECORD;
	nombre_objets_assures integer;
	id_quittance int;
	date_effet date;
	remb_taxe boolean;
BEGIN
	out_message := '';
	SELECT d.idproduit, d.idassure, d.idcompagnie, d.dateemission, d.flotte, COALESCE(d.archive, FALSE) AS archive, d.idavenant
	INTO var_devis
	FROM StdDevis AS d
	WHERE d.IdDevis = id_devis;
	IF NOT FOUND THEN
		out_message := 'Devis introuvable.';
		RAISE EXCEPTION '%', out_message;
	END IF;
	IF var_devis.archive THEN
		out_message := 'Devis archivé : correction impossible.';
		RAISE EXCEPTION '%', out_message;
	END IF;
	IF NOT EXISTS (SELECT 1 FROM StdContrat WHERE IdContrat = id_contrat AND IdDevis = id_devis) THEN
		out_message := 'Le contrat ne porte pas ce devis : correction impossible.';
		RAISE EXCEPTION '%', out_message;
	END IF;
	SELECT CodeAvenant INTO code_avenant FROM StdAvenant WHERE IdAvenant = var_devis.idavenant;

	-- Mêmes contrôles des objets assurés que la confirmation
	IF NOT var_devis.flotte AND var_devis.idproduit IN (1, 2)
	   AND NOT EXISTS (SELECT 1 FROM StdDevisDetail WHERE IdDevis = id_devis AND IdOffre = 66) THEN
		SELECT COUNT(Matricule) INTO nombre_objets_assures FROM StdDevisDetail WHERE IdDevis = id_devis;
		IF COALESCE(nombre_objets_assures, 0) > 1 THEN
			out_message := 'Plusieurs objets assurés sur un contrat qui n''est pas une flotte ou un contrat groupe.';
			RAISE EXCEPTION '%', out_message;
		END IF;
	END IF;
	IF var_devis.idproduit IN (1, 2) AND EXISTS (SELECT COUNT(Matricule) FROM StdDevisDetail WHERE IdDevis = id_devis
												 GROUP BY Matricule HAVING COUNT(Matricule) > 1) THEN
		out_message := 'Doublons sur les objets assurés.';
		RAISE EXCEPTION '%', out_message;
	END IF;
	IF NOT EXISTS (SELECT 1 FROM StdDevisDetail WHERE IdDevis = id_devis) THEN
		out_message := 'Le devis corrigé n''a aucun objet assuré.';
		RAISE EXCEPTION '%', out_message;
	END IF;

	v_taux_commission := 0;
	IF code_avenant NOT IN ('ANL', 'ANP', 'RET', 'RES', 'MPE', 'CHI') THEN
		v_taux_commission := fn_get_taux_commission_offre(var_devis.idproduit, var_devis.idcompagnie,
			(SELECT MAX(IdOffre) FROM StdDevisDetail WHERE IdDevis = id_devis), var_devis.dateemission::date);
		-- Vie : taux de l'offre commerciale (AFA, Retraite complémentaire...) s'il est réglé
		IF var_devis.idproduit = 10 THEN
			v_taux_commission := COALESCE(public.fn_lephare_taux_commission_vie(id_devis), v_taux_commission);
		END IF;
	END IF;

	-- Objets assurés du contrat refaits depuis le devis corrigé
	DELETE FROM StdComplementContratDetailAuto WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdComplementContratDetailVoyage WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdComplementContratDetailSante WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdComplementContratDetailRC WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdComplementContratDetailDommage WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdComplementContratDetailMrh WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdContratDetGarantie WHERE IdContratDetail IN (SELECT IdContratDetail FROM StdContratDetail WHERE IdContrat = id_contrat);
	DELETE FROM StdContratDetail WHERE IdContrat = id_contrat;

	FOR var_devis_detail IN (SELECT IdDevisDetail FROM StdDevisDetail WHERE IdDevis = id_devis ORDER BY IdDevisDetail)
	LOOP
		id_devis_detail := var_devis_detail.IdDevisDetail;
		INSERT INTO StdContratDetail (IdContrat, modelevehicule, CarteVerte, NumCarteVerte, IdAssure, IdTarif, IdProduit, IdOffre, Mt_Delegation, idusage, CodeUsage, Reference, IdCarrosserie, Matricule,
									PuissanceFiscale, NombrePlace, ChargeUtile, ValeurNeuve, ValeurVenale, ValeurAccessoire, Remorque, CodeCarburant,
									Matrem1, Matrem2, Extincteur, Conducteur, Assure, AdresseCnd, Sexe, DateMec, NumMoteur, NumChassis, NbreExtinteur, IdMarque,
									idtypevehicule, idgenrevehicule, Attestation, TypePermis, Permis, PrimeAnnuelle, PrimeNette, IdOldContratDet, OldNumeroPolice, OldTypeVehicule, taxeenregistrement, fga, idprofession, tauxreduction, codealarme)
		SELECT id_contrat, modelevehicule, carteverte, numcarteverte, var_devis.idassure, idtarif, var_devis.idproduit, idoffre, 0 AS mt_delegation, idusage, codeusage, reference, idcarrosserie, matricule, puissancefiscale, nombreplace, chargeutile,
			   valeurneuve, valeurvenale, valeuraccessoire, remorque, COALESCE(SEner.CodeEnergie,'0000'), matrem1, matrem2, False AS extincteur, conducteur, '' AS assure, adressecnd,
			   sexe, datemec, nummoteur, numchassis, 0 AS nombreextincteur, idmarque, idtypevehicule, idgenrevehicule, attestation, pctype, permis, primeannuelle, primenette, 0, '000', '', taxeenregistrement, fga, idprofession, tauxreduction, codealarme
		FROM StdDevisDetail AS SDevDet
		LEFT JOIN StdEnergie AS SEner ON (SDevDet.essence = SEner.IdEnergie)
		WHERE (IdDevis = id_devis) AND (IdDevisDetail = id_devis_detail)
		RETURNING IdContratDetail INTO id_contrat_detail;

		IF var_devis.idproduit = 1 THEN
			INSERT INTO StdComplementContratDetailAuto(bns, carburantautrematiere, transporteleves, transportemployes, transportpassagersupplementaire, idcontratdetail, idformulesecuriteroutiere, idoptionassistance)
			SELECT bns, carburantautrematiere, transporteleves, transportemployes, transportpassagersupplementaire, id_contrat_detail, idformulesecuriteroutiere, idoptionassistance
			FROM StdComplementDevisDetailAuto WHERE IdDevisDetail = id_devis_detail;
		END IF;
		IF var_devis.idproduit = 3 THEN
			INSERT INTO StdComplementContratDetailVoyage(IdContratDetail, NumeroAttestation, NumeroPasseport, IdPaysDestination, IdPaysVoyageur, ReferenceContrat, VisaSchengen)
			SELECT id_contrat_detail, NumeroAttestation, NumeroPasseport, IdPaysDestination, IdPaysVoyageur, ReferenceContrat, VisaSchengen
			FROM StdComplementDevisDetailVoyage WHERE IdDevisDetail = id_devis_detail;
		END IF;
		IF var_devis.idproduit = 5 THEN
			INSERT INTO StdComplementContratDetailSante(PrimeFamille, PrimeAffilie, PrimeGlobale, MontantSurprime, MontantAccessoireManuel, TauxReductionCommerciale, IdTypeContrat, GestionnaireSante, IdContratDetail)
			SELECT PrimeFamille, PrimeAffilie, PrimeGlobale, MontantSurprime, MontantAccessoireManuel, TauxReductionCommerciale, IdTypeContrat, GestionnaireSante, id_contrat_detail
			FROM StdComplementDevisDetailSante WHERE IdDevisDetail = id_devis_detail;
		END IF;
		IF var_devis.idproduit = 8 THEN
			INSERT INTO StdComplementContratDetailRC(TauxPrime, AssiettePrime, NombreParticipants, IdDomaineActivite, IdActivite, Localisation, DateDebut, IdContratDetail)
			SELECT TauxPrime, AssiettePrime, NombreParticipants, IdDomaineActivite, IdActivite, Localisation, DateDebut, id_contrat_detail
			FROM StdComplementDevisDetailRC WHERE IdDevisDetail = id_devis_detail;
		END IF;
		IF var_devis.idproduit = 9 THEN
			INSERT INTO StdComplementContratDetailDommage(TauxPrime, MontantPrime, IdContratDetail)
			SELECT TauxPrime, MontantPrime, id_contrat_detail
			FROM StdComplementDevisDetailDommage WHERE IdDevisDetail = id_devis_detail;
		END IF;

		INSERT INTO StdContratDetGarantie (IdContratDetail, IdGarantie, Acquise, Capital, Franchise,
										   TexteFranchise, PrimeAnnuelle, PrimeNette, Taxe, MinFranchise, MaxFranchise, Formule, Deces, Ipp, FraisMed, TauxFranchise)
		SELECT id_contrat_detail, IdGarantie, Acquise, Capital, Franchise, TexteFranchise, PrimeAnnuelle, PrimeNette, Taxe,
			   MinFranchise, MaxFranchise, Formule, Deces, Ipp, FraisMed, TauxFranchise
		FROM StdDevisDetGarantie
		WHERE (IdDevisDet = id_devis_detail) AND (Acquise = True) AND IdGarantie <> 2; -- le FGA n'est pas une garantie du contrat
	END LOOP;

	-- Montants de l'en-tête repris du devis, commission au taux de l'offre (comme la confirmation)
	UPDATE StdContrat AS SC
	SET Flotte = SD.Flotte, PrimeImposee = SD.PrimeImposee, PrimeAnnuelle = SD.PrimeAnnuelle, PrimeNette = SD.PrimeNette, Taxe = SD.Taxe,
		Fga = SD.Fga, Cedeao = SD.Cedeao, Accessoire = SD.Accessoire, AccessoireCompagnie = SD.AccessoireCompagnie,
		AccessoireIntermediaire = SD.AccessoireIntermediaire, PrimeTTC = SD.PrimeTTC,
		AccessoireGestionnaire = COALESCE(SD.AccessoireGestionnaire, 0),
		CommissionIntermediaire = ROUND((SD.PrimeNette * COALESCE(v_taux_commission, 0)) / 100, 0), Taux_Commission = v_taux_commission
	FROM StdDevis AS SD
	WHERE SC.IdContrat = id_contrat AND SD.IdDevis = id_devis;

	-- Devis de nouveau confirmé, saisie Santé close (comme la confirmation)
	UPDATE StdDevis SET Confirme = True WHERE IdDevis = id_devis;
	IF var_devis.idproduit = 5 THEN
		UPDATE StdNumeroSaisieSante SET SaisieEnCours = False, DateMaj = CURRENT_TIMESTAMP WHERE IdDevis = id_devis AND SaisieEnCours;
	END IF;

	-- Détail de la quittance (par branche de réassurance), comme sp_generation_quittance v2
	SELECT C.IdQuittance, C.DateEffet::date INTO id_quittance, date_effet FROM StdContrat AS C WHERE C.IdContrat = id_contrat;
	IF COALESCE(id_quittance, 0) <> 0 THEN
		remb_taxe := code_avenant IN ('ANL', 'ANP', 'RET', 'RES', 'CHI', 'MPE');
		DELETE FROM StdDetQuittance WHERE IdQuittance = id_quittance;
		INSERT INTO StdDetQuittance(IdQuittance, IdBrancheReassurance, TauxTaxe, TauxCommission, PrimeNette, Taxe, Commission)
		SELECT id_quittance, SG.IdGarantie, T.TauxTaxe, C.TauxCommission, SUM(D.PrimeNette), SUM(D.PrimeNette) * (T.TauxTaxe) / 100,
			   SUM(D.PrimeNette) * (C.TauxCommission) / 100
		FROM StdContratDetail AS D
		INNER JOIN StdContratDetGarantie AS G ON (D.IdContratDetail = G.IdContratDetail)
		INNER JOIN StdSousGarantie AS SG ON (G.IdGarantie = SG.IdSousGarantie)
		INNER JOIN StdTauxTaxeGarantieProduit AS T ON (T.IdGarantie = G.IdGarantie AND date_effet BETWEEN T.DebutValidite AND T.FinValidite)
		INNER JOIN StdCommissionProduitCompagnie AS C ON (C.IdProduit = T.IdProduit AND date_effet BETWEEN C.DebutValidite AND C.FinValidite
														  AND C.IdProduit = var_devis.idproduit)
		WHERE (D.IdContrat = id_contrat) AND (C.IdProduit = var_devis.idproduit)
		GROUP BY SG.IdGarantie, T.TauxTaxe, C.TauxCommission;
		DELETE FROM StdDetQuittance WHERE IdQuittance = id_quittance AND PrimeNette = 0 AND Taxe = 0 AND Commission = 0;
		IF NOT remb_taxe AND (SELECT COALESCE(SUM(Taxe), 0) FROM StdDetQuittance WHERE IdQuittance = id_quittance) < 0 THEN
			UPDATE StdDetQuittance SET Taxe = 0 WHERE IdQuittance = id_quittance;
		END IF;
	END IF;

	out_message := 'Contrat corrigé à partir du devis.';
END;
$procedure$
