// Run with: node tools/mdoc-web-verifier/test-ble-selection.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const context = vm.createContext({
  console, atob, TextDecoder, TextEncoder, AbortController, AbortSignal,
  setTimeout, clearTimeout,
});
context.window = context;
context.self = context;
for (const file of ['cbor.min.js', 'device-engagement.js']) {
  vm.runInContext(fs.readFileSync(path.join(__dirname, 'js', file), 'utf8'), context);
}
const qr = 'mdoc:owBjMS4wAYIB2BhYS6QBAiABIVggOPVKdJzTfxsp0IuYKPuPQE2uUmImuve5wmREVKZ6OPQiWCBoDbXSnzpWVyRq5nZJYa1TZTeuZAx12ZCrB4FAWsXtZAKBgwIBpAH1C1Bft3BtmZ1K05uAfmAiN9MxAPUKUBHlYFQDFEzDg-FEDUGMJ6g';
context.qr = qr;
assert.equal(vm.runInContext('DeviceEngagement.parseMdocUriAndDE(qr).uuid', context),
  '11e56054-0314-4cc3-83e1-440d418c27a8');
vm.runInContext(`
  const central = new Uint8Array(16).fill(1);
  const peripheral = new Uint8Array(16).fill(2);
  const select = (options) => DeviceEngagement.tryExtractBleOptions(
    new Map([[2, [[2, 1, options]]]])
  );
`, context);
for (const entries of [
  '[[1,true],[11,central],[0,true],[10,peripheral]]',
  '[[0,true],[10,peripheral],[1,true],[11,central]]',
]) {
  assert.equal(vm.runInContext(`select(new Map(${entries})).uuidBytes[0]`, context), 2);
}
assert.throws(() => vm.runInContext(
  'select(new Map([[0,false],[1,true],[11,central]]))', context), /incompatible/);
assert.throws(() => vm.runInContext(
  'select(new Map([[0,true],[10,new Uint8Array(15)]]))', context), /Invalid BLE/);
assert.equal(vm.runInContext(`
  DeviceEngagement.tryExtractBleOptions(new Map([[2, [
    [2,1,new Map([[0,false],[1,true],[11,central]])],
    [2,1,new Map([[0,true],[10,peripheral]])]
  ]]])).uuidBytes[0]
`, context), 2);
console.log('PASS: supplied QR, both field orders, central-only rejection, invalid UUID, multiple methods');
