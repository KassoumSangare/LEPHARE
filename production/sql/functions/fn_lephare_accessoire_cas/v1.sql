-- Ligne du barème d'accessoires (lephare_accessoire_regle.cas) d'une affaire selon son produit ; NULL : branche sans barème
-- daté (Individuelle Accidents, Santé, Voyage, Vie ; Transport : choisi par l'écran selon le mode, production/accessoires.py).
-- Automobile : flotte à partir de deux véhicules.
CREATE OR REPLACE FUNCTION public.fn_lephare_accessoire_cas(p_produit integer, p_vehicules integer)
 RETURNS character varying
 LANGUAGE sql
 IMMUTABLE
AS $function$
	SELECT (CASE WHEN p_produit = 1 THEN CASE WHEN COALESCE(p_vehicules, 1) >= 2 THEN 'AUTO_FLOTTE' ELSE 'AUTO_MONO' END
	             WHEN p_produit IN (4, 7, 8, 9) THEN 'RISQUES_DIVERS' END)::character varying;
$function$;
