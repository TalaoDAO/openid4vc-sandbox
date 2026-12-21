"""
Standalone Proof of Residence test application for openid4vc-hub.

What it does:
- Displays a menu of configured Issuer scenarios (up to 50 per target).
- Uses one or more fixed Credential Configurations and Credential Datasets
  configured for the selected Issuer scenario, including repeated Datasets for
  one configuration in a Pre-Authorized Code flow. The OpenID4VP scenario
  waits for a verified presentation before the application supplies its data.
- Calls POST /api/v1/issuances with X-API-Key.
- Uses the grant configured per Issuer scenario. Pre-Authorized Code scenarios
  require Transaction Code 123456; Authorization Code scenarios explicitly
  select either Hub test consent or OpenID4VP and omit tx_code.
- Renders the returned qr_code_content as a QR code on desktop or as a Wallet
  deep-link button in a smartphone browser.
- Polls GET /api/v1/issuances/{issuance_id} through a local proxy so the API
  key is never exposed to the browser.
- Removes the Wallet offer as soon as its one-time grant has been exchanged.
- Displays SUCCESS when the issuance status becomes "completed".

"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import re
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import requests
from flask import (
    Blueprint,
    Flask,
    abort,
    jsonify,
    redirect,
    render_template_string,
    request,
    url_for,
)
from itsdangerous import BadSignature, URLSafeTimedSerializer

from sandbox_deferred import start_deferred_decision_worker

from sandbox_common import (
    SandboxSettings,
    api_headers,
    fetch_public_json,
    hub_url,
    is_smartphone_request,
    pretty_json,
    qr_data_uri,
    response_json_or_text,
    well_known_url,
)

PROOF_OF_RESIDENCE_CLAIMS = {
    "resident_address": "100 Kifisias Avenue, Marousi 151 24, Athens, Greece",
    "street_name": "Kifisias Avenue",
    "building_number": "100",
    "postal_code": "151 24",
    "locality": "Marousi",
    "region": "Athens",
    "country": "GR",
}

SECOND_PROOF_OF_RESIDENCE_CLAIMS = {
    "resident_address": "10 rue de la Paix, 75002 Paris, France",
    "street_name": "rue de la Paix",
    "building_number": "10",
    "postal_code": "75002",
    "locality": "Paris",
    "region": "Ile-de-France",
    "country": "FR",
}

PID_CLAIMS = {
    "family_name": "Doe",
    "given_name": "Jane",
    "birthdate": "1990-01-01",
    "place_of_birth": {
        "country": "FR",
        "region": "Ile-de-France",
        "locality": "Paris",
    },
    "nationalities": ["FR"],
    "date_of_expiry": "2035-01-01",
    "issuing_authority": "France Identite Playground",
    "issuing_country": "FR",
    "sex": 2,
    "email": "jane.doe@example.com",
    "phone_number": "+33102030405",
    "address": {
        "formatted": "10 rue de la Paix, 75002 Paris, France",
        "country": "FR",
        "region": "Ile-de-France",
        "locality": "Paris",
        "postal_code": "75002",
        "street_address": "rue de la Paix",
        "house_number": "10",
    },
    "document_number": "PID-TEST-0001",
    "issuing_jurisdiction": "FR",
    "date_of_issuance": "2026-08-24",
}

# The France Identite mdoc mappings use flat business sources for address
# components; the resulting credential uses resident_* element identifiers.
PID_MDOC_CLAIMS = copy.deepcopy(PID_CLAIMS)
PID_MDOC_CLAIMS.update(
    {
        "address": PID_CLAIMS["address"]["formatted"],
        "address_country": PID_CLAIMS["address"]["country"],
        "address_region": PID_CLAIMS["address"]["region"],
        "address_locality": PID_CLAIMS["address"]["locality"],
        "address_postal_code": PID_CLAIMS["address"]["postal_code"],
        "address_street_address": (
            f"{PID_CLAIMS['address']['house_number']} "
            f"{PID_CLAIMS['address']['street_address']}"
        ),
    }
)

QES = json.loads(
    (Path(__file__).resolve().parent / "sandbox_data/qes-sandbox.json").read_text()
)["claims"]

GR_PID = {
    "family_name": "Papadopoulos",
    "given_name": "Ioannis",
    "birthdate": "1975-05-15",
    "place_of_birth": {
        "locality": "Amarousio Attikis",
    },
    "portrait": "data:image/jpeg;base64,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",
    "nationalities": ["GR"],
    "date_of_expiry": "2035-01-01",
    "issuing_authority": "France Identite Playground",
    "issuing_country": "FR",
    "sex": 1,
    "email": "ioannis.papadopoulos@example.com",
    "phone_number": "+30000000000",
    "issuing_jurisdiction": "GR",
}

# Reuse the same demo JPEG for all PID SD-JWT and mdoc scenarios.
PID_CLAIMS["portrait"] = GR_PID["portrait"]
PID_MDOC_CLAIMS["portrait"] = GR_PID["portrait"]

EMPLOYEE_MDOC_CLAIMS = {
    "given_name": "Jane",
    "family_name": "Doe",
    "employee_id": "EMP-TEST-0001",
    "email": "jane.doe@example.com",
    "job_title": "Software Engineer",
    "department": "Engineering",
    "employer_name": "Example Sandbox Company",
    "employer_id": "COMPANY-TEST-0001",
    "employment_start_date": "2025-01-01",
    "employment_end_date": "2030-12-31",
    "issuing_authority": "Example Sandbox HR Department",
    "portrait": GR_PID["portrait"],
}

# Standalone fictitious EAA dataset; no Hub runtime imports.
EMPLOYEE_SD_JWT_CLAIMS = json.loads(
    (Path(__file__).resolve().parent / "sandbox_data/diip-employee-badge.json").read_text(encoding="utf-8")
)["claims"]


DRIVING_LICENCE_CLAIMS = {
    "family_name": "Doe",
    "given_name": "Jane",
    "birth_date": "1990-01-01",
    "issue_date": "2025-01-01",
    "expiry_date": "2035-01-01",
    "issuing_country": "FR",
    "issuing_authority": "Sandbox Driving Licence Authority",
    "document_number": "TEST-MDL-0001",
    "portrait": GR_PID["portrait"],
    "driving_privileges": [
        {
            "vehicle_category_code": "B",
            "issue_date": "2010-06-01",
            "expiry_date": "2035-01-01",
        }
    ],
    "un_distinguishing_sign": "F",
    "portrait_capture_date": "2025-01-01T00:00:00Z",
    "age_over_18": True,
}

# Chaque cas possède sa propre définition ci-dessous, regroupée par profil.
# Les datasets communs sont copiés pour conserver des cas indépendants.
ISSUERS = (
    # ==================== ISSUER CORE ====================
    # Profil CORE | Test #1 | /issuer/core/1
    {
        "name": "PoR SD-JWT with two datasets",
        "slug": "core-por-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-por-issuer",
        "description": "pre authorized code, authorization_details returned by the Hub",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            },
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(SECOND_PROOF_OF_RESIDENCE_CLAIMS),
            },
        ],
    },
    # Profil CORE | Test #2 | /issuer/core/2
    {
        "name": "PoR + PID SD-JWT",
        "slug": "core-por-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-por-issuer:por-pid",
        "description": "pre authorized code, two credentials",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            },
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            },
        ],
    },
    # Profil CORE | Test #3 | /issuer/core/3
    {
        "name": "PoR + PID SD-JWT · Authorization Code",
        "slug": "core-por-issuer",
        "grant_type": "authorization_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "core-por-issuer:por-pid-auth-code",
        "description": "authorization code with Hub test consent, two credentials",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            },
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            },
        ],
    },
    # Profil CORE | Test #4 | /issuer/core/4
    {
        "name": "PID SD-JWT",
        "slug": "core-pid-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-pid-issuer",
        "description": "pre authorized code",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil CORE | Test #5 | /issuer/core/5
    {
        "name": "PID SD-JWT · Authorization Code",
        "slug": "core-pid-issuer",
        "grant_type": "authorization_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "core-pid-issuer:pid-auth-code",
        "description": "authorization code with Hub test consent",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil CORE | Test #6 | /issuer/core/6
    {
        "name": "EU PID mdoc — Rulebook actuel",
        "slug": "core-pid-issuer-mdoc",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-pid-issuer-mdoc",
        "description": "pre authorized code mdoc",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": copy.deepcopy(PID_MDOC_CLAIMS),
            }
        ],
    },
    # Profil CORE | Test #7 | /issuer/core/7
    {
        "name": "EU PID mdoc — Rulebook actuel · Authorization Code",
        "slug": "core-pid-issuer-mdoc",
        "grant_type": "authorization_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "core-pid-issuer:mdoc-auth-code",
        "description": "authorization code with Hub test consent, mdoc",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": copy.deepcopy(PID_MDOC_CLAIMS),
            }
        ],
    },
    # Profil CORE | Test #8 | /issuer/core/8
    {
        "name": "GREEK PID SD-JWT",
        "slug": "greek-pid",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "greek-pid",
        "description": "pre authorized code, sd-jwt vc, portrait",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(GR_PID),
            }
        ],
    },
    # Profil CORE | Test #9 | /issuer/core/9
    {
        "name": "QES ATTESTATION SD-JWT",
        "slug": "ques-attestation",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "ques-attestation",
        "description": "CORE issuance of the service-user attestation for HAIP QES approval.",
        "credentials": [
            {
                "credential_configuration_id": "qtsp_service_user_sd_jwt",
                "claims": copy.deepcopy(QES),
            }
        ],
    },
    # Profil CORE | Test #10 | /issuer/core/10
    {
        "name": "Proof of Age mdoc",
        "slug": "age-verification-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "age-verification-issuer:pre-authorized",
        "description": "pre authorized code, mdoc, age_over_18=true",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.av.1",
                "claims": {"age_over_18": True},
            }
        ],
    },
    # Profil CORE | Test #11 | /issuer/core/11
    {
        "name": "Driving Licence mdoc",
        "slug": "core-mdl-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-mdl-issuer:pre-authorized",
        "description": "pre authorized code, ISO mDL, portrait and driving privileges",
        "credentials": [
            {
                "credential_configuration_id": "mdl",
                "claims": copy.deepcopy(DRIVING_LICENCE_CLAIMS),
            }
        ],
    },
    # Profil CORE | Test #12 | /issuer/core/12
    {
        "name": "GREEK PID SD-JWT · Authorization Code",
        "slug": "greek-pid",
        "grant_type": "authorization_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "greek-pid:pid-auth-code",
        "description": "authorization code with Hub test consent, sd-jwt vc, portrait",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(GR_PID),
            }
        ],
    },
    # Profil CORE | Test #13 | /issuer/core/13
    {
        "name": "Employee mdoc · Pre-Authorized Code",
        "slug": "core-employee-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-employee-issuer:pre-authorized",
        "description": "pre authorized code, fictitious employee mdoc",
        "credentials": [{"credential_configuration_id": "employee_mdoc",
                         "claims": copy.deepcopy(EMPLOYEE_MDOC_CLAIMS)}],
    },
    # Profil CORE | Test #14 | /issuer/core/14
    {
        "name": "Employee mdoc · Authorization Code",
        "slug": "core-employee-issuer",
        "grant_type": "authorization_code",
        "authorization": {"mode": "test_consent"},
        "profile": "core",
        "initiation_mode": "issuer_initiated",
        "selection_id": "core-employee-issuer:auth-code",
        "description": "authorization code with Hub test consent, fictitious employee mdoc",
        "credentials": [{"credential_configuration_id": "employee_mdoc",
                         "claims": copy.deepcopy(EMPLOYEE_MDOC_CLAIMS)}],
    },
    # ==================== ISSUER HAIP ====================
    # Profil HAIP | Test #1 | /issuer/haip/1
    {
        "name": "PID SD-JWT · Pre-Authorized Code",
        "slug": "haip-pid-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-pid-issuer",
        "description": "pre authorized code",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil HAIP | Test #2 | /issuer/haip/2
    {
        "name": "PID SD-JWT · Authorization Code",
        "slug": "haip-pid-issuer",
        "grant_type": "authorization_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "haip-pid:pid-auth-code",
        "description": "authorization code with Hub test consent",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil HAIP | Test #3 | /issuer/haip/3
    {
        "name": "PoR + PID SD-JWT · Pre-Authorized Code",
        "slug": "haip-por-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-por-issuer:por-pid",
        "description": "pre authorized code, two credentials",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            },
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            },
        ],
    },
    # Profil HAIP | Test #4 | /issuer/haip/4
    {
        "name": "PoR + PID SD-JWT · Authorization Code",
        "slug": "haip-por-issuer",
        "grant_type": "authorization_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "haip-por-issuer:por-pid-auth-code",
        "description": "authorization code with Hub test consent, two credentials",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            },
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            },
        ],
    },
    # Profil HAIP | Test #5 | /issuer/haip/5
    {
        "name": "EU PID mdoc — Rulebook actuel · Pre-Authorized Code - Batch 10 - jwt proof no key attestation needed",
        "slug": "haip-pid-issuer-mdoc",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-pid-issuer-mdoc",
        "description": "pre authorized code mdoc",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": copy.deepcopy(PID_MDOC_CLAIMS),
            }
        ],
    },
    # Profil HAIP | Test #6 | /issuer/haip/6
    {
        "name": "PID SD-JWT · Wallet initiated",
        "slug": "haip-wallet-pid",
        "grant_type": "authorization_code",
        "profile": "haip",
        "initiation_mode": "wallet_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "haip-wallet-pid",
        "description": "Wallet initiated · test_consent · Authorize or Deny on the Hub",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil HAIP | Test #7 | /issuer/haip/7
    {
        "name": "EU PID mdoc — Rulebook actuel · Wallet initiated",
        "slug": "haip-wallet-pid-mdoc",
        "grant_type": "authorization_code",
        "profile": "haip",
        "initiation_mode": "wallet_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "haip-wallet-pid-mdoc",
        "description": "Wallet initiated · test_consent · Authorize or Deny on the Hub",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": {
                    "portrait": GR_PID["portrait"],
                    "family_name": "Doe",
                    "given_name": "Jane",
                    "birthdate": "1990-01-01",
                    "place_of_birth": {
                        "country": "FR",
                        "region": "Ile-de-France",
                        "locality": "Paris",
                    },
                    "nationalities": ["FR"],
                    "date_of_expiry": "2035-01-01",
                    "issuing_authority": "France Identite Playground",
                    "issuing_country": "FR",
                    "sex": 2,
                    "email": "jane.doe@example.com",
                    "phone_number": "+33102030405",
                    "document_number": "PID-TEST-0001",
                    "issuing_jurisdiction": "FR",
                    "date_of_issuance": "2026-08-24",
                    "address_country": "FR",
                    "address_region": "Ile-de-France",
                    "address_locality": "Paris",
                    "address_postal_code": "75002",
                    "address_street_address": "10 rue de la Paix",
                },
            }
        ],
    },
    # Profil HAIP | Test #8 | /issuer/haip/8
    {
        "name": "EU PID mdoc — Rulebook actuel · Credential Offer  batch 10 ",
        "slug": "haip-pid-issuer-mdoc",
        "grant_type": "authorization_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "api_initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "haip-pid-issuer-mdoc:offer",
        "description": "B Authorization Code · Credential Offer",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": {
                    "portrait": GR_PID["portrait"],
                    "family_name": "Doe",
                    "given_name": "Jane",
                    "birthdate": "1990-01-01",
                    "place_of_birth": {
                        "country": "FR",
                        "region": "Ile-de-France",
                        "locality": "Paris",
                    },
                    "nationalities": ["FR"],
                    "date_of_expiry": "2035-01-01",
                    "issuing_authority": "France Identite Playground",
                    "issuing_country": "FR",
                    "sex": 2,
                    "email": "jane.doe@example.com",
                    "phone_number": "+33102030405",
                    "document_number": "PID-TEST-0001",
                    "issuing_jurisdiction": "FR",
                    "date_of_issuance": "2026-08-24",
                    "address_country": "FR",
                    "address_region": "Ile-de-France",
                    "address_locality": "Paris",
                    "address_postal_code": "75002",
                    "address_street_address": "10 rue de la Paix",
                },
            }
        ],
    },
    # Profil HAIP | Test #9 | /issuer/haip/9
    {
        "name": "Driving Licence mdoc · Pre-Authorized Code",
        "slug": "haip-mdl-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-mdl-issuer:pre-authorized",
        "description": "HAIP pre authorized code, ISO mDL, portrait and driving privileges",
        "credentials": [
            {
                "credential_configuration_id": "mdl",
                "claims": copy.deepcopy(DRIVING_LICENCE_CLAIMS),
            }
        ],
    },
    # Profil HAIP | Test #10 | /issuer/haip/10
    {
        "name": "Proof of Age mdoc · Pre-Authorized Code",
        "slug": "haip-age-verification-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-age-verification-issuer:pre-authorized",
        "description": "HAIP pre authorized code, mdoc, age_over_18=true",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.av.1",
                "claims": {"age_over_18": True},
            }
        ],
    },
    # Profil HAIP | Test #11 | /issuer/haip/11
    {
        "name": "Employee mdoc · Pre-Authorized Code",
        "slug": "haip-employee-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-employee-issuer:pre-authorized",
        "description": "HAIP pre authorized code, fictitious employee mdoc",
        "credentials": [{"credential_configuration_id": "employee_mdoc",
                         "claims": copy.deepcopy(EMPLOYEE_MDOC_CLAIMS)}],
    },
    # Profil HAIP | Test #12 | /issuer/haip/12
    {
        "name": "Employee mdoc · Authorization Code",
        "slug": "haip-employee-issuer",
        "grant_type": "authorization_code",
        "authorization": {"mode": "test_consent"},
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "selection_id": "haip-employee-issuer:auth-code",
        "description": "HAIP authorization code with Hub test consent, fictitious employee mdoc",
        "credentials": [{"credential_configuration_id": "employee_mdoc",
                         "claims": copy.deepcopy(EMPLOYEE_MDOC_CLAIMS)}],
    },
    # ==================== ISSUER ETSI / EUDI Wallet ====================
    # Profil ETSI / EUDI Wallet | Test #1 | /issuer/eudi_wallet/1
    {
        "name": "PoR SD-JWT · Pre-Authorized Code",
        "slug": "eudi-por-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "eudi_wallet",
        "initiation_mode": "issuer_initiated",
        "selection_id": "eudi:eudi-por-issuer:pre-authorized",
        "description": "EUDI Wallet · Proof of Residence · Pre-Authorized Code",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            }
        ],
    },
    # Profil ETSI / EUDI Wallet | Test #2 | /issuer/eudi_wallet/2
    {
        "name": "PID SD-JWT · Authorization Code",
        "slug": "eudi-pid-issuer",
        "grant_type": "authorization_code",
        "profile": "eudi_wallet",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "eudi:haip-pid:pid-auth-code",
        "description": "authorization code with Hub test consent",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil ETSI / EUDI Wallet | Test #3 | /issuer/eudi_wallet/3
    {
        "name": "PoR + QES Attestation SD-JWT · Pre-Authorized Code",
        "slug": "eudi-por-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "eudi_wallet",
        "initiation_mode": "issuer_initiated",
        "selection_id": "eudi:eudi-por-issuer:por-qes-pre-authorized",
        "description": "EUDI Wallet · PoR + QES Attestation · Pre-Authorized Code",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
            },
            {
                "credential_configuration_id": "qtsp_service_user_sd_jwt",
                "claims": copy.deepcopy(QES),
            },
        ],
    },
    # Profil ETSI / EUDI Wallet | Test #4 | /issuer/eudi_wallet/4
    {
        "name": "PID · Credential Offer batch 10 with attestation as proof ",
        "slug": "eudi-pid-issuer-mdoc",
        "grant_type": "authorization_code",
        "profile": "eudi_wallet",
        "initiation_mode": "issuer_initiated",
        "api_initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "eudi:haip-pid-issuer-mdoc:offer",
        "description": "Both-enabled Issuer · Authorization Code · Credential Offer",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": {
                    "portrait": GR_PID["portrait"],
                    "family_name": "Doe",
                    "given_name": "Jane",
                    "birthdate": "1990-01-01",
                    "place_of_birth": {
                        "country": "FR",
                        "region": "Ile-de-France",
                        "locality": "Paris",
                    },
                    "nationalities": ["FR"],
                    "date_of_expiry": "2035-01-01",
                    "issuing_authority": "France Identite Playground",
                    "issuing_country": "FR",
                    "sex": 2,
                    "email": "jane.doe@example.com",
                    "phone_number": "+33102030405",
                    "document_number": "PID-TEST-0001",
                    "issuing_jurisdiction": "FR",
                    "date_of_issuance": "2026-08-24",
                    "address_country": "FR",
                    "address_region": "Ile-de-France",
                    "address_locality": "Paris",
                    "address_postal_code": "75002",
                    "address_street_address": "10 rue de la Paix",
                },
            }
        ],
    },
    # Profil ETSI / EUDI Wallet | Test #5 | /issuer/eudi_wallet/5
    {
        "name": "Driving Licence mdoc · Pre-Authorized Code",
        "slug": "eudi-mdl-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "eudi_wallet",
        "initiation_mode": "issuer_initiated",
        "selection_id": "eudi:haip-mdl-issuer:pre-authorized",
        "description": "EUDI Wallet pre authorized code, ISO mDL, portrait and driving privileges",
        "credentials": [
            {
                "credential_configuration_id": "mdl",
                "claims": copy.deepcopy(DRIVING_LICENCE_CLAIMS),
            }
        ],
    },
    # Profil ETSI / EUDI Wallet | Test #6 | /issuer/eudi_wallet/6
    {
        "name": "Proof of Age mdoc · Pre-Authorized Code",
        "slug": "eudi-age-verification-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "eudi_wallet",
        "initiation_mode": "issuer_initiated",
        "selection_id": "eudi:haip-age-verification-issuer:pre-authorized",
        "description": "EUDI Wallet pre authorized code, mdoc, age_over_18=true",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.av.1",
                "claims": {"age_over_18": True},
            }
        ],
    },
    # ==================== ISSUER DIIP V5 (masqué dans le menu) ====================
    # Profil DIIP V5 (masqué dans le menu) | Test #1 | /issuer/diip_v5/1
    {
        "name": "PID ISSUER",
        "slug": "diip-pid-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "diip_v5",
        "initiation_mode": "issuer_initiated",
        "selection_id": "diip-pid-issuer",
        "description": "pre authorized code sd-jwt",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
                "claims": copy.deepcopy(PID_CLAIMS),
            }
        ],
    },
    # Profil DIIP V5 (masqué dans le menu) | Test #2 | /issuer/diip_v5/2
    {
        "name": "QES ATTESTATION· Authorization Code",
        "slug": "diip-qes-attestation",
        "grant_type": "authorization_code",
        "profile": "diip_v5",
        "initiation_mode": "issuer_initiated",
        "authorization": {"mode": "test_consent"},
        "selection_id": "ques-attestation:qes-auth-code",
        "description": "authorization code with Hub test consent, sd-jwt vc",
        "credentials": [
            {
                "credential_configuration_id": "qtsp_service_user_sd_jwt",
                "claims": copy.deepcopy(QES),
            }
        ],
    },
    # Profil DIIP V5 | Test #3 | /issuer/diip_v5/3 (legacy URLs preserved)
    {
        "name": "Employee badge EAA · Pre-Authorized Code",
        "slug": "diip-employee-issuer",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "diip_v5",
        "initiation_mode": "issuer_initiated",
        "selection_id": "diip-employee-issuer:pre-authorized",
        "description": "Fictitious non-qualified EAA employee badge, dc+sd-jwt, did:web Issuer and did:jwk Wallet. DIIP subset, not full conformance.",
        "credentials": [{"credential_configuration_id": "employee_sd_jwt",
                         "claims": copy.deepcopy(EMPLOYEE_SD_JWT_CLAIMS)}],
    },

)

# Append without changing the existing per-profile test numbers.
ISSUERS += tuple(
    {
        "name": "PoR SD-JWT · Deferred (30 seconds)",
        "slug": slug,
        "selection_id": f"{slug}:deferred",
        "profile": profile,
        "description": "Pre-Authorized Code; available about 30 seconds after the Wallet credential request. Keep the sandbox running.",
        "deferred_delay_seconds": 30,
        "credentials": [{
            "credential_configuration_id": "proof_of_residence_sd_jwt_deferred",
            "claims": copy.deepcopy(PROOF_OF_RESIDENCE_CLAIMS),
        }],
    }
    for profile, slug in (
        ("core", "core-por-issuer"),
        ("haip", "haip-por-issuer"),
        ("eudi_wallet", "eudi-por-issuer"),
    )
)

# Append after the deferred scenarios to preserve their test numbers.
ISSUERS += (
    # Profil HAIP | Test #14 | /issuer/haip/14
    {
        "name": "EU PID mdoc — Rulebook actuel · Pre-Authorized Code · Single credential",
        "slug": "haip-pid-issuer-mdoc-single",
        "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
        "profile": "haip",
        "initiation_mode": "issuer_initiated",
        "api_initiation_mode": "issuer_initiated",
        "selection_id": "haip-pid-issuer-mdoc-single:offer",
        "description": "Pre-Authorized Code · Transaction code 123456 · Credential Offer · Requires an Issuer with batch issuance disabled",
        "credentials": [
            {
                "credential_configuration_id": "eu.europa.ec.eudi.pid_mdoc",
                "claims": {
                    "portrait": GR_PID["portrait"],
                    "family_name": "Doe",
                    "given_name": "Jane",
                    "birthdate": "1990-01-01",
                    "place_of_birth": {
                        "country": "FR",
                        "region": "Ile-de-France",
                        "locality": "Paris",
                    },
                    "nationalities": ["FR"],
                    "date_of_expiry": "2035-01-01",
                    "issuing_authority": "France Identite Playground",
                    "issuing_country": "FR",
                    "sex": 2,
                    "email": "jane.doe@example.com",
                    "phone_number": "+33102030405",
                    "document_number": "PID-TEST-0001",
                    "issuing_jurisdiction": "FR",
                    "date_of_issuance": "2026-08-24",
                    "address_country": "FR",
                    "address_region": "Ile-de-France",
                    "address_locality": "Paris",
                    "address_postal_code": "75002",
                    "address_street_address": "10 rue de la Paix",
                },
            }
        ],
    },
)

# HAIP #15: Employee Badge after PID verification.
ISSUERS += ({
    "name": "Employee Badge after PID verification",
    "slug": "haip-employee-issuer",
    "profile": "haip",
    "selection_id": "haip-employee-issuer:employee-after-pid",
    "grant_type": "authorization_code",
    "initiation_mode": "issuer_initiated",
    "description": "Present a PID mdoc, then receive an Employee Badge with its verified given/family names and fictitious employment details.",
    "authorization": {
        "mode": "openid4vp",
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "pid-mdoc",
    },
    "employee_from_pid": True,
    "credentials": [{"credential_configuration_id": "employee_mdoc"}],
    "application_finalization": {"credentials": [{
        "credential_configuration_id": "employee_mdoc",
        "claims": {key: copy.deepcopy(value) for key, value in EMPLOYEE_MDOC_CLAIMS.items()
                   if key not in {"given_name", "family_name", "email", "portrait"}},
    }]},
},)

# Cas spéciaux hors menu : aucun numéro de test affiché.
SPECIAL_ISSUER_SCENARIOS = (
    # Profil CORE | PoR après vérification PID | Hors menu
    {
        "name": "PoR after PID verification",
        "selection_id": "core-por-issuer:por-after-pid",
        "profile": "core",
        "description": "authorization code: verify an existing PID, then let the application supply "
        "the Proof of Residence claims",
        "slug": "core-por-issuer",
        "grant_type": "authorization_code",
        "authorization": {
            "mode": "openid4vp",
            "verifier": "core-verifier",
            "presentation_configuration_id": "pid-sd-jwt",
        },
        "credentials": [
            {"credential_configuration_id": "proof_of_residence_sd_jwt_v2"}
        ],
        "application_finalization": {
            "credentials": [
                {
                    "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                    "claims": copy.deepcopy(SECOND_PROOF_OF_RESIDENCE_CLAIMS),
                }
            ]
        },
    },
    # Profil HAIP | PoR après vérification PID | Hors menu
    {
        "name": "PoR after PID verification",
        "selection_id": "haip-por-issuer:por-after-pid",
        "profile": "haip",
        "description": "authorization code: verify an existing PID, then let the application supply "
        "the Proof of Residence claims",
        "slug": "haip-por-issuer",
        "grant_type": "authorization_code",
        "authorization": {
            "mode": "openid4vp",
            "verifier": "haip-verifier-2",
            "presentation_configuration_id": "pid-sd-jwt",
        },
        "credentials": [
            {"credential_configuration_id": "proof_of_residence_sd_jwt_v2"}
        ],
        "application_finalization": {
            "credentials": [
                {
                    "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                    "claims": copy.deepcopy(SECOND_PROOF_OF_RESIDENCE_CLAIMS),
                }
            ]
        },
    },
)


# HAIP #16: expose the historical PoR-after-PID demo.
ISSUERS += tuple(
    dict(scenario, description=(
        "Present an existing PID SD-JWT, then receive a fictitious Proof of Residence. "
        "The supplied address is demo data, not verified by this test. Keep this page open."
    ))
    for scenario in SPECIAL_ISSUER_SCENARIOS if scenario["profile"] == "haip"
)

# HAIP #17/#18: shared fictitious diploma data; no PID or provider account access.
BCDIPLOMA_DEMO_CLAIMS = {
    "family_name": "Martin", "given_name": "Camille",
    "qualification_title": "Master Informatique — démonstration",
    "academic_year": "2025-2026", "grade": "Bien", "ects_credits": 120,
    "awarding_body": "Université de démonstration (fictive)",
}
ISSUERS += tuple({
    "name": name,
    "selection_id": f"haip-bcdiploma-issuer:{selection}",
    "profile": "haip",
    "slug": slug,
    "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
    "initiation_mode": "issuer_initiated",
    "description": description + " Test only: no diploma or PID verification.",
    "credentials": [{
        "credential_configuration_id": configuration_id,
        "claims": copy.deepcopy(BCDIPLOMA_DEMO_CLAIMS),
    }],
} for name, slug, selection, configuration_id, description in (
    ("BCDiploma · Certificate of degree completion", "haip-bcdiploma-issuer", "pre-authorized",
     "attestation_reussite_diplome_sd_jwt",
     "Receive a fictitious degree completion attestation (SD-JWT). External VCT hosted by BCDiploma."),
    ("BCDiploma · Certificate of degree completion · mdoc", "haip-bcdiploma-mdoc-issuer", "pre-authorized-mdoc",
     "attestation_reussite_diplome_mdoc",
     "Receive a fictitious degree completion attestation (mdoc). Hub demo representation; not a provider-defined mdoc Rulebook."),
))

# Append the JPEG 2000 variant of HAIP #14; preserve every existing test number.
_eileen_scenario = copy.deepcopy(next(
    scenario for scenario in ISSUERS
    if scenario.get("selection_id") == "haip-pid-issuer-mdoc-single:offer"
))
_eileen_scenario.update(
    name="EU PID mdoc — Eileen Collins · JPEG 2000 · Single credential",
    selection_id="haip-pid-issuer-mdoc-single:eileen-collins-jp2",
    description=(
        "Variant of HAIP #14 · Pre-Authorized Code · Transaction code 123456 · "
        "Eileen Collins portrait in JPEG 2000 (JP2). Public NASA biography; "
        "fictitious test credential, not an official PID or NASA document."
    ),
)
_eileen_scenario["credentials"][0]["claims"] = {
    "portrait": base64.b64encode(
        (Path(__file__).resolve().parent / "sandbox_data/portraits/eileen-collins.jp2").read_bytes()
    ).decode("ascii"),
    "family_name": "Collins",
    "given_name": "Eileen Marie",
    "birthdate": "1956-11-19",
    "place_of_birth": {"country": "US", "region": "New York", "locality": "Elmira"},
    "nationalities": ["US"],
    "sex": 2,
    "date_of_issuance": "2026-12-11",
    "date_of_expiry": "2035-01-01",
    "issuing_authority": "Web3 Digital Wallet Sandbox (TEST)",
    "issuing_country": "FR",
    "issuing_jurisdiction": "FR",
    "document_number": "PID-TEST-EILEEN-JP2-0001",
}
ISSUERS += (_eileen_scenario,)
del _eileen_scenario

# HAIP #20: append without renumbering existing scenarios. No source/email verification.
BCDIPLOMA_ENROLLMENT_DEMO_CLAIMS = {
    "family_name": "Martin",
    "given_name": "Camille",
    "programme_title": "Licence Informatique — démonstration",
    "academic_year": "2026-2027",
    "institution_name": "Université de Lille (inscription fictive)",
}
ISSUERS += ({
    "name": "BCDiploma · Certificate of enrolment · Université de Lille",
    "selection_id": "haip-bcdiploma-issuer:enrollment-pre-authorized",
    "profile": "haip",
    "slug": "haip-bcdiploma-issuer",
    "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
    "initiation_mode": "issuer_initiated",
    "description": (
        "Receive a fictitious certificate of enrolment (SD-JWT) with the supplied "
        "Université de Lille card. External VCT hosted by BCDiploma. "
        "Test only: no enrolment, email, diploma or PID verification. Transaction code 123456."
    ),
    "credentials": [{
        "credential_configuration_id": "attestation_inscription_sd_jwt",
        "claims": copy.deepcopy(BCDIPLOMA_ENROLLMENT_DEMO_CLAIMS),
    }],
},)

# Core #16: reuse Wallet Companion; Pre-Authorized Code without transaction code.
ISSUERS += ({
    "name": "Santa Claus Assistant",
    "selection_id": "wallet-companion-issuer:santa-claus-assistant-pre-authorized",
    "profile": "core",
    "slug": "wallet-companion-issuer",
    "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
    "initiation_mode": "issuer_initiated",
    "tx_code": None,
    "description": (
        "Receive a Santa Claus Assistant keepsake (SD-JWT) from the Wallet Companion Issuer. "
        "Pre-Authorized Code without a transaction code. "
        "Fictitious test names: Alex Example. Keep this page open."
    ),
    "credentials": [{
        "credential_configuration_id": "santa_claus_assistant_sd_jwt",
        "claims": {"family_name": "Example", "given_name": "Alex"},
    }],
},)

ISSUER_PROFILE_COLUMNS = (
    ("core", "Default (CORE)"),
    ("haip", "EUDIW light (HAIP)"),
    ("eudi_wallet", "ETSI (EUDI Wallet)"),
    ("diip_v5", "DIIP v5"),
)
ISSUER_PROFILES = frozenset(profile for profile, _label in ISSUER_PROFILE_COLUMNS)

PRE_AUTHORIZED_CODE_GRANT = "urn:ietf:params:oauth:grant-type:pre-authorized_code"
SUPPORTED_ISSUER_GRANTS = frozenset({PRE_AUTHORIZED_CODE_GRANT, "authorization_code"})
TRANSACTION_CODE = "123456"
MAX_ISSUER_SCENARIOS = 50
DISPLAY_COLOR_PATTERN = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")


def _validated_issuers(
    issuers: tuple[dict[str, Any], ...],
) -> tuple[dict[str, Any], ...]:
    if not issuers:
        raise RuntimeError("Configure at least one Issuer")
    if len(issuers) > MAX_ISSUER_SCENARIOS:
        raise RuntimeError(
            f"At most {MAX_ISSUER_SCENARIOS} Issuer scenarios can be "
            "configured per target"
        )

    required_fields = ("name", "slug")
    normalized = []
    seen_selection_ids = set()
    for position, raw_issuer in enumerate(issuers, start=1):
        issuer = {
            field: str(raw_issuer.get(field, "")).strip() for field in required_fields
        }
        missing = sorted(field for field, value in issuer.items() if not value)
        if missing:
            raise RuntimeError(f"Issuer #{position} is missing: {', '.join(missing)}")
        issuer["grant_type"] = str(
            raw_issuer.get("grant_type") or PRE_AUTHORIZED_CODE_GRANT
        ).strip()
        if issuer["grant_type"] not in SUPPORTED_ISSUER_GRANTS:
            raise RuntimeError(
                f"Issuer {issuer['slug']!r} has unsupported grant_type "
                f"{issuer['grant_type']!r}"
            )
        issuer["profile"] = str(raw_issuer.get("profile") or "core").strip().lower()
        issuer["tx_code"] = None
        if issuer["grant_type"] == PRE_AUTHORIZED_CODE_GRANT:
            tx_code = copy.deepcopy(raw_issuer.get("tx_code", {
                "value": TRANSACTION_CODE,
                "input_mode": "numeric",
                "description": "Enter the code displayed by the issuer test application",
            }))
            if tx_code is not None:
                if not isinstance(tx_code, Mapping) or not isinstance(tx_code.get("value"), str) or not tx_code["value"]:
                    raise RuntimeError("Scenario tx_code requires a non-empty string value")
                issuer["tx_code"] = dict(tx_code)
        elif raw_issuer.get("tx_code") is not None:
            raise RuntimeError("Authorization Code scenarios cannot configure tx_code")
        issuer["disabled_reason"] = str(raw_issuer.get("disabled_reason") or "").strip()
        if issuer["profile"] not in ISSUER_PROFILES:
            supported = ", ".join(profile for profile, _label in ISSUER_PROFILE_COLUMNS)
            raise RuntimeError(
                f"Issuer {issuer['slug']!r} has unsupported profile "
                f"{issuer['profile']!r}; expected one of: {supported}"
            )
        issuer["initiation_mode"] = str(
            raw_issuer.get("initiation_mode", "issuer_initiated")
        )
        if issuer["initiation_mode"] not in {"issuer_initiated", "wallet_initiated"}:
            raise RuntimeError("Invalid scenario initiation mode")
        api_initiation_mode = raw_issuer.get("api_initiation_mode")
        if api_initiation_mode is not None:
            if api_initiation_mode != issuer["initiation_mode"]:
                raise RuntimeError("API initiation mode must match the scenario start")
            issuer["api_initiation_mode"] = api_initiation_mode
        if (
            issuer["initiation_mode"] == "wallet_initiated"
            and issuer["grant_type"] != "authorization_code"
        ):
            raise RuntimeError("Wallet-initiated scenarios require Authorization Code")
        authorization = raw_issuer.get("authorization")
        authorization_mode = None
        if issuer["grant_type"] == "authorization_code":
            if not isinstance(authorization, Mapping):
                raise RuntimeError(
                    f"Issuer {issuer['slug']!r} Authorization Code scenario "
                    "requires an authorization object"
                )
            authorization_mode = str(authorization.get("mode") or "").strip()
            if authorization_mode == "test_direct":
                if set(authorization) != {"mode"}:
                    raise RuntimeError("Unsupported sandbox authorization properties")
                issuer["authorization"] = dict(authorization)
            elif authorization_mode == "test_consent":
                if dict(authorization) != {"mode": "test_consent"}:
                    raise RuntimeError(
                        f"Issuer {issuer['slug']!r} test_consent scenario contains "
                        "unsupported authorization properties"
                    )
                issuer["authorization"] = {"mode": "test_consent"}
            elif authorization_mode == "openid4vp":
                allowed = {
                    "mode",
                    "verifier",
                    "presentation_configuration_id",
                }
                if set(authorization) != allowed:
                    raise RuntimeError(
                        f"Issuer {issuer['slug']!r} openid4vp scenario requires "
                        "mode, verifier and presentation_configuration_id"
                    )
                verifier = str(authorization.get("verifier") or "").strip()
                configuration_id = str(
                    authorization.get("presentation_configuration_id") or ""
                ).strip()
                if not verifier or not configuration_id:
                    raise RuntimeError(
                        f"Issuer {issuer['slug']!r} openid4vp scenario has an "
                        "empty Verifier selection"
                    )
                if issuer["profile"] not in {"core", "haip"} and not issuer.get(
                    "disabled_reason"
                ):
                    raise RuntimeError(
                        "The sandbox openid4vp issuance scenario is currently "
                        "limited to profiles core and haip"
                    )
                issuer["authorization"] = {
                    "mode": "openid4vp",
                    "verifier": verifier,
                    "presentation_configuration_id": configuration_id,
                }
            else:
                raise RuntimeError(
                    f"Issuer {issuer['slug']!r} Authorization Code scenario "
                    "requires authorization.mode=test_consent or openid4vp"
                )
        elif authorization is not None:
            raise RuntimeError(
                f"Issuer {issuer['slug']!r} cannot configure authorization "
                "with the Pre-Authorized Code grant"
            )
        else:
            issuer["authorization"] = None
        credentials = _validated_scenario_credentials(
            raw_issuer,
            issuer["slug"],
            allow_repeated_configurations=(
                issuer["grant_type"] == PRE_AUTHORIZED_CODE_GRANT
            ),
            authorization_mode=authorization_mode,
        )
        issuer["application_finalization"] = _validated_application_finalization(
            raw_issuer,
            issuer["slug"],
            credentials,
            authorization_mode=authorization_mode,
        )
        issuer["employee_from_pid"] = raw_issuer.get("employee_from_pid", False)
        if type(issuer["employee_from_pid"]) is not bool:
            raise RuntimeError("employee_from_pid must be a boolean")
        if issuer["employee_from_pid"] and (
            issuer["profile"] != "haip" or authorization_mode != "openid4vp"
            or issuer["initiation_mode"] != "issuer_initiated"
            or [item["credential_configuration_id"] for item in credentials] != ["employee_mdoc"]
            or issuer["authorization"].get("verifier") != "haip-verifier-2"
            or issuer["authorization"].get("presentation_configuration_id") != "pid-mdoc"
        ):
            raise RuntimeError("Employee-after-PID requires the configured HAIP PID mdoc presentation and one Employee mdoc")
        explicit_selection_id = str(raw_issuer.get("selection_id") or "").strip()
        issuer["selection_id"] = explicit_selection_id or issuer["slug"]
        if not explicit_selection_id and issuer["selection_id"] in seen_selection_ids:
            configuration_suffix = "+".join(
                credential["credential_configuration_id"] for credential in credentials
            )
            issuer["selection_id"] = f"{issuer['slug']}:{configuration_suffix}"
        if issuer["selection_id"] in seen_selection_ids:
            raise RuntimeError(
                f"Issuer selection {issuer['selection_id']!r} is configured more than once"
            )
        seen_selection_ids.add(issuer["selection_id"])
        issuer["description"] = str(raw_issuer.get("description", "")).strip()
        issuer["credentials"] = credentials
        delay = raw_issuer.get("deferred_delay_seconds")
        if delay is not None:
            if delay != 30 or issuer["grant_type"] != PRE_AUTHORIZED_CODE_GRANT:
                raise RuntimeError("Deferred sandbox scenarios require Pre-Authorized Code and a 30 second delay")
            issuer["deferred_delay_seconds"] = delay
        normalized.append(issuer)

    return tuple(normalized)


def _validated_scenario_credentials(
    raw_issuer: Mapping[str, Any],
    issuer_slug: str,
    *,
    allow_repeated_configurations: bool,
    authorization_mode: str | None,
) -> list[dict[str, Any]]:
    uses_credentials_array = "credentials" in raw_issuer
    if uses_credentials_array:
        raw_credentials = raw_issuer.get("credentials")
        if not isinstance(raw_credentials, (list, tuple)) or not raw_credentials:
            raise RuntimeError(
                f"Issuer {issuer_slug!r} must define a non-empty credentials array"
            )
    else:
        raw_credentials = [
            {
                "credential_configuration_id": raw_issuer.get(
                    "credential_configuration_id"
                ),
                "claims": raw_issuer.get("claims"),
            }
        ]

    credentials = []
    seen_configuration_ids = set()
    for position, raw_credential in enumerate(raw_credentials, start=1):
        if not isinstance(raw_credential, Mapping):
            raise RuntimeError(
                f"Issuer {issuer_slug!r} credential #{position} must be an object"
            )
        configuration_id = str(
            raw_credential.get("credential_configuration_id") or ""
        ).strip()
        if not configuration_id:
            raise RuntimeError(
                f"Issuer {issuer_slug!r} credential #{position} is missing "
                "credential_configuration_id"
            )
        if (
            configuration_id in seen_configuration_ids
            and not allow_repeated_configurations
        ):
            raise RuntimeError(
                f"Issuer {issuer_slug!r} credential configuration "
                f"{configuration_id!r} is configured more than once in an "
                "Authorization Code scenario"
            )
        if authorization_mode == "openid4vp":
            if "claims" in raw_credential:
                raise RuntimeError(
                    f"Issuer {issuer_slug!r} openid4vp scenario must not define "
                    f"initial claims for {configuration_id!r}"
                )
            seen_configuration_ids.add(configuration_id)
            credentials.append({"credential_configuration_id": configuration_id})
            continue
        claims = raw_credential.get("claims")
        if not isinstance(claims, dict) or not claims:
            if not uses_credentials_array:
                raise RuntimeError(
                    f"Issuer {issuer_slug!r} must define non-empty fixed claims"
                )
            raise RuntimeError(
                f"Issuer {issuer_slug!r} must define non-empty fixed claims "
                f"for {configuration_id!r}"
            )
        seen_configuration_ids.add(configuration_id)
        credentials.append(
            {
                "credential_configuration_id": configuration_id,
                "claims": copy.deepcopy(claims),
            }
        )
    return credentials


def _validated_application_finalization(
    raw_issuer: Mapping[str, Any],
    issuer_slug: str,
    credentials: list[dict[str, Any]],
    *,
    authorization_mode: str | None,
) -> dict[str, list[dict[str, Any]]] | None:
    raw_finalization = raw_issuer.get("application_finalization")
    if authorization_mode != "openid4vp":
        if raw_finalization is not None:
            raise RuntimeError(
                f"Issuer {issuer_slug!r} can only define application_finalization "
                "with authorization.mode=openid4vp"
            )
        return None
    if not isinstance(raw_finalization, Mapping) or set(raw_finalization) != {
        "credentials"
    }:
        raise RuntimeError(
            f"Issuer {issuer_slug!r} openid4vp scenario requires an "
            "application_finalization.credentials array"
        )
    raw_datasets = raw_finalization.get("credentials")
    if not isinstance(raw_datasets, (list, tuple)) or not raw_datasets:
        raise RuntimeError(
            f"Issuer {issuer_slug!r} application_finalization.credentials "
            "must be a non-empty array"
        )

    expected_ids = {
        credential["credential_configuration_id"] for credential in credentials
    }
    datasets = []
    seen_ids = set()
    for position, raw_dataset in enumerate(raw_datasets, start=1):
        if not isinstance(raw_dataset, Mapping):
            raise RuntimeError(
                f"Issuer {issuer_slug!r} finalization credential #{position} "
                "must be an object"
            )
        if set(raw_dataset) != {"credential_configuration_id", "claims"}:
            raise RuntimeError(
                f"Issuer {issuer_slug!r} finalization credential #{position} "
                "requires only credential_configuration_id and claims"
            )
        configuration_id = str(
            raw_dataset.get("credential_configuration_id") or ""
        ).strip()
        claims = raw_dataset.get("claims")
        if configuration_id not in expected_ids or configuration_id in seen_ids:
            raise RuntimeError(
                f"Issuer {issuer_slug!r} finalization does not match its "
                "initial credential configurations"
            )
        if not isinstance(claims, dict) or not claims:
            raise RuntimeError(
                f"Issuer {issuer_slug!r} finalization claims must be non-empty "
                f"for {configuration_id!r}"
            )
        seen_ids.add(configuration_id)
        datasets.append(
            {
                "credential_configuration_id": configuration_id,
                "claims": copy.deepcopy(claims),
            }
        )
    if seen_ids != expected_ids:
        raise RuntimeError(
            f"Issuer {issuer_slug!r} finalization must provide every initial "
            "credential configuration"
        )
    return {"credentials": datasets}


def _issuance_creation_credentials(issuer: Mapping[str, Any]) -> list[dict]:
    credentials = []
    for configured in issuer["credentials"]:
        item = {
            "credential_configuration_id": configured["credential_configuration_id"]
        }
        if "claims" in configured and not (
            issuer["initiation_mode"] == "wallet_initiated"
            and issuer["authorization"]["mode"] in {"test_direct", "test_consent"}
        ):
            item["claims"] = copy.deepcopy(configured["claims"])
        credentials.append(item)
    return credentials


def _verified_employee_identity(issuer, issuance):
    """Accept the Hub's checks, as in API.md; never redo credential cryptography."""
    authorization = issuance.get("authorization", {})
    expected = issuer["authorization"]
    # Issuer-initiated polling omits issuer. Session attribution is checked
    # against the signed scenario context by issuance_status below.
    if ("issuer" in issuance and issuance["issuer"] != issuer["slug"]) or any(
        authorization.get(key) != expected[key]
        for key in ("mode", "verifier", "presentation_configuration_id")
    ):
        raise RuntimeError("Hub polling response does not match the Employee-after-PID scenario")
    presentation = authorization.get("presentation", {})
    summary = presentation.get("verification", {})
    if (not isinstance(presentation.get("presentation_id"), str) or not presentation["presentation_id"]
            or not isinstance(summary, Mapping) or summary.get("dcql") != "valid"
            or summary.get("holder_binding") != "valid" or summary.get("warnings")):
        return None
    groups = presentation.get("credentials", {})
    # Existing pid-mdoc snapshots use either the catalogue id or the AWS id.
    # Require exactly one group so no ambiguous PID can supply the badge names.
    if not isinstance(groups, Mapping) or len(groups) != 1:
        return None
    group = next(iter(groups))
    if group not in {"pid", "pid_mdoc"}:
        return None
    credentials = groups[group]
    if not isinstance(credentials, list) or len(credentials) != 1 or not isinstance(credentials[0], Mapping):
        return None
    credential = credentials[0]
    checks = credential.get("verification", {})
    if (credential.get("format") != "mso_mdoc" or credential.get("doctype") != "eu.europa.ec.eudi.pid.1"
            or not isinstance(checks, Mapping) or checks.get("issuer_signature") != "valid"
            or checks.get("holder_binding") != "valid" or checks.get("issuer_trust") != "x509_trust_anchor"
            or checks.get("warnings")):
        return None
    claims = credential.get("claims", {})
    claims = claims.get("eu.europa.ec.eudi.pid.1") if isinstance(claims, Mapping) else None
    if not isinstance(claims, Mapping) or any(
        not isinstance(claims.get(key), str) or not claims[key].strip()
        for key in ("given_name", "family_name")
    ):
        return None
    return {key: claims[key] for key in ("given_name", "family_name")}


