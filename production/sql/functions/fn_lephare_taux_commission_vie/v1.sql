-- v1 (production 0238, demande du 2026-12-03 : « le taux de commission de la branche Vie, le produit AFA est 30 %, retraite
-- complémentaire 2 % ») : taux de commission du cabinet réglé sur l'offre commerciale Vie du devis (lephare_vie_offre,
-- Administration > Réglages par branche > Vie). L'offre est celle du devis, sinon celle du devis le plus proche dont il
-- découle (renouvellement, incorporation : idoldhist, comme production/vie_offres.CHAINE), sinon AFA (devis Vie d'avant les
-- offres commerciales). NULL hors Vie ou si l'offre n'a pas de taux : la confirmation garde alors le taux de la compagnie.
CREATE OR REPLACE FUNCTION public.fn_lephare_taux_commission_vie(p_id_devis integer)
 RETURNS numeric
 LANGUAGE plpgsql
 STABLE
AS $function$
DECLARE
	v_offre integer;
	v_taux numeric;
BEGIN
	IF NOT EXISTS (SELECT 1 FROM public.stddevis WHERE iddevis = p_id_devis AND idproduit = 10) THEN
		RETURN NULL;
	END IF;
	WITH RECURSIVE chaine(iddevis, idoldhist, rang) AS (
		SELECT d.iddevis, d.idoldhist, 0 FROM public.stddevis d WHERE d.iddevis = p_id_devis
		UNION ALL
		SELECT d.iddevis, d.idoldhist, c.rang + 1 FROM public.stddevis d JOIN chaine c ON d.iddevis = c.idoldhist
		WHERE c.rang < 1000 AND COALESCE(c.idoldhist, 0) <> 0 AND c.idoldhist <> c.iddevis
	)
	SELECT v.idoffre INTO v_offre
	FROM chaine c
	JOIN public.lephare_vie_devis v ON v.iddevis = c.iddevis
	ORDER BY c.rang
	LIMIT 1;
	IF v_offre IS NULL THEN
		SELECT o.idoffre INTO v_offre FROM public.lephare_vie_offre o WHERE o.code = 'AFA';
	END IF;
	SELECT o.taux_commission INTO v_taux FROM public.lephare_vie_offre o WHERE o.idoffre = v_offre;
	RETURN v_taux;
END;
$function$;
