const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('sandbox_data/static/js/companion-statement.js', 'utf8');

function example() {
  const credential = {
    format: 'dc+sd-jwt',
    vct: 'https://openid4vc-hub.com/vct/personal-declaration/personal_declaration_sd_jwt',
    verification: {issuer_signature: 'valid', disclosures: 'valid', holder_binding: 'cnf.jwk',
      issuer_trust: 'local_signing_key'},
    sd_jwt: {trust_mode: 'strict'},
    claims: {declaration_kind: 'statement', title: 'Declaration on Honour',
      author: {given_name: 'Alex', family_name: 'Example', identity_assurance: 'wallet_verified'},
      declaration: '<img src=x onerror=alert(1)>', language: 'en', declared_at: '28/12/2026'},
  };
  return {presentation_id: 'p', status: 'completed', verifier: 'haip-verifier-3',
    presentation_configuration_id: 'wallet-companion-personal-statement',
    verification: {status: 'valid', dcql: 'valid', holder_binding: 'valid'}, credentials: {attestation: [credential]}};
}

function setup() {
  const children = [];
  const panel = {hidden: true, querySelector: () => ({
    replaceChildren() {children.length = 0;}, append(...items) {children.push(...items);},
  })};
  const context = {document: {getElementById: () => panel, createElement: tag => ({tag, style: {}})}};
  vm.runInNewContext(source, context);
  return {panel, children, render: body => context.showStatement(body, 'p')};
}

test('displays the intact author and signed text safely, independent of title', () => {
  const {panel, children, render} = setup();
  const body = example();
  body.credentials.attestation[0].claims.title = 'Déclaration sur l’honneur';
  body.continuation_status = 'confirmed';
  assert.equal(render(body), true);
  assert.equal(panel.hidden, false);
  assert.deepEqual(children.map(item => item.textContent), [
    'Declaration type', 'statement', 'Title', 'Déclaration sur l’honneur',
    'Author given name', 'Alex', 'Author family name', 'Example',
    'Identity assurance', 'wallet_verified', 'Declaration', '<img src=x onerror=alert(1)>',
    'Language', 'en', 'Declaration date', '28/12/2026',
  ]);
  assert.ok(children.every(item => !('innerHTML' in item)));
});

test('same VCT and title never substitute for the signed statement kind', () => {
  const {panel, children, render} = setup();
  for (const kind of ['sale', 'mandate', 'Statement', '', null, undefined, ['statement']]) {
    const body = example();
    const claims = body.credentials.attestation[0].claims;
    if (kind === undefined) delete claims.declaration_kind;
    else claims.declaration_kind = kind;
    assert.equal(render(body), false);
    assert.ok(panel.hidden && children.length === 0);
  }
});

test('requires a released, trusted, holder-bound result for this presentation', () => {
  const {panel, children, render} = setup();
  for (const change of [
    b => b.status = 'failed', b => b.continuation_status = 'pending', b => b.continuation_status = 'expired',
    b => b.presentation_id = 'other', b => b.verifier = 'other', b => b.presentation_configuration_id = 'other',
    b => b.verification.dcql = 'invalid', b => delete b.verification.holder_binding,
    (b, c) => delete c.verification.holder_binding, (b, c) => c.verification.issuer_signature = 'invalid',
    (b, c) => c.sd_jwt.trust_mode = 'insecure_test', (b, c) => c.verification.issuer_trust = 'unanchored_test_mode',
    (b, c) => c.verification.warnings = [{}], (b, c) => c.vct += '-wrong', (b, c) => c.format = 'mso_mdoc',
    (b, c) => b.credentials.attestation.push(c), (b, c) => delete c.claims.author.given_name,
    (b, c) => c.claims.author = 'Alex', (b, c) => delete c.claims.declared_at,
  ]) {
    const body = example();
    assert.equal(render(body), true);
    change(body, body.credentials.attestation[0]);
    assert.equal(render(body), false, String(change));
    assert.ok(panel.hidden && children.length === 0);
  }
});
