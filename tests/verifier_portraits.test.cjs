const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const code = fs.readFileSync('sandbox_data/static/js/verifier-portraits.js', 'utf8');
function setup(payload, ok = true) {
  function element(tag = 'div') {
    return {tag, style: {}, children: [], textContent: '', hidden: true,
      append(...children) {this.children.push(...children);},
      replaceChildren() {this.children = [];}};
  }
  const elements = Object.fromEntries(['verification-portraits', 'portrait-images', 'portrait-message']
    .map(id => [id, element()]));
  const calls = [];
  const context = {document: {getElementById(id) {return elements[id];}, createElement: element},
    fetch: async (...args) => {calls.push(args); return {ok, json: async () => payload};}};
  vm.createContext(context);
  vm.runInContext(code, context);
  return {elements, calls, show: context.showVerificationPortraits};
}
const portrait = {claim: 'pid.claims.portrait', src: 'data:image/png;base64,YQ==',
  width: 40, height: 60, bytes: 1200, format: 'JPEG2000', mime: 'image/jp2', converted: true};
test('renders image and original metadata from the protected preview endpoint', async () => {
  const s = setup({portraits: [portrait]});
  await s.show('/verifier/portraits/id');
  assert.equal(s.elements['verification-portraits'].hidden, false);
  assert.equal(s.calls[0][0], '/verifier/portraits/id');
  assert.equal(s.calls[0][1].cache, 'no-store');
  const [image, caption] = s.elements['portrait-images'].children[0].children;
  assert.equal(image.tag, 'img'); assert.equal(image.src, portrait.src);
  assert.equal(image.width, 40); assert.equal(image.height, 60);
  for (const text of ['JPEG2000', '40 × 60 pixels', '1200 bytes', 'preview converted to PNG']) {
    assert.ok(caption.textContent.includes(text));
  }
});
test('invalid remote or active-image sources never create an image', async () => {
  for (const src of ['https://other.example/picture', 'javascript:alert(1)', 'data:image/svg+xml;base64,YQ==']) {
    const s = setup({portraits: [{...portrait, src}]});
    await s.show('/verifier/portraits/id');
    assert.equal(s.elements['portrait-images'].children.length, 0);
    assert.match(s.elements['portrait-message'].textContent, /No supported portrait/);
  }
});
test('preview failure leaves the verified API data available', async () => {
  const s = setup({}, false);
  await s.show('/verifier/portraits/id');
  assert.match(s.elements['portrait-message'].textContent, /complete API response remain available/);
});
