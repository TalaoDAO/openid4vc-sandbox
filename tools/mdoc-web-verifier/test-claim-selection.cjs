const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const inputs = {};
const context = vm.createContext({
  console: { log() {}, warn() {} }, AbortController, AbortSignal,
  TextEncoder, TextDecoder, setTimeout, clearTimeout,
  document: {
    getElementById() { return null; },
    querySelectorAll(selector) {
      const name = selector.match(/name="([^"]+)"/)[1];
      return inputs[name] || [];
    },
  },
});
context.window = context;
context.self = context;
for (const file of ['cbor.min.js', 'request-builder.js'])
  vm.runInContext(fs.readFileSync(path.join(__dirname, 'js', file), 'utf8'), context);
const field = (obj, key) => obj instanceof Map ? obj.get(key) : obj[key];
// Cross-realm Maps need duck typing.
const get = (obj, key) => typeof obj?.get === 'function' ? obj.get(key) : obj[key];
const keys = obj => typeof obj?.keys === 'function' ? [...obj.keys()] : Object.keys(obj);
async function decode() {
  const request = context.cbor.decode(await context.RequestBuilder.buildRequestByType());
  return get(request, 'docRequests').map(dr => context.cbor.decode(get(dr, 'itemsRequest').value));
}
const input = (value, namespace) => ({ value, dataset: { namespace } });
async function main() {
  assert.equal(context.RequestBuilder.getSelectedRequestTypes().length, 0);
  await assert.rejects(context.RequestBuilder.buildRequestByType(), /Select at least/);
  inputs.pidClaim = [input('given_name', 'eu.europa.ec.eudi.pid.1')];
  assert.equal(context.RequestBuilder.getSelectedRequestTypes().length, 0);
  inputs.requestType = [{ value: 'pid_selected' }];
  let docs = await decode();
  assert.equal(docs.length, 1);
  assert.deepEqual(keys(get(get(docs[0], 'nameSpaces'), 'eu.europa.ec.eudi.pid.1')), ['given_name']);
  assert.equal(get(get(get(docs[0], 'nameSpaces'), 'eu.europa.ec.eudi.pid.1'), 'given_name'), false);
  inputs.photoidClaim = [input('portrait', 'org.iso.23220.1'), input('person_id', 'org.iso.23220.photoid.1'), input('dg1', 'org.iso.23220.datagroups.1')];
  inputs.mdlClaim = [input('driving_privileges', 'org.iso.18013.5.1')];
  inputs.requestType = ['pid_selected', 'photoid_selected', 'mdl_selected'].map(value => ({ value }));
  docs = await decode();
  assert.equal(docs.length, 3);
  const photo = docs.find(d => get(d, 'docType') === 'org.iso.23220.photoid.1');
  const namespaces = get(photo, 'nameSpaces');
  assert.equal(keys(namespaces).length, 3);
  assert.deepEqual(keys(get(namespaces, 'org.iso.23220.1')), ['portrait']);
  const mdl = docs.find(d => get(d, 'docType') === 'org.iso.18013.5.1.mDL');
  assert.deepEqual(keys(get(get(mdl, 'nameSpaces'), 'org.iso.18013.5.1')), ['driving_privileges']);
  inputs.photoidClaim = [];
  inputs.pidClaim = [];
  await assert.rejects(context.RequestBuilder.buildRequestByType(), /Select at least one claim/);
  inputs.requestType = [{ value: 'mdl_selected' }];
  docs = await decode();
  assert.equal(docs.length, 1);
  inputs.mdlClaim = [];
  await assert.rejects(context.RequestBuilder.buildRequestByType(), /Select at least/);
  inputs.requestType = [{ value: 'age_verify_selected' }];
  await assert.rejects(context.RequestBuilder.buildRequestByType(), /Select at least one claim/);
  inputs.ageClaim = [input('age_over_18', 'eu.europa.ec.av.1')];
  docs = await decode();
  assert.equal(docs.length, 1);
  assert.equal(get(docs[0], 'docType'), 'eu.europa.ec.av.1');
  assert.deepEqual(keys(get(get(docs[0], 'nameSpaces'), 'eu.europa.ec.av.1')), ['age_over_18']);
  inputs.requestType = [];
  inputs.employeeClaim = [input('employee_id', 'com.openid4vc-hub.employee.1'), input('portrait', 'com.openid4vc-hub.employee.1')];
  assert.equal(context.RequestBuilder.getSelectedRequestTypes().length, 0);
  inputs.requestType = [{ value: 'employee_selected' }];
  docs = await decode();
  assert.equal(docs.length, 1);
  assert.equal(get(docs[0], 'docType'), 'com.openid4vc-hub.employee.1');
  assert.deepEqual(keys(get(get(docs[0], 'nameSpaces'), 'com.openid4vc-hub.employee.1')), ['employee_id', 'portrait']);
  assert.equal(get(get(get(docs[0], 'nameSpaces'), 'com.openid4vc-hub.employee.1'), 'portrait'), false);
  assert.equal(get(get(get(docs[0], 'nameSpaces'), 'com.openid4vc-hub.employee.1'), 'employee_id'), false);
  inputs.requestType = [{ value: 'employee_selected' }, { value: 'age_verify_selected' }];
  assert.equal((await decode()).length, 2);
  inputs.employeeClaim = [];
  await assert.rejects(context.RequestBuilder.buildRequestByType(), /Select at least one claim/);
  inputs.requestType = [];
  assert.equal(context.RequestBuilder.getSelectedRequestTypes().length, 0);
  console.log('PASS: document opt-in, empty defaults, exact claims, Photo ID namespaces, combined request, empty-claim rejection');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