def _application_finalization_payload(
    issuer: Mapping[str, Any], issuance: Mapping[str, Any]
) -> dict | None:
    if issuance.get("status") not in {None, "pending"}:
        return None
    expires_at = issuance.get("expires_at")
    if isinstance(expires_at, str):
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= datetime.now(timezone.utc):
            return None
    authorization = issuance.get("authorization")
    if not isinstance(authorization, Mapping):
        return None
    if authorization.get("status") != "awaiting_application":
        return None
    presentation = authorization.get("presentation")
    direct = authorization.get("mode") in {"test_direct", "test_consent"}
    if not direct and (
        not isinstance(presentation, Mapping)
        or presentation.get("status") != "completed"
    ):
        return None
    presented_credentials = (
        presentation.get("credentials") if isinstance(presentation, Mapping) else {}
    )
    if not direct and (
        not isinstance(presented_credentials, Mapping) or not presented_credentials
    ):
        return {"outcome": "rejected"} if issuer.get("employee_from_pid") else None

    identity = None
    if issuer.get("employee_from_pid"):
        identity = _verified_employee_identity(issuer, issuance)
        if identity is None:
            return {"outcome": "rejected"}

    items = issuance.get("credentials")
    if not isinstance(items, list):
        raise RuntimeError("Hub polling response is missing credential items")
    if issuer.get("employee_from_pid") and (
        len(items) != 1 or not isinstance(items[0], Mapping)
        or items[0].get("credential_configuration_id") != "employee_mdoc"
        or type(items[0].get("item_id")) is not int or items[0]["item_id"] < 1
    ):
        raise RuntimeError("Hub polling response does not match the Employee item")
    items_by_configuration = {
        item.get("credential_configuration_id"): item
        for item in items
        if isinstance(item, Mapping)
    }
    datasets = []
    for configured in (
        issuer["credentials"]
        if direct
        else issuer["application_finalization"]["credentials"]
    ):
        configuration_id = configured["credential_configuration_id"]
        item = items_by_configuration.get(configuration_id)
        if not isinstance(item, Mapping) or not isinstance(item.get("item_id"), int):
            raise RuntimeError(
                "Hub polling response is missing the item for " + configuration_id
            )
        datasets.append(
            {
                "item_id": item["item_id"],
                "claims": {**copy.deepcopy(configured["claims"]), **(identity or {})},
            }
        )
    return {"outcome": "ready", "credentials": datasets}


