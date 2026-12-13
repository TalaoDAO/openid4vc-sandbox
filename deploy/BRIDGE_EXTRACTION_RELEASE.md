# Sandbox 0.1.2 — livraison préparée

La sandbox reste un client externe du Hub et du Bridge, sans import runtime
ni accès à leurs bases. URL API locale Hub : http://192.168.0.65:5000.
Retour vers le site indépendant : http://192.168.0.65:5093.
Les paramètres AWS et les versions API/attestations restent inchangés.

Conserver les cinq configurations oidc_bridge_demos, leurs clients et callbacks
http://127.0.0.1:5077/.../callback. En local, lancer :

```sh
.venv/bin/python sandbox.py --host 0.0.0.0 --port 5077
```

Utiliser http://127.0.0.1:5077/bridge/ pour les démos OIDC sur le poste, afin de
conserver le même hôte que les callbacks et les cookies. Un autre appareil exige
HTTPS et des callbacks enregistrés : ne pas remplacer seulement l'hôte du navigateur.

Validation : 67 contrôles OIDC/isolation ; cinq clients actifs, callbacks exacts,
scopes/politiques et issuer cohérents dans les paramètres et la base locale Bridge.
Dix parcours inter-applications réels sur données fictives (cinq succès et cinq
annulations), avec code/signature JWT/PKCE/UserInfo et email simulé.
Le test optionnel est maintenu dans le dépôt Bridge :
https://github.com/TalaoDAO/bridge.git, integration_tests/test_sandbox_roundtrips.py.

Livrer indépendamment et conserver secrets.json, les états privés, client IDs et
issuer. Aucun init-db, upgrade-db, changement de clé ni migration à effectuer
pour ce lot. Aucun email réel, parcours Wallet réel ou déploiement AWS validé.

Validation finale sandbox : 223 tests réussis ; contrat sandbox/Bridge : 10 réussis.
