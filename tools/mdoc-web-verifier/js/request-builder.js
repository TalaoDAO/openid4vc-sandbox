/*
  Copyright (c) 2026 Stelau
  Author: Nicolas Chalanset
  
  Request Builder module
  Builds device requests for mDL, EU PID, BIDA, Age Verification, Photo ID, mICOV, mVC, and Bicycle ID cards
*/

(function () {
    // Resolve CBOR lazily at call time to avoid load-order races
    function getCBOR() {
        return window.CBOR || self.CBOR || self.cbor;
    }
    const log = window.log || console.log;

    // Local field selectors use the existing preset fields, with no defaults.
    const CLAIM_SELECTORS = {
    "pid_selected": {
        "docType": "eu.europa.ec.eudi.pid.1",
        "inputName": "pidClaim",
        "container": "pidClaims",
        "namespaces": {
            "eu.europa.ec.eudi.pid.1": [
                "family_name",
                "given_name",
                "birth_date",
                "birth_place",
                "nationality",
                "portrait",
                "resident_address",
                "resident_country",
                "resident_state",
                "resident_city",
                "resident_postal_code",
                "resident_street",
                "resident_house_number",
                "personal_administrative_number",
                "family_name_birth",
                "given_name_birth",
                "sex",
                "email_address",
                "mobile_phone_number",
                "expiry_date",
                "issuing_authority",
                "issuing_country",
                "document_number",
                "issuing_jurisdiction",
                "location_status",
                "issuance_date",
                "trust_anchor",
                "age_over_18",
                "age_over_21",
                "age_in_years",
                "age_birth_year"
            ]
        }
    },
    "photoid_selected": {
        "docType": "org.iso.23220.photoid.1",
        "inputName": "photoidClaim",
        "container": "photoidClaims",
        "namespaces": {
            "org.iso.23220.1": [
                "family_name",
                "family_name_latin1",
                "given_name",
                "given_name_latin1",
                "birth_date",
                "portrait",
                "issue_date",
                "expiry_date",
                "issuing_authority",
                "issuing_country",
                "age_over_18",
                "age_in_years",
                "age_birth_year",
                "portrait_capture_date",
                "birthplace",
                "name_at_birth",
                "resident_address",
                "resident_city",
                "resident_postal_code",
                "resident_country",
                "sex",
                "nationality",
                "document_number",
                "age_over_21"
            ],
            "org.iso.23220.photoid.1": [
                "person_id",
                "birth_country",
                "birth_state",
                "birth_city",
                "administrative_number",
                "resident_street",
                "resident_house_number",
                "resident_state",
                "travel_document_type",
                "travel_document_number",
                "travel_document_mrz",
                "family_name_viz",
                "given_name_viz",
                "enrolment_portrait_image"
            ],
            "org.iso.23220.datagroups.1": [
                "dg1",
                "dg2",
                "sod"
            ]
        }
    },
    "mdl_selected": {
        "docType": "org.iso.18013.5.1.mDL",
        "inputName": "mdlClaim",
        "container": "mdlClaims",
        "namespaces": {
            "org.iso.18013.5.1": [
                "family_name",
                "given_name",
                "birth_date",
                "issue_date",
                "expiry_date",
                "issuing_country",
                "issuing_authority",
                "document_number",
                "portrait",
                "driving_privileges",
                "un_distinguishing_sign",
                "administrative_number",
                "sex",
                "height",
                "weight",
                "eye_colour",
                "hair_colour",
                "birth_place",
                "resident_address",
                "portrait_capture_date",
                "age_in_years",
                "age_birth_year",
                "age_over_18",
                "age_over_21",
                "issuing_jurisdiction",
                "nationality",
                "resident_city",
                "resident_state",
                "resident_postal_code",
                "resident_country",
                "family_name_national_character",
                "given_name_national_character",
                "signature_usual_mark"
            ]
        }
    }
};
    CLAIM_SELECTORS.age_verify_selected = {
        docType: "eu.europa.ec.av.1",
        inputName: "ageClaim",
        container: "ageClaims",
        namespaces: { "eu.europa.ec.av.1": [
            "age_over_15", "age_over_18", "age_over_21", "age_in_years",
            "age_birth_year", "birth_date", "issuing_country", "issuance_date", "expiry_date"
        ] },
    };
    CLAIM_SELECTORS.employee_selected = {
        docType: "com.openid4vc-hub.employee.1",
        inputName: "employeeClaim",
        container: "employeeClaims",
        namespaces: { "com.openid4vc-hub.employee.1": [
            "given_name", "family_name", "employee_id", "email", "job_title",
            "department", "employer_name", "employer_id", "employment_start_date",
            "employment_end_date", "issuing_authority", "portrait"
        ] },
    };
    function selectedClaimInputs(config) {
        return Array.from(document.querySelectorAll(`input[name="${config.inputName}"]:checked`));
    }
    function getSelectedRequestTypes() {
        const types = Array.from(document.querySelectorAll('input[name="requestType"]:checked')).map(cb => cb.value);
        return types;
    }
    function getSelectionIssue() {
        for (const type of getSelectedRequestTypes()) {
            const config = CLAIM_SELECTORS[type];
            if (config && !selectedClaimInputs(config).length)
                return `Select at least one claim for ${config.docType}`;
        }
        return null;
    }
    function renderClaimSelectors() {
        for (const [type, config] of Object.entries(CLAIM_SELECTORS)) {
            const container = document.getElementById(config.container);
            if (!container) continue;
            const documentCheckbox = document.querySelector(`input[name="requestType"][value="${type}"]`);
            const update = () => {
                const enabled = documentCheckbox?.checked === true;
                container.querySelectorAll("fieldset").forEach(group => group.disabled = !enabled);
                const status = document.getElementById(config.inputName.replace("Claim", "ClaimStatus"));
                const count = selectedClaimInputs(config).length;
                if (status) status.textContent = enabled ? `${count} selected` : "Not selected";
                container.closest(".credential-option")?.classList.toggle("is-selected", enabled);
            };
            documentCheckbox?.addEventListener("change", update);
            container.addEventListener("change", update);
            for (const [namespace, claims] of Object.entries(config.namespaces)) {
                const group = document.createElement("fieldset");
                group.className = "claim-group";
                const legend = document.createElement("legend");
                legend.textContent = namespace;
                group.appendChild(legend);
                const grid = document.createElement("div");
                grid.className = "claim-grid";
                for (const claim of claims) {
                    const label = document.createElement("label");
                    const input = document.createElement("input");
                    input.type = "checkbox";
                    input.name = config.inputName;
                    input.value = claim;
                    input.dataset.namespace = namespace;
                    label.appendChild(input);
                    label.appendChild(document.createTextNode(claim));
                    grid.appendChild(label);
                }
                group.appendChild(grid);
                container.appendChild(group);
            }
            update();
        }
    }

    async function buildRequestByType(requestTypes) {
        const CBOR = getCBOR();
        if (!CBOR) throw new Error("CBOR library not available");
        if (!requestTypes) {
            requestTypes = getSelectedRequestTypes();
        }
        if (!Array.isArray(requestTypes)) requestTypes = [requestTypes];
        if (requestTypes.length === 0) {
            throw new Error("Select at least one credential before continuing");
        }

        const issue = getSelectionIssue();
        if (issue) throw new Error(issue);
        log("Building request for types: " + JSON.stringify(requestTypes));

        const deviceRequest = { version: "1.0", docRequests: [] };
        for (const requestType of requestTypes) {
            const docRequest = buildSingleDocRequest(requestType);
            if (docRequest) deviceRequest.docRequests.push(docRequest);
        }

        log(
            `→ Device Request with ${deviceRequest.docRequests.length} document(s)`,
        );

        // Optionally add Reader Authentication per spec (inside each DocRequest)
        try {
            console.log("Checking Reader Authentication status...");
            const ra = window.ReaderAuth;
            console.log("ReaderAuth object:", ra);
            console.log(
                "ReaderAuth.isEnabled():",
                ra?.isEnabled ? ra.isEnabled() : undefined,
            );
            console.log(
                "ReaderAuth.signReaderAuthentication:",
                !!(ra && typeof ra.signReaderAuthentication === "function"),
            );
            if (ra && ra.isEnabled && ra.isEnabled()) {
                let addedCount = 0;
                for (const dr of deviceRequest.docRequests) {
                    if (dr && dr.itemsRequest && dr.itemsRequest.tag === 24) {
                        const itemsCbor = dr.itemsRequest.value; // raw ItemsRequest CBOR
                        try {
                            const cose =
                                await ra.signReaderAuthentication(itemsCbor);
                            dr.readerAuth = cose; // Per ISO 18013-5: readerAuth is inside DocRequest
                            addedCount++;
                        } catch (signErr) {
                            console.warn(
                                "ReaderAuth signing failed for a document:",
                                signErr?.message || signErr,
                            );
                        }
                    }
                }
                if (addedCount > 0) {
                    log(
                        `🔏 Added Reader Authentication to ${addedCount} document(s)`,
                    );
                } else {
                    log(
                        "⚠️ ReaderAuth enabled but no itemsRequest found to sign in any DocRequest",
                    );
                }
            }
        } catch (e) {
            console.warn(
                "Reader Authentication processing failed:",
                e.message || e,
            );
        }

        return CBOR.encode(deviceRequest);
    }

    function createDocRequest(docType, nameSpacesObj) {
        const CBOR = getCBOR();
        if (!CBOR) throw new Error("CBOR library not available");
        const itemsRequest = {
            docType,
            nameSpaces: nameSpacesObj,
            requestInfo: {},
        };

        // Capture the requested display order so the renderer can mirror it.
        try {
            const namespaceOrder = Object.keys(nameSpacesObj);
            const fieldsOrder = {};
            for (const ns of namespaceOrder) {
                const obj = nameSpacesObj[ns];
                fieldsOrder[ns] =
                    obj && typeof obj === "object" && !Array.isArray(obj)
                        ? Object.keys(obj)
                        : [];
            }
            const orderSnapshot = { docType, namespaceOrder, fieldsOrder };
            if (!window.RequestBuilder) window.RequestBuilder = {};
            window.RequestBuilder.lastOrder = orderSnapshot;
            window.LAST_REQUEST_ORDER = orderSnapshot;
            if (!window.REQUEST_ORDERS_BY_DOCTYPE)
                window.REQUEST_ORDERS_BY_DOCTYPE = {};
            window.REQUEST_ORDERS_BY_DOCTYPE[docType] = orderSnapshot;
        } catch (_) {}

        const itemsRequestCbor = CBOR.encode(itemsRequest);
        return {
            itemsRequest: new CBOR.Tagged(24, itemsRequestCbor),
        };
    }

    function buildSingleDocRequest(requestType) {
        const CBOR = getCBOR();
        if (!CBOR) throw new Error("CBOR library not available");

        const selector = CLAIM_SELECTORS[requestType];
        if (selector) {
            const nameSpaces = {};
            for (const input of selectedClaimInputs(selector)) {
                const namespace = input.dataset.namespace;
                if (!selector.namespaces[namespace]?.includes(input.value))
                    throw new Error("Unknown selected claim");
                (nameSpaces[namespace] ||= {})[input.value] = false;
            }
            if (!Object.keys(nameSpaces).length)
                throw new Error("Select at least one claim for this credential");
            window.DevDiagnostics?.record("request.claims", { docType: selector.docType,
                namespaces: Object.fromEntries(Object.entries(nameSpaces).map(([ns, claims]) => [ns, Object.keys(claims)])) });
            return createDocRequest(selector.docType, nameSpaces);
        }

        const userCredentials = window.UserDefinedCredentials;
        const userRequest = userCredentials?.resolveRequestType(requestType);
        if (userRequest) {
            const { definition, mode } = userRequest;
            const nameSpacesObj = userCredentials.toNameSpaces(
                definition,
                mode,
            );
            log(
                `🧩 Building user-defined ${mode} request - docType: ${definition.docType}`,
            );
            return createDocRequest(definition.docType, nameSpacesObj);
        }
        if (requestType?.startsWith("user_defined:")) {
            throw new Error(
                `User-defined credential is unavailable or was deleted: ${requestType}`,
            );
        }

        let docType, namespace, fields;
        // Optional multi-namespace holders for specific doctypes
        let photoIdFields = null; // org.iso.23220.photoid.1
        let photoIdDGFields = null; // org.iso.23220.datagroups.1
        let micovAttestationFields = null;
        let frHscIsoFields = null;
        let frHscFields = null;
        let frHpIsoFields = null;
        let frHpFields = null;

        if (requestType.startsWith("pid_")) {
            docType = "eu.europa.ec.eudi.pid.1";
            namespace = "eu.europa.ec.eudi.pid.1";
        } else if (requestType.startsWith("bida_")) {
            docType = "eu.europa.ec.eudi.bida.1";
            namespace = "eu.europa.ec.eudi.bida.1";
        } else if (requestType.startsWith("age_verify_")) {
            docType = "eu.europa.ec.av.1";
            namespace = "eu.europa.ec.av.1";
        } else if (requestType.startsWith("photoid_")) {
            docType = "org.iso.23220.photoid.1";
            namespace = docType;
            log(
                "📸 Building Photo ID request - docType: " +
                    docType +
                    " (multi-namespace)",
            );
        } else if (requestType.startsWith("micov_")) {
            docType = "org.micov.1";
            namespace = "org.micov.vtr.1";
            log(
                "💉 Building mICOV request - docType: " +
                    docType +
                    " namespace: " +
                    namespace,
            );
        } else if (requestType.startsWith("mvc_")) {
            docType = "org.iso.7367.2.1.mVC";
            namespace = "org.iso.7367.2.1";
            log(
                "🚗 Building mVC request - docType: " +
                    docType +
                    " namespace: " +
                    namespace,
            );
        } else if (requestType.startsWith("bicycle_")) {
            docType = "fr.idak.mbicycle.1";
            namespace = "fr.idak.mbicycle.1";
            log(
                "🚲 Building Bicycle ID card request - docType: " +
                    docType +
                    " namespace: " +
                    namespace,
            );
        } else if (requestType.startsWith("fr_hsc_")) {
            docType = "fr.ft.hsc.1";
            namespace = "fr.ft.hsc.1";
            log(
                "🎓 Building FR student card request - docType: " +
                    docType +
                    " namespace: " +
                    namespace,
            );
        } else if (requestType.startsWith("fr_hp_")) {
            docType = "fr.ft.hp.1";
            namespace = "fr.ft.hp.1";
            log(
                "🩺 Building French CPS request - docType: " +
                    docType +
                    " (multi-namespace)",
            );
        } else {
            docType = "org.iso.18013.5.1.mDL";
            namespace = "org.iso.18013.5.1";
        }

        switch (requestType) {
            case "mdl_minimal":
                fields = {
                    family_name: true,
                    given_name: true,
                };
                break;
            case "mdl_basic":
                fields = {
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    portrait: false,
                };
                break;
            case "mdl_age":
                fields = {
                    age_over_18: false,
                    age_over_21: false,
                    birth_date: false,
                };
                break;
            case "mdl_driving":
                fields = {
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    driving_privileges: false,
                    issue_date: false,
                    expiry_date: false,
                    document_number: false,
                    portrait: false,
                };
                break;
            case "mdl_full":
                fields = {
                    // Mandatory
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    issue_date: false,
                    expiry_date: false,
                    issuing_country: false,
                    issuing_authority: false,
                    document_number: false,
                    portrait: false,
                    driving_privileges: false,
                    un_distinguishing_sign: false,
                    // Optional
                    administrative_number: false,
                    sex: false,
                    height: false,
                    weight: false,
                    eye_colour: false,
                    hair_colour: false,
                    birth_place: false,
                    resident_address: false,
                    portrait_capture_date: false,
                    age_in_years: false,
                    age_birth_year: false,
                    age_over_18: false,
                    age_over_21: false,
                    issuing_jurisdiction: false,
                    nationality: false,
                    resident_city: false,
                    resident_state: false,
                    resident_postal_code: false,
                    resident_country: false,
                    family_name_national_character: false,
                    given_name_national_character: false,
                    signature_usual_mark: false,
                };
                break;
            case "pid_minimal":
                fields = {
                    family_name: true,
                    given_name: true,
                };
                break;
            case "pid_basic":
                fields = {
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    birth_place: false,
                    nationality: false,
                    portrait: false,
                };
                break;
            case "pid_age":
                fields = {
                    age_over_18: false,
                    age_over_21: false,
                    birth_date: false,
                };
                break;
            case "pid_full":
                fields = {
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    birth_place: false,
                    nationality: false,
                    portrait: false,
                    resident_address: false,
                    resident_country: false,
                    resident_state: false,
                    resident_city: false,
                    resident_postal_code: false,
                    resident_street: false,
                    resident_house_number: false,
                    personal_administrative_number: false,
                    family_name_birth: false,
                    given_name_birth: false,
                    sex: false,
                    email_address: false,
                    mobile_phone_number: false,
                    expiry_date: false,
                    issuing_authority: false,
                    issuing_country: false,
                    document_number: false,
                    issuing_jurisdiction: false,
                    location_status: false,
                    issuance_date: false,
                    trust_anchor: false,
                    // removed from PID rule book ARF >= 2.5.0
                    age_over_18: false,
                    age_over_21: false,
                    age_in_years: false,
                    age_birth_year: false,
                };
                break;
            case "bida_basic":
                fields = {
                    // Mandatory attributes
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    place_of_birth: false,
                    nationality: false,
                    // Mandatory metadata
                    issuing_authority: false,
                    issuing_country: false,
                    expiry_date: false,
                    assurance_level: false,
                    possession: false,
                };
                break;
            case "bida_full":
                fields = {
                    // Mandatory attributes
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    place_of_birth: false,
                    nationality: false,
                    // Mandatory metadata
                    issuing_authority: false,
                    issuing_country: false,
                    expiry_date: false,
                    assurance_level: false,
                    possession: false,
                    // Optional attributes
                    resident_address: false,
                    resident_country: false,
                    resident_state: false,
                    resident_city: false,
                    resident_postal_code: false,
                    resident_street: false,
                    resident_house_number: false,
                    personal_administrative_number: false,
                    portrait: false,
                    family_name_birth: false,
                    given_name_birth: false,
                    sex: false,
                    email_address: false,
                    mobile_phone_number: false,
                    // Optional metadata
                    issuance_date: false,
                    document_number: false,
                    trust_anchor: false,
                    attestation_legal_category: false,
                    identity_proofing_method: false,
                    evidence_source: false,
                    authoritative_source: false,
                    identity_proofing_date: false,
                    issuer_policy: false,
                };
                break;
            case "age_verify_15":
                fields = { age_over_15: false };
                break;
            case "age_verify_18":
                fields = { age_over_18: false };
                break;
            case "age_verify_21":
                fields = { age_over_18: false, age_over_21: false };
                break;
            case "age_verify_full":
                fields = {
                    age_over_18: false,
                    age_over_21: false,
                    age_in_years: false,
                    age_birth_year: false,
                    birth_date: false,
                    issuing_country: false,
                    issuance_date: false,
                    expiry_date: false,
                };
                break;
            case "photoid_basic":
                // org.iso.23220.1
                fields = {
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    portrait: false,
                    issue_date: false,
                    expiry_date: false,
                    issuing_authority: false,
                    issuing_country: false,
                    age_over_18: false,
                    age_in_years: false,
                    age_over_21: false,
                    age_birth_year: false,
                    name_at_birth: false,
                    given_name_latin1: false,
                    family_name_latin1: false,
                };
                // org.iso.23220.photoid.1
                photoIdFields = {
                    travel_document_type: false,
                    travel_document_number: false,
                    travel_document_mrz: false,
                };
                // org.iso.23220.datagroups.1
                photoIdDGFields = {
                    dg1: false,
                    dg2: false,
                    sod: false,
                };
                break;
            case "photoid_full":
                // org.iso.23220.1
                fields = {
                    family_name: false,
                    family_name_latin1: false,
                    given_name: false,
                    given_name_latin1: false,
                    birth_date: false,
                    portrait: false,
                    issue_date: false,
                    expiry_date: false,
                    issuing_authority: false,
                    issuing_country: false,
                    age_over_18: false,
                    age_in_years: false,
                    age_birth_year: false,
                    portrait_capture_date: false,
                    birthplace: false,
                    name_at_birth: false,
                    resident_address: false,
                    resident_city: false,
                    resident_postal_code: false,
                    resident_country: false,
                    sex: false,
                    nationality: false,
                    document_number: false,
                };
                // org.iso.23220.photoid.1
                photoIdFields = {
                    person_id: false,
                    birth_country: false,
                    birth_state: false,
                    birth_city: false,
                    administrative_number: false,
                    resident_street: false,
                    resident_house_number: false,
                    resident_state: false,
                    travel_document_type: false,
                    travel_document_number: false,
                    travel_document_mrz: false,
                    family_name_viz: false,
                    given_name_viz: false,
                    enrolment_portrait_image: false,
                };
                //org.iso.23220.datagroups.1
                photoIdDGFields = {
                    dg1: false,
                    dg2: false,
                    sod: false,
                };
                break;
            case "micov_full":
                fields = {
                    fn: false,
                    gn: false,
                    dob: false,
                    sex: false,
                    pid_PPN: false,
                    pid_DL: false,
                    v_RA01_1: false,
                    v_RA01_2: false,
                };
                micovAttestationFields = {
                    "1D47_vaccinated": false,
                    RA01_vaccinated: false,
                    RA01_test: false,
                    safeEntry_Leisure: false,
                    fac: false,
                    fni: false,
                    gni: false,
                    by: false,
                    bm: false,
                    bd: false,
                };
                break;
            case "mvc_basic":
                fields = {
                    registration_number: false,
                    issue_date: false,
                    issuing_country: false,
                    issuing_authority_unicode: false,
                    un_distinguishing_sign: false,
                    date_of_registration: false,
                    chassis_number_info: false,
                };
                break;
            case "mvc_full":
                fields = {
                    registration_number: false,
                    issue_date: false,
                    expiry_date: false,
                    issuing_country: false,
                    issuing_authority_unicode: false,
                    document_number: false,
                    un_distinguishing_sign: false,
                    date_of_registration: false,
                    date_of_first_registration: false,
                    chassis_number_info: false,
                    basic_vehicle_info: false,
                    mass_info: false,
                    towed_trailer_mass_info: false,
                    engine_info: false,
                    seating_info: false,
                    users: false,
                };
                break;
            case "bicycle_full":
                fields = {
                    // Mandatory claims
                    family_name: false,
                    given_name: false,
                    email: false,
                    phone_number: false,
                    bike_id: false,
                    brand: false,
                    model: false,
                    color: false,
                    type: false,
                    electric: false,
                    // Optional claims
                    serial_number_bike: false,
                    serial_number_battery: false,
                    serial_number_motor: false,
                };
                break;
            case "fr_hsc_student":
                // Split into two namespaces: org.iso.23220.1 (core identity) and fr.ft.hsc.1 (student fields)
                frHscIsoFields = {
                    issuing_authority: false,
                    issuing_authority_latin1: false,
                    issuing_country: false,
                    issue_date: false,
                    portrait: false,
                    family_name: false,
                    given_name: false,
                    birth_date: false,
                    sex: false,
                };
                frHscFields = {
                    ine: false,
                    grade: false,
                    class: false,
                    board: false,
                    grade_start_date: false,
                    grade_end_date: false,
                    highschool_identifier: false,
                    highschool_name: false,
                };
                fields = {}; // placeholder, real namespaces set below
                break;
            case "fr_hp_basic":
                // Mandatory ISO 23220 and French profile claims
                frHpIsoFields = {
                    issuing_authority: false,
                    issuing_authority_latin1: false,
                    issuing_country: false,
                    name_at_birth: false,
                    given_name: false,
                    birth_date: false,
                    sex: false,
                };
                frHpFields = {
                    numero_rpps: false,
                    profession: false,
                    code_profession: false,
                    categorie_professionnelle: false,
                    civilité_exercice: false,
                    nom_exercice: false,
                    prenom_exercice: false,
                };
                fields = {};
                break;
            case "fr_hp_full":
                // Mandatory and optional ISO 23220 and French profile claims
                frHpIsoFields = {
                    issuing_authority: false,
                    issuing_authority_latin1: false,
                    document_number: false,
                    issuing_country: false,
                    issue_date: false,
                    expiry_date: false,
                    name_at_birth: false,
                    given_name: false,
                    birth_date: false,
                    sex: false,
                };
                frHpFields = {
                    numero_rpps: false,
                    profession: false,
                    code_profession: false,
                    categorie_professionnelle: false,
                    civilité_exercice: false,
                    nom_exercice: false,
                    prenom_exercice: false,
                    date_effet_exercice: false,
                    date_fin_effet_exercice: false,
                };
                fields = {};
                break;
            default:
                console.warn("Unknown request type:", requestType);
                return null;
        }

        let nameSpacesObj;
        if (requestType.startsWith("micov_")) {
            nameSpacesObj = {
                "org.micov.vtr.1": fields,
                "org.micov.attestation.1": micovAttestationFields || {},
            };
        } else if (requestType.startsWith("photoid_")) {
            // Build multi-namespace request for ISO 23220 Photo ID (three namespaces)
            nameSpacesObj = {
                "org.iso.23220.1": fields || {},
                "org.iso.23220.photoid.1": photoIdFields || {},
                "org.iso.23220.datagroups.1": photoIdDGFields || {},
            };
        } else if (requestType.startsWith("fr_hsc_")) {
            nameSpacesObj = {
                "org.iso.23220.1": frHscIsoFields || {},
                "fr.ft.hsc.1": frHscFields || {},
            };
        } else if (requestType.startsWith("fr_hp_")) {
            nameSpacesObj = {
                "org.iso.23220.1": frHpIsoFields || {},
                "fr.ft.hp.1": frHpFields || {},
            };
        } else {
            nameSpacesObj = { [namespace]: fields };
        }

        return createDocRequest(docType, nameSpacesObj);
    }

    window.RequestBuilder = {
        buildRequestByType,
        buildSingleDocRequest,
        getSelectedRequestTypes,
        getSelectionIssue,
        claimSelectors: CLAIM_SELECTORS,
    };
    renderClaimSelectors();
    // Maintain backward-compatible globals
    window.buildRequestByType = buildRequestByType;
    window.buildSingleDocRequest = buildSingleDocRequest;
})();