ISSUERS = _validated_issuers(ISSUERS)


def _issuer_columns_with_displays(
    settings: SandboxSettings,
    issuers: tuple[dict[str, Any], ...],
    accept_languages: Any,
) -> tuple[dict[str, Any], ...]:
    metadata_by_slug: dict[str, dict[str, Any] | None] = {}
    menu_issuers = []
    profile_numbers = {}
    for issuer in issuers:
        profile = issuer["profile"]
        profile_numbers[profile] = profile_numbers.get(profile, 0) + 1
        if issuer["profile"] == "ebsi_v4" or issuer["slug"] in {"diip-pid-issuer", "diip-qes-attestation"}:
            continue
        slug = issuer["slug"]
        if slug not in metadata_by_slug:
            issuer_identifier = hub_url(settings, "/issuer/" + quote(slug, safe=""))
            metadata_url = well_known_url(issuer_identifier, "openid-credential-issuer")
            try:
                metadata_by_slug[slug] = fetch_public_json(settings, metadata_url)
            except (requests.RequestException, RuntimeError, TypeError, ValueError):
                metadata_by_slug[slug] = None

        menu_issuer = copy.deepcopy(issuer)
        menu_issuer["test_number"] = issuer.get("test_number", profile_numbers[profile])
        for credential in menu_issuer["credentials"]:
            credential["credential_display"] = _credential_display_from_metadata(
                metadata_by_slug[slug],
                credential["credential_configuration_id"],
                accept_languages,
            )
        menu_issuers.append(menu_issuer)

    columns = []
    for profile, label in ISSUER_PROFILE_COLUMNS:
        if profile == "ebsi_v4":
            continue
        profile_issuers = []
        for issuer in menu_issuers:
            if issuer["profile"] != profile:
                continue
            profile_issuers.append(issuer)
        columns.append(
            {
                "profile": profile,
                "label": label,
                "issuers": tuple(profile_issuers),
            }
        )
    return tuple(columns)


