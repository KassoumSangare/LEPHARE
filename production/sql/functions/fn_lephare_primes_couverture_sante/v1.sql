-- v1 (production 0244, demande du 2026-12-07 : « en santé classique lorsqu'on a plusieurs collèges permettre la saisie de la
-- prime de chaque collège et faire l'addition de la prime, faire facture unifiée ») : primes saisies pour chaque couverture
-- (collège, formule, zone) d'un devis Santé hors MINENE (lephare_sante_prime_couverture). Un devis sans ligne reprend celles du
-- devis dont il est issu (StdDevis.IdOldHist : renouvellement, avenant), en remontant jusqu'au premier qui en a.
CREATE OR REPLACE FUNCTION public.fn_lephare_primes_couverture_sante(id_devis integer)
RETURNS TABLE(idcollege integer, idoffresante integer, idzonecouverture integer, primefamille numeric, primeaffilie numeric,
	primeglobale numeric, iddevissource integer)
LANGUAGE sql
STABLE
AS $function$
	WITH RECURSIVE chaine(iddevis, rang) AS (
		SELECT id_devis, 0
		UNION ALL
		SELECT D.IdOldHist, C.rang + 1
		FROM chaine AS C
		JOIN public.StdDevis AS D ON D.IdDevis = C.iddevis
		WHERE COALESCE(D.IdOldHist, 0) > 0 AND D.IdOldHist <> C.iddevis AND C.rang < 30
	), source AS (
		SELECT C.iddevis
		FROM chaine AS C
		WHERE EXISTS (SELECT 1 FROM public.lephare_sante_prime_couverture AS X WHERE X.iddevis = C.iddevis)
		ORDER BY C.rang
		LIMIT 1
	)
	SELECT P.idcollege, P.idoffresante, P.idzonecouverture, COALESCE(P.primefamille, 0), COALESCE(P.primeaffilie, 0),
		COALESCE(P.primeglobale, 0), P.iddevis
	FROM public.lephare_sante_prime_couverture AS P
	JOIN source AS S ON S.iddevis = P.iddevis;
$function$;
