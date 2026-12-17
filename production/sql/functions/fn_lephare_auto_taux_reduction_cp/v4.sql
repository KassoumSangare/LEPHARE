CREATE OR REPLACE FUNCTION public.fn_lephare_auto_taux_reduction_cp(id_compagnie integer, code_categorie character varying, id_sous_garantie integer, nature character varying, taux numeric)
 RETURNS numeric
 LANGUAGE plpgsql
 STABLE
AS $function$
-- Taux imprimé dans les colonnes « BNS » et « Autres » (réduction commerciale) d'une ligne de garantie des Conditions
-- Particulières Auto (fn_liste_garanties_souscrites) : le taux du véhicule sur les garanties où le moteur
-- (fn_garantie_offre) l'applique, 0 ailleurs. Mêmes exclusions que le moteur :
--   toutes compagnies : aucune réduction sur les garanties du groupe responsabilité civile (règle de l'utilisateur du
--     2026-12-03 pour le BNS ; la réduction commerciale ne s'y appliquait déjà pas). Une CP calculée avant cette règle,
--     dont la RC porte encore le BNS, est reconnue par fn_liste_garanties_souscrites v3 ;
--   NSIA (et compagnies sans moteur, CP au modèle NSIA) : fn_calcul_reduction_commerciale et fn_calcul_prime_prorata v3
--     (BNS appliqué au bris de glace toits ouvrants, 172) ;
--   AMSA (21) et SUNU (14) : fn_garantie_offre_cat*_amsa / _sunu ;
--   Pool TPV (catégorie 204, fn_garantie_offre_tpv) : ni BNS ni réduction.
-- FGA (2) et CEDEAO (3) : jamais.
-- v3 (production 0259) : individuelle chauffeur (16) de NSIA, forfait sans réduction ni BNS.
-- v4 (production 0261) : malus (taux BNS négatif) imprimé sur la RC (1) de NSIA.
DECLARE
	id_groupe integer;
BEGIN
	IF COALESCE(taux, 0) = 0 OR id_sous_garantie IN (2, 3) OR TRIM(COALESCE(code_categorie, '')) = '204' THEN
		RETURN 0.0;
	END IF;

	-- Malus (BNS négatif) : imprimé aussi sur la RC, où le moteur NSIA l'applique (fn_calcul_prime_prorata v4)
	IF UPPER(COALESCE(nature, '')) = 'BNS' AND taux < 0 AND id_sous_garantie = 1 AND id_compagnie NOT IN (14, 21) THEN
		RETURN taux;
	END IF;

	-- Ni BNS ni réduction commerciale sur les garanties du groupe responsabilité civile
	SELECT SG.IdGarantie
	INTO id_groupe
	FROM StdSousGarantie AS SG
	WHERE SG.IdSousGarantie = id_sous_garantie;
	IF COALESCE(id_groupe, 0) = 1 THEN
		RETURN 0.0;
	END IF;

	IF UPPER(COALESCE(nature, '')) = 'BNS' THEN
		IF id_compagnie IN (14, 21) THEN
			RETURN CASE WHEN id_sous_garantie NOT IN (3, 22) THEN taux ELSE 0.0 END;
		END IF;
		RETURN CASE WHEN id_sous_garantie NOT IN (3, 16, 17, 18, 19, 20, 22, 163, 164, 169, 173, 176, 177, 178, 179) THEN taux ELSE 0.0 END;
	END IF;

	IF id_compagnie IN (14, 21) THEN
		RETURN CASE WHEN id_sous_garantie NOT IN (3, 4, 22) THEN taux ELSE 0.0 END;
	END IF;
	RETURN CASE WHEN id_sous_garantie NOT IN (3, 16, 17, 18, 19, 20, 163, 164, 169, 172, 173, 174, 175, 178, 179) THEN taux ELSE 0.0 END;
END;
$function$