def _credential_display_from_metadata(
    metadata: Mapping[str, Any] | None,
    credential_configuration_id: str,
    accept_languages: Any,
) -> dict[str, str] | None:
    if not isinstance(metadata, Mapping):
        return None
    configurations = metadata.get("credential_configurations_supported")
    if not isinstance(configurations, Mapping):
        return None
    configuration = configurations.get(credential_configuration_id)
    if not isinstance(configuration, Mapping):
        return None
    credential_metadata = configuration.get("credential_metadata")
    if not isinstance(credential_metadata, Mapping):
        return None
    raw_displays = credential_metadata.get("display")
    if not isinstance(raw_displays, list):
        return None

    displays = [entry for entry in raw_displays if isinstance(entry, Mapping)]
    if not displays:
        return None
    localized = {
        locale: entry
        for entry in displays
        if isinstance((locale := entry.get("locale")), str) and locale.strip()
    }
    best_locale = accept_languages.best_match(tuple(localized)) if localized else None
    display = (
        localized.get(best_locale)
        or next((entry for entry in displays if not entry.get("locale")), None)
        or displays[0]
    )
    name = display.get("name")
    if not isinstance(name, str) or not name.strip():
        return None

    result = {"name": name.strip()}
    description = display.get("description")
    if isinstance(description, str) and description.strip():
        result["description"] = description.strip()
    logo = display.get("logo")
    if isinstance(logo, Mapping):
        logo_uri = _safe_display_image_uri(logo.get("uri"))
        if logo_uri:
            alt_text = logo.get("alt_text")
            result["logo_uri"] = logo_uri
            result["logo_alt_text"] = (
                alt_text.strip()
                if isinstance(alt_text, str) and alt_text.strip()
                else f"{result['name']} logo"
            )
    background_image = display.get("background_image")
    if isinstance(background_image, Mapping):
        image_uri = _safe_display_image_uri(background_image.get("uri"))
        if image_uri:
            result["background_image_uri"] = image_uri

    background_color = _safe_display_color(display.get("background_color"))
    text_color = _safe_display_color(display.get("text_color"))
    result["background_color"] = background_color or "#F3F4F6"
    result["text_color"] = text_color or (
        "#FFFFFF" if result.get("background_image_uri") else "#111827"
    )
    return result


