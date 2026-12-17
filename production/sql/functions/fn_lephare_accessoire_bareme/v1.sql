-- Barème d'accessoires daté applicable à une affaire (lephare_accessoire_bareme.id) : barème actif de la compagnie dont la
-- date d'effet est la plus récente sans dépasser celle de l'affaire, sauf offre exclue (MINENE). NULL : ancien barème.
CREATE OR REPLACE FUNCTION public.fn_lephare_accessoire_bareme(p_compagnie integer, p_effet date, p_offre integer DEFAULT NULL)
 RETURNS bigint
 LANGUAGE sql
 STABLE
AS $function$
	SELECT CASE WHEN p_offre IS NOT NULL AND p_offre::text = ANY(regexp_split_to_array(TRIM(COALESCE(x.offresexclues, '')), '[,;[:space:]]+'))
	            THEN NULL ELSE x.id END
	FROM (SELECT b.id, b.offresexclues
	      FROM public.lephare_accessoire_bareme AS b
	      WHERE b.idcompagnie = p_compagnie AND b.actif AND b.dateeffet IS NOT NULL AND b.dateeffet <= p_effet
	      ORDER BY b.dateeffet DESC
	      LIMIT 1) AS x;
$function$;
