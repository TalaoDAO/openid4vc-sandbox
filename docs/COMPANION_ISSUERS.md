# Wallet Companion · scénarios Issuer CORE

La Sandbox 0.1.7 utilise exactement les Issuers de production de Companion.
Les identifiants numériques ci-dessous servent au contrôle administratif.
Le client envoie le slug, une seule configuration `personal_declaration_sd_jwt`
et les données fictives. Il utilise sa propre clé. Le Hub conserve le type 59,
le template 71, le [VCT commun](https://openid4vc-hub.com/vct/personal-declaration/personal_declaration_sd_jwt),
les clés de signature et les règles de validité.

| CORE | Usage | Issuer / configuration | Slug | Type signé |
|---|---|---|---|---|
| [17](https://sandbox.openid4vc-hub.com/issuer/core/17) | Déclaration sur l’honneur | 63 / 104 | wallet-companion-declaration | statement |
| [18](https://sandbox.openid4vc-hub.com/issuer/core/18) | Quittance de loyer | 80 / 121 | wallet-companion-rent-receipt | rent_receipt |
| [19](https://sandbox.openid4vc-hub.com/issuer/core/19) | Vente | 81 / 122 | wallet-companion-sale | sale |
| [20](https://sandbox.openid4vc-hub.com/issuer/core/20) | Hébergement | 82 / 123 | wallet-companion-accommodation | accommodation |
| [21](https://sandbox.openid4vc-hub.com/issuer/core/21) | Recommandation | 83 / 124 | wallet-companion-recommendation | recommendation |
| [22](https://sandbox.openid4vc-hub.com/issuer/core/22) | Remise de clés | 84 / 125 | wallet-companion-key-receipt | key_receipt |
| [23](https://sandbox.openid4vc-hub.com/issuer/core/23) | Mandat | 85 / 126 | wallet-companion-mandate | mandate |
| [24](https://sandbox.openid4vc-hub.com/issuer/core/24) | Reçu de paiement | 86 / 127 | wallet-companion-payment-receipt | payment_receipt |
| [25](https://sandbox.openid4vc-hub.com/issuer/core/25) | Prêt et restitution | 87 / 128 | wallet-companion-object-handover | object_handover |

Le numéro 16 reste réservé. Santa Claus Assistant disparaît du menu, ses
anciens liens CORE #16 et HAIP #21 répondent 404. Son formulaire historique
ne peut plus démarrer de session. Les ressources du Hub restent en place.

## Données et contrôles

Les huit nouveaux exemples sont dans `sandbox_data/companion-issuers.json`.
Les titres et slugs proviennent du catalogue du Hub
`scripts/data/companion-personal-presentations.json`. Le serveur choisit les
valeurs signées selon le scénario et la langue FR, EN, ES, DE, IT, PL ou EL.
Le texte affiché suit la langue choisie. Le visuel, le logo et les métadonnées
localisées sont lus par HTTP pour chaque Issuer. L’auteur Alex Example,
l’autre partie Casey Sample, la vérification d’identité et les faits sont fictifs.

Le POST calcule la date UTC du jour en JJ/MM/AAAA. La quittance concerne le
dernier mois complet. Le mandat couvre 30 jours calendaires, du jour courant
au jour +29 inclus, aux dates AAAA-MM-JJ. Seul le mandat contient ces bornes.
CORE #17 conserve ses six attributs. Les huit nouveaux scénarios ajoutent
`other_party`. Le Hub contrôle le type signé, le titre et la langue.

Les tests isolés ont validé les 56 jeux de données contre le schéma Hub
`schemas/companion/personal-declaration.schema.json` et son API locale de test.
Les 56 variantes de mauvais type ont été refusées. Aucune clé de production
dans ces tests. La recette publique vérifie seulement les pages, les métadonnées,
les droits et les routes retirées. Une émission réelle dans un Wallet exige
une autorisation séparée. Ne pas cliquer sur le bouton de démarrage pour un
simple contrôle de disponibilité.

[Procédure AWS](../deploy/AWS_0_1_7.md)
