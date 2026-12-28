/* The Hub verifies the SD-JWT and its holder. Only display the expected released result. */
function showStatement(result, presentationId) {
  const panel = document.getElementById('statement-summary');
  const list = panel.querySelector('dl');
  panel.hidden = true;
  list.replaceChildren();
  const summary = result?.verification;
  const items = result?.credentials?.attestation;
  if (result?.status !== 'completed' || result.presentation_id !== presentationId ||
      result.verifier !== 'haip-verifier-3' ||
      result.presentation_configuration_id !== 'wallet-companion-personal-statement' ||
      ![undefined, null, 'confirmed'].includes(result.continuation_status) ||
      summary?.status !== 'valid' || summary.dcql !== 'valid' || summary.holder_binding !== 'valid' || summary.warnings?.length ||
      !Array.isArray(items) || items.length !== 1 || Object.keys(result.credentials).length !== 1) {
    return false;
  }
  const [item] = items;
  const checks = item?.verification;
  const claims = item?.claims;
  if (item?.format !== 'dc+sd-jwt' ||
      item.vct !== 'https://openid4vc-hub.com/vct/personal-declaration/personal_declaration_sd_jwt' ||
      checks?.issuer_signature !== 'valid' || checks.disclosures !== 'valid' ||
      !['cnf.jwk', 'valid'].includes(checks.holder_binding) ||
      !['local_signing_key', 'x509_trust_anchor', 'eaa_provider_authority', 'pid_provider_authority'].includes(checks.issuer_trust) ||
      checks.warnings?.length || item.sd_jwt?.trust_mode !== 'strict' ||
      claims?.declaration_kind !== 'statement' || claims.author?.identity_assurance !== 'wallet_verified') {
    return false;
  }
  const fields = [
    ['Declaration type', claims.declaration_kind],
    ['Title', claims.title],
    ['Author given name', claims.author.given_name],
    ['Author family name', claims.author.family_name],
    ['Identity assurance', claims.author.identity_assurance],
    ['Declaration', claims.declaration],
    ['Language', claims.language],
    ['Declaration date', claims.declared_at],
  ];
  if (fields.some(([, value]) => typeof value !== 'string' || !value.trim())) return false;
  for (const [label, value] of fields) {
    const term = document.createElement('dt');
    const text = document.createElement('dd');
    term.style.fontWeight = 'bold';
    term.textContent = label;
    text.style.cssText = 'white-space:pre-wrap;margin:0 0 1em';
    text.textContent = value;
    list.append(term, text);
  }
  panel.hidden = false;
  return true;
}
