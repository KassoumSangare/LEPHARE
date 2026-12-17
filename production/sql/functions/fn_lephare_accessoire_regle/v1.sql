-- Accessoire du barème daté d'une compagnie (Administration > Accessoires > Barèmes datés, lephare_accessoire_bareme et
-- lephare_accessoire_regle) : barème actif dont la date d'effet est la plus récente sans dépasser celle de l'affaire, puis
-- ligne du cas. Aucune ligne renvoyée : pas de barème daté, l'ancien barème (stdaccessoire) reste applicable.
--   Choix de la ligne : durée (la plus courte qui la contient, à défaut la ligne sans durée), puis première tranche dont le
--   plafond de prime n'est pas dépassé. Les tranches n'ont qu'un plafond : une prime avec centimes ne tombe jamais entre deux.
--   Montant = montant + taux % de la prime + montant par unité au-delà des unités comprises, au moins le minimum.
--   Prime nulle ou négative : 0, sauf pour un avenant à montant fixe.
CREATE OR REPLACE FUNCTION public.fn_lephare_accessoire_regle(p_compagnie integer, p_cas character varying, p_prime numeric, p_effet date,
                                                              p_duree integer DEFAULT NULL, p_unites integer DEFAULT 1, p_offre integer DEFAULT NULL)
 RETURNS TABLE(idbareme bigint, idregle bigint, accessoire numeric)
 LANGUAGE plpgsql
 STABLE
AS $function$
DECLARE
	v_bareme bigint;
	v_prime numeric := COALESCE(p_prime, 0);
BEGIN
	v_bareme := public.fn_lephare_accessoire_bareme(p_compagnie, p_effet, p_offre);
	IF v_bareme IS NULL THEN
		RETURN;
	END IF;

	RETURN QUERY
		SELECT v_bareme, r.id,
		       CASE WHEN v_prime <= 0 AND r.cas NOT LIKE 'AVENANT%' THEN 0::numeric
		            ELSE ROUND(GREATEST(r.minimum, r.montant + v_prime * r.taux / 100
		                                           + r.montantunite * GREATEST(COALESCE(p_unites, 1) - r.unitescomprises, 0)), 0) END
		FROM public.lephare_accessoire_regle AS r
		WHERE r.idbareme = v_bareme AND r.cas = p_cas
		  AND (r.dureemin IS NULL OR COALESCE(p_duree, 12) >= r.dureemin)
		  AND (r.dureemax IS NULL OR COALESCE(p_duree, 12) <= r.dureemax)
		  AND (r.primemax IS NULL OR v_prime <= r.primemax)
		ORDER BY r.dureemax NULLS LAST, r.primemax NULLS LAST, r.id
		LIMIT 1;
END;
$function$;
