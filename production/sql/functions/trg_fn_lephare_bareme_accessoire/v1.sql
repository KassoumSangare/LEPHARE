-- Barème d'accessoires figé à l'émission de la quittance (lephare_quittance_bareme) : barème appliqué (vide : ancien
-- barème, dont la Santé). Écrit une seule fois, quand la quittance est rattachée au contrat ;
-- un changement ultérieur du barème ne touche jamais une quittance émise.
CREATE TABLE IF NOT EXISTS public.lephare_quittance_bareme (
	idquittance integer PRIMARY KEY,
	idbareme bigint NULL,
	bareme character varying(160) NOT NULL DEFAULT '',
	accessoire numeric(19,4) NOT NULL DEFAULT 0,
	datefige timestamp with time zone NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE OR REPLACE FUNCTION public.trg_fn_lephare_bareme_accessoire()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
	v_offre integer;
	v_bareme bigint;
	v_libelle character varying;
BEGIN
	SELECT dd.idoffre INTO v_offre
	FROM public.stddevisdetail AS dd
	WHERE dd.iddevis = NEW.iddevis
	ORDER BY dd.iddevisdetail
	LIMIT 1;
	IF NEW.idproduit IN (1, 4, 6, 7, 8, 9) THEN
		v_bareme := public.fn_lephare_accessoire_bareme(NEW.idcompagnie, NEW.dateeffet::date, v_offre);
	END IF;
	IF v_bareme IS NOT NULL THEN
		SELECT b.libelle || ', effet ' || to_char(b.dateeffet, 'DD/MM/YYYY') INTO v_libelle
		FROM public.lephare_accessoire_bareme AS b WHERE b.id = v_bareme;
	END IF;
	INSERT INTO public.lephare_quittance_bareme (idquittance, idbareme, bareme, accessoire)
	VALUES (NEW.idquittance, v_bareme, COALESCE(v_libelle, ''), COALESCE(NEW.accessoire, 0))
	ON CONFLICT (idquittance) DO NOTHING;
	RETURN NULL;
END;
$function$;

DROP TRIGGER IF EXISTS trg_lephare_bareme_accessoire ON public.stdcontrat;
CREATE TRIGGER trg_lephare_bareme_accessoire
	AFTER UPDATE OF idquittance ON public.stdcontrat
	FOR EACH ROW
	WHEN (COALESCE(NEW.idquittance, 0) <> 0 AND NEW.idquittance IS DISTINCT FROM OLD.idquittance)
	EXECUTE PROCEDURE public.trg_fn_lephare_bareme_accessoire();