def _safe_display_image_uri(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    uri = value.strip()
    parsed = urlsplit(uri)
    if parsed.scheme in {"http", "https"}:
        if parsed.netloc and parsed.username is None and parsed.password is None:
            return uri
        return None
    if parsed.scheme == "data" and uri.lower().startswith("data:image/"):
        return uri
    return None


def _safe_display_color(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    color = value.strip()
    return color if DISPLAY_COLOR_PATTERN.fullmatch(color) else None


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

MENU_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>openid4vc-hub Issuer Tests</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    html { overflow-x: hidden; }
    body { width: 100%; overflow-x: hidden; font-family: system-ui, sans-serif; max-width: 1180px; margin: 40px auto; padding: 0 20px; }
    .sandbox-nav { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 34px; }
    .sandbox-brand { display: flex; align-items: center; gap: 10px; color: inherit; font-weight: 750; text-decoration: none; }
    .sandbox-logo { display: block; width: 40px; height: 40px; object-fit: contain; }
    .sandbox-links { display: flex; align-items: center; gap: 16px; }
    .sandbox-links a { color: #355363; font-weight: 650; text-decoration: none; }
    .sandbox-links a:hover { text-decoration: underline; }
    h1 { margin-bottom: 6px; overflow-wrap: anywhere; }
    .muted { color: #666; overflow-wrap: anywhere; }
    .profile-tabs { display: flex; gap: 6px; max-width: 100%; margin-top: 26px; overflow-x: auto; border-bottom: 1px solid #ccc; }
    .profile-tab { flex: 0 0 auto; border: 1px solid transparent; border-bottom: 0; border-radius: 10px 10px 0 0; padding: 12px 18px; background: transparent; color: #555; font: inherit; font-weight: 700; cursor: pointer; }
    .profile-tab:hover { background: #f4f4f4; color: #111; }
    .profile-tab:focus-visible { outline: 3px solid #75a7d7; outline-offset: -3px; }
    .profile-tab.is-active { border-color: #ccc; background: #fafafa; color: #111; }
    .profile-count { display: inline-block; min-width: 20px; margin-left: 7px; border-radius: 999px; padding: 1px 6px; background: #e7e7e7; font-size: 12px; text-align: center; }
    .profile-panels, .profile-panel, .issuer-list { width: 100%; max-width: 100%; min-width: 0; }
    .profile-panel { border: 1px solid #ccc; border-top: 0; border-radius: 0 0 14px 14px; padding: 24px; background: #fafafa; }
    .profile-panel[hidden] { display: none; }
    .profile-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; min-width: 0; margin-bottom: 18px; }
    .profile-heading h2 { margin: 0; font-size: 23px; }
    .issuer-list { display: grid; gap: 14px; }
    .issuer { display: grid; grid-template-columns: minmax(240px, 320px) minmax(0, 1fr); gap: 24px; align-items: start; width: 100%; max-width: 100%; min-width: 0; border: 1px solid #ddd; border-radius: 12px; padding: 20px; background: #fff; }
    .issuer > * { min-width: 0; }
    .issuer:hover { border-color: #777; }
    .test-title { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
    .issuer .test-title strong { display: block; min-width: 0; margin: 0; font-size: 19px; }
    .test-number { flex: 0 0 auto; border-radius: 999px; padding: 3px 9px; background: #dceef7; color: #164e68; font-size: 13px; font-weight: 800; line-height: 1.4; }
    .issuer button { margin-top: 14px; padding: 10px 16px; font-size: 16px; cursor: pointer; }
    .credential-previews { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; width: 100%; max-width: 100%; min-width: 0; }
    .credential-preview { position: relative; isolation: isolate; width: 100%; max-width: 100%; min-width: 0; aspect-ratio: 1.586; border-radius: 12px; overflow: hidden; background: var(--credential-background); color: var(--credential-text); box-shadow: 0 8px 20px rgba(15, 23, 42, .14); }
    .credential-background { position: absolute; inset: 0; z-index: -2; display: block; width: 100%; height: 100%; object-fit: cover; }
    .credential-preview.image::after { content: ""; position: absolute; inset: 0; z-index: -1; background: linear-gradient(180deg, rgba(9, 17, 32, .08) 20%, rgba(9, 17, 32, .62) 100%); }
    .credential-preview-content { position: relative; width: 100%; height: 100%; padding: 14px; text-shadow: 0 1px 5px rgba(0, 0, 0, .55); }
    .credential-preview.colors .credential-preview-content { text-shadow: none; }
    .credential-identity { display: flex; align-items: flex-start; gap: 10px; min-width: 0; }
    .credential-logo { flex: 0 1 auto; display: block; width: auto; height: auto; max-width: 34%; max-height: 44px; object-fit: contain; filter: drop-shadow(0 2px 4px rgba(0, 0, 0, .2)); }
    .credential-name { min-width: 0; padding-top: 1px; font-size: clamp(13px, 1.35vw, 18px); font-weight: 750; line-height: 1.2; overflow-wrap: anywhere; }
    .credential-description { position: absolute; top: 50%; right: 14px; left: 14px; display: block; font-size: clamp(11px, 1vw, 14px); line-height: 1.3; opacity: .94; transform: translateY(-50%); overflow-wrap: anywhere; }
    .empty { color: #777; margin: 0; }
    .error { background: #fff1f1; border: 1px solid #e5a5a5; padding: 12px; border-radius: 8px; white-space: pre-wrap; margin-top: 20px; }
    code, .issuer-details { overflow-wrap: anywhere; }
    @media (max-width: 700px) {
      body { margin-top: 24px; }
      .sandbox-nav { align-items: flex-start; flex-direction: column; }
      .profile-panel { padding: 16px; }
      .issuer { grid-template-columns: 1fr; }
      .credential-previews { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header class="sandbox-nav">
    <a class="sandbox-brand" href="{{ home_url }}"><img class="sandbox-logo" src="{{ url_for('static', filename='img/talao-icon.png') }}" alt=""><span>Web3 Digital Wallet</span></a>
    <nav class="sandbox-links" aria-label="Sandbox navigation"><a href="{{ home_url }}">← Home</a><a href="https://www.talao.io/" target="_blank" rel="noopener noreferrer">Talao ↗</a></nav>
  </header>
  <h1>{% if single_test %}Issuer test{% else %}Select an Issuer{% endif %}</h1>
  {% if single_test %}<p><a href="{{ url_for('.index') }}">All Issuer tests</a></p>{% endif %}
  <div class="muted">Target: <strong>{{ target }}</strong> — Hub API: <code>{{ hub_api_base_url }}</code></div>

  {% if error %}
    <div class="error">{{ error }}</div>
  {% endif %}

  <div class="profile-tabs" role="tablist" aria-label="Issuer profiles">
    {% for column in issuer_columns %}
      <button class="profile-tab{% if loop.first %} is-active{% endif %}" id="issuer-tab-{{ column.profile }}" type="button" role="tab" aria-selected="{{ 'true' if loop.first else 'false' }}" aria-controls="issuer-panel-{{ column.profile }}" tabindex="{{ '0' if loop.first else '-1' }}" data-tab-target="issuer-panel-{{ column.profile }}">
        {{ column.label }}<span class="profile-count">{{ column.issuers|length }}</span>
      </button>
    {% endfor %}
  </div>
  <div class="profile-panels">
    {% for column in issuer_columns %}
      <section class="profile-panel" id="issuer-panel-{{ column.profile }}" role="tabpanel" aria-labelledby="issuer-tab-{{ column.profile }}" data-profile="{{ column.profile }}"{% if not loop.first %} hidden{% endif %}>
        <div class="profile-heading"><h2>{{ column.label }}</h2><span class="muted">{{ column.issuers|length }} scenario{% if column.issuers|length != 1 %}s{% endif %}</span></div>
        <div class="issuer-list">
          {% for issuer in column.issuers %}
            <form class="issuer" method="post" action="{{ url_for('.start_issuance') }}">
              <input type="hidden" name="issuer" value="{{ issuer.selection_id }}">
              <div class="credential-previews">
                {% for credential in issuer.credentials %}
                  {% if credential.credential_display %}
                    <div class="credential-preview {{ 'image' if credential.credential_display.background_image_uri else 'colors' }}" style="--credential-background: {{ credential.credential_display.background_color }}; --credential-text: {{ credential.credential_display.text_color }};">
                      {% if credential.credential_display.background_image_uri %}<img class="credential-background" src="{{ credential.credential_display.background_image_uri }}" alt="" loading="lazy" referrerpolicy="no-referrer">{% endif %}
                      <div class="credential-preview-content">
                        <div class="credential-identity">
                          {% if credential.credential_display.logo_uri %}<img class="credential-logo" src="{{ credential.credential_display.logo_uri }}" alt="{{ credential.credential_display.logo_alt_text }}" loading="lazy" referrerpolicy="no-referrer">{% endif %}
                          <span class="credential-name">{{ credential.credential_display.name }}</span>
                        </div>
                        {% if credential.credential_display.description %}<span class="credential-description">{{ credential.credential_display.description }}</span>{% endif %}
                      </div>
                    </div>
                  {% endif %}
                {% endfor %}
              </div>
              <div class="issuer-details">
                <div class="test-title">
                  <a class="test-number" href="{{ url_for('.test_detail', profile=column.profile, test_number=issuer.get("test_number", loop.index)) }}" data-test-number="{{ issuer.get("test_number", loop.index) }}" aria-label="Test number {{ issuer.get("test_number", loop.index) }}">#{{ issuer.get("test_number", loop.index) }}</a>
                  <strong>{{ issuer.name }}</strong>
                </div>
                Issuer: <code>{{ issuer.slug }}</code><br>
                {% if issuer.description %}Description: {{ issuer.description }}<br>{% endif %}
                Flow: <code>{{ issuer.grant_type }}</code><br>
                {% if issuer.tx_code %}
                  Transaction code: <strong class="transaction-code">{{ issuer.tx_code.value }}</strong><br>
                  <span class="muted">Enter this code when your wallet asks for it.</span><br>
                {% endif %}
                Credentials:
                {% for credential in issuer.credentials %}
                  <code>{{ credential.credential_configuration_id }}</code>{% if not loop.last %}, {% endif %}
                {% endfor %}<br>
                {% if smartphone %}<input type="hidden" name="open_wallet" value="1">{% endif %}
                {% if issuer.disabled_reason %}<p class="empty">{{ issuer.disabled_reason }}</p>{% endif %}
                <button type="submit" {% if issuer.disabled_reason %}disabled{% endif %}>{% if issuer.initiation_mode == "wallet_initiated" %}Prepare test and show Issuer URL{% elif smartphone %}Open in your wallet{% else %}Generate QR Code{% endif %}</button>
              </div>
            </form>
          {% else %}
            <p class="empty">No Issuer configured yet.</p>
          {% endfor %}
        </div>
      </section>
    {% endfor %}
  </div>
  <script>
    (() => {
      const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
      const activate = (tab, updateHash = true) => {
        tabs.forEach((candidate) => {
          const active = candidate === tab;
          candidate.classList.toggle('is-active', active);
          candidate.setAttribute('aria-selected', active ? 'true' : 'false');
          candidate.tabIndex = active ? 0 : -1;
          document.getElementById(candidate.dataset.tabTarget).hidden = !active;
        });
        if (updateHash) history.replaceState(null, '', '#profile-' + tab.id.replace('issuer-tab-', ''));
      };
      tabs.forEach((tab, index) => {
        tab.addEventListener('click', () => activate(tab));
        tab.addEventListener('keydown', (event) => {
          let next = null;
          if (event.key === 'ArrowRight') next = tabs[(index + 1) % tabs.length];
          if (event.key === 'ArrowLeft') next = tabs[(index - 1 + tabs.length) % tabs.length];
          if (event.key === 'Home') next = tabs[0];
          if (event.key === 'End') next = tabs[tabs.length - 1];
          if (next) { event.preventDefault(); activate(next); next.focus(); }
        });
      });
      const requestedProfile = location.hash.replace('#profile-', '');
      const requestedTab = document.getElementById('issuer-tab-' + requestedProfile);
      if (requestedTab) activate(requestedTab, false);
    })();
  </script>
</body>
</html>
"""


ISSUANCE_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Credential Issuance Test</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    body { font-family: system-ui, sans-serif; max-width: 820px; margin: 32px auto; padding: 0 20px; }
    .sandbox-nav { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 28px; }
    .sandbox-brand { display: flex; align-items: center; gap: 10px; color: inherit; font-weight: 750; text-decoration: none; }
    .sandbox-logo { display: block; width: 40px; height: 40px; object-fit: contain; }
    .sandbox-links { display: flex; align-items: center; gap: 16px; }
    .sandbox-links a { color: #355363; font-weight: 650; text-decoration: none; }
    .sandbox-links a:hover { text-decoration: underline; }
    .card { border: 1px solid #ddd; border-radius: 12px; padding: 22px; margin-top: 20px; }
    .qr { text-align: center; }
    .qr img { width: min(430px, 90vw); height: auto; image-rendering: pixelated; }
    .wallet-button { display: inline-block; padding: 15px 22px; border-radius: 9px; background: #1769aa; color: #fff; font-size: 18px; font-weight: 700; text-decoration: none; }
    .wallet-button:focus, .wallet-button:hover { background: #0f4f82; }
    .status { font-size: 24px; font-weight: 700; }
    .pending { color: #765b00; }
    .success { color: #08752d; }
    .failure { color: #a31616; }
    .muted { color: #666; }
    code { word-break: break-all; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #f6f6f6; padding: 12px; border-radius: 8px; }
    details.protocol-json { margin-top: 14px; }
    .card details summary { cursor: pointer; font: 700 16px/1.4 system-ui, sans-serif; }
    a.button { display:inline-block; margin-top:12px; padding:9px 14px; border:1px solid #aaa; border-radius:7px; text-decoration:none; color:inherit; }
    @media (max-width: 600px) { .sandbox-nav { align-items: flex-start; flex-direction: column; } }
  </style>
</head>
<body>
  <header class="sandbox-nav">
    <a class="sandbox-brand" href="{{ home_url }}"><img class="sandbox-logo" src="{{ url_for('static', filename='img/talao-icon.png') }}" alt=""><span>Web3 Digital Wallet</span></a>
    <nav class="sandbox-links" aria-label="Sandbox navigation"><a href="{{ home_url }}">← Home</a><a href="{{ url_for('.index') }}">Issuer tests</a></nav>
  </header>
  <h1>Credential Issuance Test</h1>

  <div class="card">
    <div id="status" class="status pending">Waiting...</div>
    <div id="message" class="muted">{% if smartphone %}Open the offer in your mobile wallet.{% else %}Scan the QR code with the mobile wallet.{% endif %}</div>
  </div>

  <div id="credential-offer" class="card qr">
    {% if smartphone %}
      <a id="wallet-deep-link" class="wallet-button" href="{{ qr_code_content }}">Open in your wallet</a>
    {% else %}
      <img src="{{ qr_image }}" alt="Credential issuance QR code">
    {% endif %}
  </div>

  <div class="card">
    <strong>Issuance ID</strong>
    <pre>{{ issuance_id }}</pre>

    <strong>Credentials</strong>
    <pre>{% for credential_configuration_id in credential_configuration_ids %}{{ credential_configuration_id }}{% if not loop.last %}
{% endif %}{% endfor %}</pre>

    <strong>Issuer</strong>
    <pre>{{ issuer }}</pre>

    {% if employee_from_pid %}
    <p>Present your PID to receive an Employee Badge. Only the verified given and family names are reused; employment details are fictitious. This test does not establish employment. Keep this page open until issuance completes.</p>
    {% endif %}

    <strong>Flow</strong>
    <pre>{{ grant_type }}</pre>

    {% if transaction_code %}
      <strong>Transaction code</strong>
      <pre>{{ transaction_code }}</pre>
    {% endif %}

    <strong>Session timeout</strong>
    <pre>{{ session_expires_in }} seconds</pre>

    <details id="credential-offer-details">
      <summary>QR code content</summary>
      <pre>{{ qr_code_content }}</pre>
    </details>

    <details class="protocol-json">
      <summary>Credential Offer (JSON)</summary>
      <pre id="credential-offer-json">{{ credential_offer_json }}</pre>
    </details>

    <details class="protocol-json">
      <summary>Credential Issuer Metadata (JSON)</summary>
      <pre id="credential-issuer-metadata-json">{{ credential_issuer_metadata_json }}</pre>
    </details>

    <details class="protocol-json">
      <summary>Authorization Server Metadata (JSON)</summary>
      <pre id="authorization-server-metadata-json">{{ authorization_server_metadata_json }}</pre>
    </details>

    <details open>
      <summary>Latest polling response</summary>
      <pre id="polling-response">Waiting for the first status response.</pre>
    </details>

    <a class="button" href="{{ url_for('.index') }}">New test</a>
  </div>

<script>
{% if auto_open_wallet %}
window.location.href = document.getElementById("wallet-deep-link").href;
{% endif %}
const statusUrl = {{ status_url|tojson }};
const credentialCount = {{ credential_count }};
const consumedOfferStatuses = new Set(["in_progress", "partially_issued", "completed", "failed", "expired"]);
let stopped = false;

function retireCredentialOffer() {
  const credentialOffer = document.getElementById("credential-offer");
  const credentialOfferDetails = document.getElementById("credential-offer-details");
  if (credentialOffer) credentialOffer.remove();
  if (credentialOfferDetails) credentialOfferDetails.remove();
}

function setState(status, payload) {
  const statusEl = document.getElementById("status");
  const messageEl = document.getElementById("message");
  const expiresAt = Date.parse(payload.expires_at || "");

  if (!["completed", "expired", "failed"].includes(status) &&
      Number.isFinite(expiresAt) && Date.now() >= expiresAt) {
    status = "expired";
    payload = {
      ...payload,
      error_description: "The issuance reached expires_at before completion."
    };
  }

  if (consumedOfferStatuses.has(status)) {
    retireCredentialOffer();
  }

  statusEl.textContent = status;

  if (status === "completed") {
    stopped = true;
    statusEl.className = "status success";
    statusEl.textContent = credentialCount === 1
      ? "✓ Credential issued successfully"
      : "✓ " + credentialCount + " credentials issued successfully";
    messageEl.textContent = credentialCount === 1
      ? "The issuance completed successfully."
      : "All credentials were issued successfully.";
  } else if (status === "failed" || status === "expired") {
    stopped = true;
    statusEl.className = "status failure";
    statusEl.textContent = "✗ " + status;
    messageEl.textContent = payload.error_description || "The issuance did not complete.";
  } else if (payload.authorization && payload.authorization.status === "rejected") {
    stopped = true;
    retireCredentialOffer();
    statusEl.className = "status failure";
    statusEl.textContent = "Issuance rejected";
    messageEl.textContent = "The application rejected issuance. No attestation will be issued.";
  } else {
    statusEl.className = "status pending";
    const authorizationStatus = payload.authorization && payload.authorization.status;
    const deferredItem = (payload.credentials || []).find(item => item.deferred_status === "pending" || item.deferred_status === "ready");
    if (authorizationStatus === "presentation_pending") {
      messageEl.textContent = "Waiting for the Wallet presentation...";
    } else if (authorizationStatus === "awaiting_application") {
      messageEl.textContent = "Presentation verified. Preparing the attestation data...";
    } else if (authorizationStatus === "ready_for_authorization" ||
               authorizationStatus === "ready_for_consent") {
      messageEl.textContent = "Attestation data supplied. Returning to the Wallet...";
    } else {
      messageEl.textContent = deferredItem
        ? (deferredItem.deferred_status === "ready" ? "Attestation ready. Waiting for the Wallet to collect it..." : "Preparing the attestation (about 30 seconds)...")
        : status === "in_progress"
        ? "The Wallet accepted the offer. Credential issuance is in progress..."
        : "Waiting for completion...";
    }
  }
}

async function poll() {
  if (stopped) return;

  try {
    const response = await fetch(statusUrl, {
      headers: {"Accept": "application/json"}
    });

    const payload = await response.json();
    document.getElementById("polling-response").textContent =
      JSON.stringify(payload, null, 2);

    if (!response.ok) {
      const statusEl = document.getElementById("status");
      const messageEl = document.getElementById("message");
      statusEl.className = "status failure";
      statusEl.textContent = "Status check failed";
      messageEl.textContent = payload.error_description || payload.error ||
        ("HTTP " + response.status);
      if (response.status < 500) stopped = true;
    } else {
      setState(payload.status || "pending", payload);
    }
  } catch (error) {
    document.getElementById("message").textContent =
      "Status check failed: " + error;
  }

  if (!stopped) {
    window.setTimeout(poll, 1500);
  }
}

poll();
</script>
</body>
</html>
"""


WALLET_INITIATED_HTML = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Wallet-initiated issuance test</title><style>body{font-family:system-ui;margin:3rem auto;padding:0 1rem;max-width:48rem;line-height:1.6}code{overflow-wrap:anywhere}input{box-sizing:border-box;width:100%;padding:1rem}</style></head><body>
<a href="{{ home_url }}">Sandbox home</a><h1>{{ issuer.name }}</h1>
<p>Copy this Issuer URL into the conformance tool. The Wallet starts directly; no Credential Offer is created.</p>
<input aria-label="Issuer URL" readonly value="{{ issuer_url }}">
{% if issuer.authorization.mode == 'openid4vp' %}
<p>Present an existing PID to authorize Proof of Residence issuance. Each Wallet receives an independent session.</p>
<p>The sandbox supplies fictitious PoR data only after successful PID verification. Keep this page open to allow application finalization.</p>
{% else %}<p>{% if issuer.authorization.mode == 'test_consent' %}Manual test consent · fictitious data · click Authorize or Deny on the Hub.{% else %}Automated test authorization · fictitious data · no user authentication or consent.{% endif %}</p>{% endif %}
<p>{% if issuer.authorization.mode in ['test_direct', 'test_consent'] %}Each Wallet receives its own session and a copy of the same fictitious dataset. This Issuer remains available for independent Wallet requests. Only individual issuance sessions expire.{% elif issuer.authorization.mode == 'openid4vp' %}This Issuer remains available for independent Wallet requests. Only individual issuance sessions expire.{% elif reused_session %}An existing session is already waiting for the Wallet. Its original test dataset is preserved.{% else %}The sandbox supplied the test dataset when preparing this session.{% endif %} No worker is needed.</p>
{% if issuer.authorization.mode == 'openid4vp' or issuer.authorization.mode in ['test_direct', 'test_consent'] %}<p>Issuer: <code>{{ issuer.slug }}</code> · permanent direct-start configuration</p>{% else %}<p>Session: <code>{{ issuance_id }}</code> · expires {{ expires_at }}</p>{% endif %}
<p id="status" role="status">Waiting for the Wallet…</p>
<script>
const statusUrl = {{ status_url|tojson }};
async function poll() {
  try {
    const response = await fetch(statusUrl, {headers: {Accept: "application/json"}});
    const data = await response.json();
    const sessions = data.wallet_sessions || [];
    document.getElementById("status").textContent = sessions.length
      ? sessions.map(s => s.issuance_id + ": " + (s.authorization?.status || s.status)).join(" · ")
      : data.status || data.error || "Waiting for the Wallet…";
    if (["completed", "failed", "expired"].includes(data.status)) return;
  } catch (error) { document.getElementById("status").textContent = "Status unavailable"; }
  setTimeout(poll, 1500);
}
poll();
</script>
</body></html>
"""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def create_issuer_blueprint(
    settings: SandboxSettings,
    issuers: tuple[dict[str, Any], ...] = ISSUERS,
    *,
    sandbox_home_endpoint: str | None = None,
) -> Blueprint:
    blueprint = Blueprint("issuer_test", __name__)
    validated_issuers = _validated_issuers(issuers)
    issuers_by_selection = {
        issuer["selection_id"]: issuer for issuer in validated_issuers
    }
    status_serializer = URLSafeTimedSerializer(
        settings.api_key,
        salt="openid4vc-sandbox-issuance-status-v1",
    )

    def sandbox_home_url() -> str:
        return url_for(sandbox_home_endpoint or ".index")

    @blueprint.get("/")
    def index():
        return render_template_string(
            MENU_HTML,
            target=settings.target,
            hub_api_base_url=settings.hub_api_base_url,
            issuer_columns=_issuer_columns_with_displays(
                settings,
                validated_issuers,
                request.accept_languages,
            ),
            home_url=sandbox_home_url(),
            error=request.args.get("error"),
            smartphone=is_smartphone_request(request.headers),
        )

    @blueprint.get("/<profile>/<int:test_number>")
    def test_detail(profile: str, test_number: int):
        profile_issuers = tuple(
            issuer for issuer in validated_issuers if issuer["profile"] == profile
        )
        if test_number < 1 or test_number > len(profile_issuers):
            abort(404)
        issuer = dict(profile_issuers[test_number - 1], test_number=test_number)
        columns = _issuer_columns_with_displays(
            settings, (issuer,), request.accept_languages
        )
        return render_template_string(
            MENU_HTML,
            target=settings.target,
            hub_api_base_url=settings.hub_api_base_url,
            issuer_columns=tuple(
                column for column in columns if column["profile"] == profile
            ),
            home_url=sandbox_home_url(),
            error=None,
            single_test=True,
            smartphone=is_smartphone_request(request.headers),
        )

    @blueprint.post("/start")
    def start_issuance():
        selection_id = request.form.get("issuer", "").strip()
        issuer = issuers_by_selection.get(selection_id)
        if issuer is None:
            return redirect(
                url_for(".index", error="Select one of the configured Issuers.")
            )
        if issuer.get("disabled_reason"):
            return redirect(url_for(".index", error=issuer["disabled_reason"]))

        payload = {
            "issuer": issuer["slug"],
            "grant_type": issuer["grant_type"],
            "initiation_mode": issuer["initiation_mode"],
            "credentials": _issuance_creation_credentials(issuer),
            "expires_in": settings.session_expires_in,
        }
        if issuer["grant_type"] == "authorization_code":
            payload["authorization"] = copy.deepcopy(issuer["authorization"])
        elif issuer["tx_code"] is not None:
            payload["tx_code"] = copy.deepcopy(issuer["tx_code"])

        try:
            response = requests.post(
                hub_url(settings, "/api/v1/issuances"),
                headers=api_headers(settings),
                json=payload,
                timeout=settings.request_timeout,
            )
        except (requests.RequestException, RuntimeError) as error:
            return redirect(
                url_for(
                    ".index",
                    error=f"Cannot call openid4vc-hub API: {error}",
                )
            )

        body = response_json_or_text(response)
        reused_session = False
        if (
            issuer["initiation_mode"] == "wallet_initiated"
            and response.status_code == 409
            and isinstance(body, dict)
            and body.get("error") == "wallet_issuance_already_pending"
        ):
            details = body.get("details") or []
            existing_id = (
                details[0].get("issuance_id")
                if details and isinstance(details[0], dict)
                else None
            )
            if existing_id:
                try:
                    existing = requests.get(
                        hub_url(settings, f"/api/v1/issuances/{existing_id}"),
                        headers=api_headers(settings),
                        timeout=settings.request_timeout,
                    )
                    existing_body = response_json_or_text(existing)
                    if (
                        existing.status_code == 200
                        and isinstance(existing_body, dict)
                        and existing_body.get("issuer") == issuer["slug"]
                        and all(
                            existing_body.get("authorization", {}).get(name) == value
                            for name, value in issuer["authorization"].items()
                        )
                        and {
                            item.get("credential_configuration_id")
                            for item in existing_body.get("credentials", [])
                        }
                        == {
                            item["credential_configuration_id"]
                            for item in issuer["credentials"]
                        }
                    ):
                        response, body = existing, existing_body
                        reused_session = True
                except (requests.RequestException, RuntimeError):
                    pass
        if response.status_code not in (200, 201):
            return redirect(
                url_for(
                    ".index",
                    error=json.dumps(body, indent=2, ensure_ascii=False),
                )
            )

        issuance_id = body.get("issuance_id")
        if issuer["initiation_mode"] == "wallet_initiated" and (
            issuer["authorization"]["mode"] == "openid4vp"
            or issuer["authorization"]["mode"] in {"test_direct", "test_consent"}
        ):
            issuance_id = issuer["slug"]
        if issuer["initiation_mode"] == "wallet_initiated":
            issuer_url = body.get("issuer_url")
            if (
                not issuance_id
                or not issuer_url
                or body.get("initiation_mode") != "wallet_initiated"
            ):
                return redirect(
                    url_for(
                        ".index",
                        error="The Hub did not return the Wallet-initiated Issuer URL",
                    )
                )
            status_token = status_serializer.dumps(
                {
                    "version": 1,
                    "issuance_id": issuance_id,
                    "selection_id": issuer["selection_id"],
                }
            )
            return render_template_string(
                WALLET_INITIATED_HTML,
                issuer=issuer,
                issuer_url=issuer_url,
                home_url=sandbox_home_url(),
                status_url=url_for(
                    ".issuance_status",
                    issuance_id=issuance_id,
                    status_token=status_token,
                ),
                issuance_id=issuance_id,
                expires_at=body.get("expires_at"),
                reused_session=reused_session,
            )

        qr_code_content = body.get("qr_code_content")
        if not issuance_id or not qr_code_content:
            return redirect(
                url_for(
                    ".index",
                    error=(
                        "Hub response is missing issuance_id or qr_code_content:\n"
                        + json.dumps(body, indent=2, ensure_ascii=False)
                    ),
                )
            )

        if issuer.get("deferred_delay_seconds"):
            start_deferred_decision_worker(
                settings, issuance_id, delay_seconds=issuer["deferred_delay_seconds"]
            )

        status_token = status_serializer.dumps(
            {
                "version": 1,
                "issuance_id": issuance_id,
                "selection_id": issuer["selection_id"],
            }
        )

        smartphone = is_smartphone_request(request.headers)
        protocol_documents = _load_issuer_protocol_documents(
            settings,
            body.get("credential_offer_uri"),
        )
        return render_template_string(
            ISSUANCE_HTML,
            issuance_id=issuance_id,
            employee_from_pid=issuer.get("employee_from_pid", False),
            issuer=issuer["slug"],
            credential_configuration_ids=[
                credential["credential_configuration_id"]
                for credential in issuer["credentials"]
            ],
            credential_count=len(issuer["credentials"]),
            grant_type=issuer["grant_type"],
            transaction_code=(payload.get("tx_code") or {}).get("value"),
            session_expires_in=settings.session_expires_in,
            qr_code_content=qr_code_content,
            qr_image=None if smartphone else qr_data_uri(qr_code_content),
            smartphone=smartphone,
            auto_open_wallet=smartphone and request.form.get("open_wallet") == "1",
            home_url=sandbox_home_url(),
            status_url=url_for(
                ".issuance_status",
                issuance_id=issuance_id,
                status_token=status_token,
            ),
            **protocol_documents,
        )

    @blueprint.get("/status/<issuance_id>")
    def issuance_status(issuance_id: str):
        status_token = request.args.get("status_token", "").strip()
        try:
            status_context = status_serializer.loads(
                status_token,
                max_age=settings.session_expires_in + 120,
            )
        except BadSignature:
            status_context = None
        if (
            not isinstance(status_context, dict)
            or status_context.get("version") != 1
            or status_context.get("issuance_id") != issuance_id
        ):
            return jsonify(
                status="failed",
                error="invalid_sandbox_scenario",
                error_description="The issuance scenario token is invalid or expired.",
            ), 400
        issuer = issuers_by_selection.get(status_context.get("selection_id"))
        if issuer is None:
            return jsonify(
                status="failed",
                error="invalid_sandbox_scenario",
                error_description="The issuance scenario is unknown.",
            ), 400
        durable_wallet_flow = issuer["initiation_mode"] == "wallet_initiated" and (
            issuer["authorization"]["mode"] == "openid4vp"
            or issuer["authorization"]["mode"] in {"test_direct", "test_consent"}
        )
        try:
            response = requests.get(
                hub_url(
                    settings,
                    f"/api/v1/issuances/{issuer['slug']}/wallet-sessions"
                    if durable_wallet_flow
                    else f"/api/v1/issuances/{issuance_id}",
                ),
                headers=api_headers(settings),
                timeout=settings.request_timeout,
            )
        except (requests.RequestException, RuntimeError) as error:
            return (
                jsonify(
                    {
                        "status": "failed",
                        "error": "hub_unreachable",
                        "error_description": str(error),
                    }
                ),
                502,
            )

        body = response_json_or_text(response)
        if response.status_code != 200:
            return jsonify(body), response.status_code
        if durable_wallet_flow:
            # Poll independent Wallet sessions; finalize through the existing API.
            sessions = []
            cursor = None
            try:
                for _page in range(20):
                    listed = (
                        response
                        if _page == 0
                        else requests.get(
                            hub_url(
                                settings,
                                f"/api/v1/issuances/{issuer['slug']}/wallet-sessions",
                            ),
                            headers=api_headers(settings),
                            params={"after": cursor},
                            timeout=settings.request_timeout,
                        )
                    )
                    listing = response_json_or_text(listed)
                    if listed.status_code != 200:
                        return jsonify(listing), listed.status_code
                    for wallet_session in listing["issuances"]:
                        finalization = _application_finalization_payload(
                            issuer, wallet_session
                        )
                        if finalization is not None:
                            finalized = requests.post(
                                hub_url(
                                    settings,
                                    f"/api/v1/issuances/{wallet_session['issuance_id']}/authorization/finalize",
                                ),
                                headers=api_headers(settings),
                                json=finalization,
                                timeout=settings.request_timeout,
                            )
                            if finalized.status_code != 200:
                                failure = response_json_or_text(finalized)
                                # A session can expire between listing and finalizing.
                                # Its failure must not block other Wallets.
                                if not (
                                    finalized.status_code == 409
                                    and isinstance(failure, dict)
                                    and failure.get("error") == "invalid_issuance_state"
                                ):
                                    return jsonify(failure), finalized.status_code
                            else:
                                wallet_session = response_json_or_text(finalized)
                        sessions.append(wallet_session)
                    cursor = listing.get("next_cursor")
                    if not cursor:
                        break
            except (
                requests.RequestException,
                RuntimeError,
                KeyError,
                TypeError,
            ) as error:
                return jsonify(
                    error="hub_unreachable", error_description=str(error)
                ), 502
            return jsonify(
                status="available", issuer=issuer["slug"], wallet_sessions=sessions
            ), 200
        try:
            if issuer.get("employee_from_pid") and body.get("issuance_id", body.get("id")) != issuance_id:
                raise RuntimeError("Hub polling response does not match the requested issuance")
            finalization = _application_finalization_payload(issuer, body)
        except RuntimeError as error:
            return jsonify(
                status="failed",
                error="invalid_hub_response",
                error_description=str(error),
            ), 502
        if finalization is None:
            return jsonify(body), response.status_code
        try:
            finalized = requests.post(
                hub_url(
                    settings,
                    f"/api/v1/issuances/{issuance_id}/authorization/finalize",
                ),
                headers=api_headers(settings),
                json=finalization,
                timeout=settings.request_timeout,
            )
        except (requests.RequestException, RuntimeError) as error:
            return jsonify(
                status="failed",
                error="hub_unreachable",
                error_description=str(error),
            ), 502
        return jsonify(response_json_or_text(finalized)), finalized.status_code

    @blueprint.get("/health")
    def health():
        return jsonify(
            {
                "status": "ok",
                "hub_api_base_url": settings.hub_api_base_url,
                "target": settings.target,
                "issuers": [
                    {
                        "name": issuer["name"],
                        "profile": issuer["profile"],
                        "slug": issuer["slug"],
                        "credential_configuration_ids": [
                            credential["credential_configuration_id"]
                            for credential in issuer["credentials"]
                        ],
                        "grant_type": issuer["grant_type"],
                    }
                    for issuer in validated_issuers
                ],
            }
        )

    return blueprint


def _load_issuer_protocol_documents(
    settings: SandboxSettings,
    credential_offer_uri: Any,
) -> dict[str, str]:
    unavailable = {"error": "Protocol document unavailable"}
    result = {
        "credential_offer_json": pretty_json(unavailable),
        "credential_issuer_metadata_json": pretty_json(unavailable),
        "authorization_server_metadata_json": pretty_json(unavailable),
    }
    if not isinstance(credential_offer_uri, str) or not credential_offer_uri:
        return result

    try:
        offer = fetch_public_json(
            settings,
            credential_offer_uri,
            via_configured_hub=True,
        )
        result["credential_offer_json"] = pretty_json(offer)

        credential_issuer = offer.get("credential_issuer")
        if not isinstance(credential_issuer, str) or not credential_issuer:
            raise ValueError("Credential Offer is missing credential_issuer")
        issuer_metadata = fetch_public_json(
            settings,
            well_known_url(credential_issuer, "openid-credential-issuer"),
            via_configured_hub=True,
        )
        result["credential_issuer_metadata_json"] = pretty_json(issuer_metadata)

        authorization_servers = issuer_metadata.get("authorization_servers", [])
        if not isinstance(authorization_servers, list):
            raise TypeError("authorization_servers metadata must be an array")
        documents = []
        for authorization_server in authorization_servers:
            if not isinstance(authorization_server, str) or not authorization_server:
                raise ValueError("authorization_servers contains an invalid identifier")
            documents.append(
                fetch_public_json(
                    settings,
                    well_known_url(
                        authorization_server,
                        "oauth-authorization-server",
                    ),
                ),
            )
        result["authorization_server_metadata_json"] = pretty_json(documents)
    except (requests.RequestException, RuntimeError, TypeError, ValueError) as error:
        error_document = pretty_json(
            {"error": "Protocol document unavailable", "description": str(error)}
        )
        if result["credential_offer_json"] == pretty_json(unavailable):
            result["credential_offer_json"] = error_document
        elif result["credential_issuer_metadata_json"] == pretty_json(unavailable):
            result["credential_issuer_metadata_json"] = error_document
        else:
            result["authorization_server_metadata_json"] = error_document
    return result


def create_issuer_app(
    settings: SandboxSettings | None = None,
    issuers: tuple[dict[str, Any], ...] = ISSUERS,
) -> Flask:
    settings = settings or SandboxSettings.from_environment()
    application = Flask(__name__, static_folder="sandbox_data/static")
    application.register_blueprint(create_issuer_blueprint(settings, issuers))
    return application


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Issuer test client")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=5055, type=int)
    parser.add_argument("--debug", action="store_true")
    arguments = parser.parse_args()
    settings = SandboxSettings.from_environment()
    if not settings.api_key:
        raise SystemExit(
            f"api_keys.{settings.target} is required in {settings.secrets_path.name}"
        )
    create_issuer_app(settings).run(
        host=arguments.host,
        port=arguments.port,
        debug=arguments.debug,
    )


if __name__ == "__main__":
    main()
