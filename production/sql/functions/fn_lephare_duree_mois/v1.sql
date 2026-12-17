-- Durée d'un contrat en mois, un mois entamé comptant pour un mois (même décompte que fn_calcul_taux_prime_fractionnee et
-- que duree_en_mois, configuration_api/parametrage_auto.py) ; NULL si une date manque.
CREATE OR REPLACE FUNCTION public.fn_lephare_duree_mois(p_effet date, p_expiration date)
 RETURNS integer
 LANGUAGE sql
 STABLE
AS $function$
	SELECT CASE WHEN p_effet IS NULL OR p_expiration IS NULL OR p_expiration < p_effet THEN NULL
	            ELSE GREATEST(1, EXTRACT(YEAR FROM age(p_expiration, p_effet))::integer * 12
	                             + EXTRACT(MONTH FROM age(p_expiration, p_effet))::integer
	                             + CASE WHEN EXTRACT(DAY FROM age(p_expiration, p_effet)) > 0 THEN 1 ELSE 0 END) END;
$function$;
