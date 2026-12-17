-- v5 (production 0258) : calcul confié à fn_get_accessoire_police, qui connaît les barèmes datés (Administration >
-- Accessoires > Barèmes datés) et reprend l'ancien barème sans changement à défaut. Signature gardée pour les appels qui ne
-- transmettent ni l'échéance ni le nombre de véhicules (RC, MRP, MRH, Dommages, IA, Voyage) : durée d'un an, un véhicule.
CREATE OR REPLACE FUNCTION public.fn_get_accessoire(prime_nette numeric, id_produit integer, id_offre integer, id_compagnie integer, date_effet date)
 RETURNS TABLE(accessoire_compagnie numeric, accessoire_intermediaire numeric, taxe_sur_accessoire numeric)
 LANGUAGE sql
AS $function$
	SELECT a.accessoire_compagnie, a.accessoire_intermediaire, a.taxe_sur_accessoire
	FROM public.fn_get_accessoire_police(prime_nette, id_produit, id_offre, id_compagnie, date_effet, NULL, NULL) AS a;
$function$;
