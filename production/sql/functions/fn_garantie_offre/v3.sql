-- v3 (production 0261, manuel tarifaire NSIA v4) : catégories 207, 208 et 210 de NSIA calculées par le moteur désigné
-- dans lephare_auto_tarif_moteur ; sans moteur désigné, rien n'est calculé, comme avant.
CREATE OR REPLACE FUNCTION public.fn_garantie_offre(idcompagnie_ integer, idoffre_ integer, idtarif_ integer, valneuve_ numeric, valvenale_ numeric, valaccessoire_ numeric, puissance_ integer, codecarburant_ integer, tonnage_ integer, tauxreduc_ numeric, codealarme_ integer, dateeffet_ date, dateexpiration_ date, bns_ numeric, datemec_ date, remorqueattelee_ boolean, formulesecuriteroutiere_ character varying, idoptionassistance_ integer, nombreplace_ integer, codeusage_ integer DEFAULT NULL::integer, carburantautrematiere_ boolean DEFAULT NULL::boolean, transporteleves_ boolean DEFAULT NULL::boolean, transportemployes_ boolean DEFAULT NULL::boolean, transportpassagersupplementaire_ boolean DEFAULT NULL::boolean, nsiaautoplus_ boolean DEFAULT NULL::boolean)
 RETURNS TABLE(idgarantie integer, libellegarantie character varying, idsousgarantie integer, libellesousgarantie character varying, acquise boolean, capital numeric, nombreplace smallint, primeannuelle numeric, primenette numeric, taxe numeric, montantaccessoire numeric, tauxfranchise numeric, franchiseminimum numeric, franchisemaximum numeric, franchisetexte character varying, idformule integer, capitaldeces numeric, capitalipp numeric, capitalft numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
	code_categorie character varying(3);
	code_moteur character varying(3);
BEGIN

	SELECT CodeCategorie
	INTO code_categorie
	FROM StdTarif
	WHERE IdTarif = idtarif_;
	code_categorie := COALESCE(code_categorie, '000');

	-- NSIA, catégories 207 (auto-écoles), 208 (location sans chauffeur) et 210 (véhicules spéciaux) : tarifées par le moteur
	-- de la catégorie dont le manuel reprend le tarif (lephare_auto_tarif_moteur), RC et taux lus dans les lignes du tarif
	IF idcompagnie_ = 1 AND code_categorie IN ('207', '208', '210') THEN
		SELECT CASE TM.moteur WHEN 'cat1' THEN '201' WHEN 'cat2' THEN '202' WHEN 'cat3' THEN '203' END
		INTO code_moteur
		FROM lephare_auto_tarif_moteur AS TM
		WHERE TM.idtarif = idtarif_;
		code_categorie := COALESCE(code_moteur, code_categorie);
	END IF;
	
	IF code_categorie IN ('201','212') THEN  ---PROMENADE ET AFFAIRES, ENGINS MOBILES DE CHANTIER
		IF idcompagnie_ = 1 THEN --- NSIA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat1_nsia(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_, nsiaautoplus_, idoptionassistance_);
		ELSIF idcompagnie_ = 21 THEN --AMSA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat1_amsa(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);

		ELSIF idcompagnie_ = 14 THEN --SUNU
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat1_sunu(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, idoptionassistance_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);
		END IF;
	ELSIF code_categorie = '202' THEN
		IF idcompagnie_ = 1 THEN --- NSIA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat2_nsia(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_, nsiaautoplus_, idoptionassistance_);
		ELSIF idcompagnie_ = 21 THEN --AMSA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat2_amsa(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);

		ELSIF idcompagnie_ = 14 THEN --SUNU
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat2_sunu(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, idoptionassistance_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);
		END IF;
		
	ELSIF code_categorie IN ('209', '203') THEN
		IF idcompagnie_ = 1 THEN --- NSIA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat3_nsia(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_, nsiaautoplus_, idoptionassistance_);
		ELSIF idcompagnie_ = 21 THEN --AMSA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat3_amsa(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);

		ELSIF idcompagnie_ = 14 THEN --SUNU
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat3_sunu(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, idoptionassistance_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);
		END IF;
	
	ELSIF code_categorie = '205' THEN
		IF idcompagnie_ = 1 THEN --- NSIA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat5_nsia(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_, nsiaautoplus_, idoptionassistance_);
		ELSIF idcompagnie_ = 21 THEN --AMSA
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat5_amsa(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);

		ELSIF idcompagnie_ = 14 THEN --SUNU
			RETURN QUERY
				SELECT *
				FROM fn_garantie_offre_cat5_sunu(idcompagnie_, idoffre_, idtarif_, valneuve_, valvenale_, valaccessoire_, puissance_, codecarburant_, tonnage_, tauxreduc_,
												codealarme_, dateeffet_, dateexpiration_, bns_, datemec_, remorqueattelee_, formulesecuriteroutiere_, nombreplace_, codeusage_,
												carburantautrematiere_, transporteleves_, transportemployes_, transportpassagersupplementaire_);
		END IF;

	ELSIF code_categorie = '204' THEN ---TRANSPORT PUBLIC DE VOYAGEURS : offre « POOL TPV » au tarif du Pool, autres offres
		---en primes imposées (URANUS n'avait aucune branche 204 : le moteur ne rendait rien)
		RETURN QUERY
			SELECT *
			FROM public.fn_garantie_offre_tpv(idcompagnie_, idoffre_, idtarif_, puissance_, tonnage_, nombreplace_, dateeffet_, dateexpiration_);
	END IF;
	
END; 
$function$;
