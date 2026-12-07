-- v2 (production 0247) : arrondi annulé (demande du 2026-11-17, constatée encore appliquée le 2026-12-07) : sans réglage
-- « montants.arrondi_pas », la TTC reste exacte (5 F avant). Remettre un pas de 5 dans les Règles de gestion le réactive.
CREATE OR REPLACE FUNCTION public.fn_lephare_arrondi_montant(p_montant numeric, p_id_produit integer DEFAULT NULL)
 RETURNS numeric
 LANGUAGE plpgsql
 STABLE
AS $function$
-- Arrondi des primes TTC, seulement si un pas est réglé (Administration > Paramètres du cabinet > Règles de gestion >
-- Arrondi des montants ; 0 ou 1, ou aucun réglage : montant inchangé). Avec un pas de 5 F et un seuil de 2 F, le montant
-- est ramené au multiple inférieur si son reste ne dépasse pas le seuil, porté au multiple supérieur au-delà :
-- 13 452 -> 13 450, 13 453 -> 13 455. Produit exclu : Administration > Produits.
DECLARE
	v_pas numeric;
	v_seuil numeric;
	v_entier numeric;
	v_reste numeric;
BEGIN
	IF p_montant IS NULL THEN
		RETURN NULL;
	END IF;

	IF p_id_produit IS NOT NULL AND EXISTS (SELECT 1 FROM public.lephare_produit_parametre
											WHERE idproduit = p_id_produit AND NOT arrondittc) THEN
		RETURN p_montant;
	END IF;

	v_pas := COALESCE(public.fn_lephare_parametre_nombre('montants.arrondi_pas', 0), 0);
	IF v_pas <= 1 THEN
		RETURN p_montant;
	END IF;
	v_seuil := COALESCE(public.fn_lephare_parametre_nombre('montants.arrondi_seuil', 2), 0);

	v_entier := ROUND(ABS(p_montant), 0);
	v_reste := MOD(v_entier, v_pas);
	IF v_reste > 0 THEN
		v_entier := CASE WHEN v_reste <= v_seuil THEN v_entier - v_reste ELSE v_entier - v_reste + v_pas END;
	END IF;
	RETURN SIGN(p_montant) * v_entier;
END;
$function$;
