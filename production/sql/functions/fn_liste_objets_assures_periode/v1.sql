CREATE OR REPLACE FUNCTION public.fn_liste_objets_assures_periode(numero_police character varying, date_debut date, date_fin date)
 RETURNS TABLE(matricule character varying, idcontrat integer, idcontratdetail integer)
 LANGUAGE plpgsql
AS $function$
BEGIN
	-- Objets assurés (véhicules, assurés IA…) d'une période donnée de la police, du contrat de base à date_debut jusqu'à
	-- date_fin (son échéance ; NULL : sans fin), avec les incorporations et modifications de la période, sans les objets
	-- retirés pendant elle : mêmes règles que fn_liste_objets_assures v3, qui ne lit que la dernière période de la police.
	-- Migration production 0254 (demande du 2026-12-11) : un contrat déjà renouvelé reçoit encore des avenants jusqu'à son
	-- échéance, sans toucher à la période suivante ; ni ses objets ni ses retraits n'entrent dans cette période-là.

	RETURN QUERY
		SELECT L.matricule, L.idcontrat, L.idcontratdetail
		FROM (
			SELECT DISTINCT ON (TRIM(COALESCE(SCD.matricule, '')))
				   TRIM(COALESCE(SCD.matricule, ''))::character varying AS matricule, SCD.idcontrat, SCD.idcontratdetail,
				   SC.dateeffet AS date_ligne
			FROM public.stdcontratdetail AS SCD
			INNER JOIN public.stdcontrat AS SC ON (SCD.idcontrat = SC.idcontrat)
			INNER JOIN public.stdavenant AS SA ON (SC.idavenant = SA.idavenant)
			WHERE SC.numeropolice = numero_police
					AND SC.dateeffet::date >= date_debut
					AND (date_fin IS NULL OR SC.dateeffet::date <= date_fin)
					AND COALESCE(SC.idcontratannulation, 0) = 0
					AND SA.codeavenant IN ('AFN', 'INC', 'MOD', 'REN', 'CHI', 'RPP', 'TRP')
			ORDER BY TRIM(COALESCE(SCD.matricule, '')), SC.dateeffet DESC, SC.idcontrat DESC, SCD.idcontratdetail DESC
		) AS L
		WHERE NOT EXISTS (SELECT 1
						  FROM public.stdcontratdetail AS SD
						  INNER JOIN public.stdcontrat AS SR ON (SD.idcontrat = SR.idcontrat)
						  INNER JOIN public.stdavenant AS AR ON (SR.idavenant = AR.idavenant)
						  WHERE SR.numeropolice = numero_police AND AR.codeavenant IN ('ANL', 'ANP', 'RET', 'RES')
								AND TRIM(COALESCE(SD.matricule, '')) = L.matricule AND L.matricule <> ''
								AND SR.dateeffet >= L.date_ligne
								AND (date_fin IS NULL OR SR.dateeffet::date <= date_fin))
		  AND NOT EXISTS (SELECT 1
						  FROM public.stdcontratdetail AS SD
						  INNER JOIN public.stdcontrat AS SR ON (SD.idcontrat = SR.idcontrat)
						  INNER JOIN public.stdavenant AS AR ON (SR.idavenant = AR.idavenant)
						  WHERE SR.numeropolice = numero_police AND AR.codeavenant = 'CHI'
								AND COALESCE(SR.idcontratannulation, 0) = 0
								AND TRIM(COALESCE(SD.oldmatricule, '')) = L.matricule AND L.matricule <> ''
								AND SR.dateeffet >= L.date_ligne AND SR.idcontrat <> L.idcontrat
								AND (date_fin IS NULL OR SR.dateeffet::date <= date_fin))
		ORDER BY L.date_ligne DESC, L.idcontratdetail;

END;
$function$;
