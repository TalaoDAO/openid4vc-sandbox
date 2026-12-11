# Portrait JPEG 2000 pour tests mdoc

Portrait photographique d’Eileen Collins, NASA, domaine public selon la documentation scikit-image.
Source : https://raw.githubusercontent.com/scikit-image/scikit-image/v0.19.3/skimage/data/astronaut.png
Provenance : https://pydocs.github.io/p/skimage/0.17.2/api/skimage.data.astronaut

Conversion locale de PNG vers JPEG 2000 (conteneur JP2), RGB, 512 × 512 pixels,
compression avec pertes, Pillow/OpenJPEG, quality_layers=[12]. Aucun recadrage.

- eileen-collins.jp2 : véritable fichier JPEG 2000, et non JPEG renommé.
- eileen-collins.jp2.base64.txt : contenu en Base64 standard.
- portrait-claim.json : champ portrait à intégrer aux claims de l’API ; mapping binary requis.

Fichier rouvert et décodé avec Pillow ; signature JP2 vérifiée.
Fixture uniquement : aucune configuration active ni émission réelle modifiée.

Biographical source: https://www.nasa.gov/history/SP-4225/documentation/mission-summaries/sts84/biographies/biographies.htm
Only name, birth date/place, nationality and portrait describe Eileen Collins. Credential dates, issuer and document number are fictitious test data. No private contact/address is used.
