# Audit des claims PID Core et HAIP — 14 décembre 2026

Périmètre : PID mdoc et SD-JWT des scénarios Issuer Core et HAIP, après retrait
France Identité. Comparaison avec les requêtes PID des scénarios Verifier des
mêmes profils, ainsi qu'avec les présentations utilisées avant émission.
Les scénarios ETSI/EUDI Wallet et DIIP sont exclus.

## Méthode

Les configurations actives ont été relevées séparément dans les bases Hub locale
et AWS, dans des transactions PostgreSQL explicitement en lecture seule.
Seuls les identifiants, formats, VCT/doctype, mappings et DCQL ont été exportés.
Aucun secret, aucune clé de signature, aucune session utilisateur n'a été exporté.

Pour chaque dataset PID, les chemins émis ont été reconstruits à partir des
mappings de sa configuration Issuer et des noms métier réellement fournis par
la sandbox. La seule présence d'un attribut dans le dataset ne suffit donc pas.
Chaque credential a ensuite été comparé aux requêtes de même format et même
VCT/doctype, y compris entre Core et HAIP. Le contrôle porte sur les chemins
imbriqués, les restrictions de valeurs et les alternatives claim_sets.
Les autres credentials des demandes combinées mDL/PoR sont hors périmètre.

## Résultat

| Environnement | Datasets PID vérifiables | Comparaisons PID/DCQL | Claims demandés absents | Ressources absentes |
| --- | ---: | ---: | ---: | --- |
| AWS | 18 (11 SD-JWT, 7 mdoc) | 79 | 0 | Aucune |
| Local | 14 (11 SD-JWT, 3 mdoc) | 39 | 0 | Deux Issuers et quatre présentations |

Sur AWS, les neuf configurations de présentation suivantes ont été contrôlées :

- core-verifier : pid-sd-jwt, greek-pid-sd-jwt, eu-pid-mdoc.
- haip-verifier-2 : pid-sd-jwt, eu-pid-mdoc, pid-mdoc-and-mdl,
  pid-sd-jwt-and-proof-of-residence, pid-mdoc (autorisation avant émission).
- haip-pid-no-claims : pid-mdoc-no-claims (aucun attribut sélectif demandé).

Aucun claim DCQL absent ni restriction de valeur incompatible n'a été détecté,
y compris pour le PID grec et la variante Eileen Collins JPEG 2000 sur AWS.
Aucune modification de dataset, mapping ou DCQL n'était nécessaire sur les
ressources existantes. Ce contrôle de configuration ne constitue pas un parcours
Wallet réel ni une validation des signatures, de la confiance ou de la readiness.

## Limites locales à résoudre séparément

Quatre scénarios locaux ne peuvent pas être entièrement vérifiés, car leur
Issuer cible est absent :

- core-pid-issuer-mdoc : scénarios core-pid-issuer-mdoc et
  core-pid-issuer:mdoc-auth-code.
- haip-pid-issuer-mdoc-single : scénarios :offer et :eileen-collins-jp2.

Quatre présentations locales référencées sont également absentes :

- core-verifier / eu-pid-mdoc.
- haip-verifier-2 / eu-pid-mdoc.
- haip-verifier-2 / pid-mdoc-and-mdl.
- haip-verifier-2 / pid-sd-jwt-and-proof-of-residence.

Le bilan local est donc partiel. Aucune ressource Hub n'a été créée ou modifiée
pour masquer ces absences.

## Retrait France Identité livré

Deux scénarios Issuer et trois scénarios Verifier ont été retirés. Les catalogues
locaux et AWS répondent HTTP 200, sans entrée France Identité : Issuer Core 15,
Issuer HAIP 19, Verifier Core 6, Verifier HAIP 9 ; numérotation continue vérifiée.

AWS : seuls test_issuer_app.py et le catalogue USE_CASES de test_verifier_app.py
ont été mis à jour. Le service openid4vc-sandbox.service a été redémarré et la
santé publique indique status=ok, target=aws. Sauvegarde des deux fichiers :
/home/admin/hub-release-backups/sandbox-france-removal-20261214T163455Z.
Les changements locaux sur les portraits n'ont pas été déployés sur AWS lors
de cette opération.
