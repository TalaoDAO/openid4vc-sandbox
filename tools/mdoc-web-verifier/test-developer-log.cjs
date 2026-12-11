const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

async function main() {
  const elements = {};
  const element = () => ({ children: [], listeners: {},
    appendChild(child) { this.children.push(child); },
    get firstChild() { return { remove: () => this.children.shift() }; },
    addEventListener(name, fn) { this.listeners[name] = fn; },
    replaceChildren() { this.children = []; }, click() {},
  });
  for (const id of ['devLog','downloadDevLog','clearDevLog']) elements[id] = element();
  let download;
  const stateEvents = [];
  const characteristics = new Map();
  let rxListener;
  const properties = { write: false, writeWithoutResponse: true, notify: true, indicate: false };
  const makeCharacteristic = uuid => ({ uuid, properties,
    async startNotifications() {}, async stopNotifications() {},
    addEventListener(name, fn) { rxListener = fn; }, removeEventListener() {},
    async writeValueWithoutResponse() {},
  });
  const service = { async getCharacteristic(uuid) {
    if (!characteristics.has(uuid)) characteristics.set(uuid, makeCharacteristic(uuid));
    return characteristics.get(uuid);
  }};
  const device = { name: 'Test Wallet', listeners: {},
    addEventListener(name, fn) { this.listeners[name] = fn; },
    gatt: { connected: false, async connect() { this.connected = true; return { async getPrimaryService() { return service; } }; },
      disconnect() { this.connected = false; device.listeners.gattserverdisconnected(); },
    },
  };
  const context = vm.createContext({ console, performance, setTimeout, clearTimeout, Blob,
    navigator: { userAgent: 'Test browser', platform: 'Test platform', bluetooth: { async requestDevice() { return device; } } },
    document: { getElementById: id => elements[id], createElement: element },
    URL: { createObjectURL(blob) { download = blob; return 'blob:test'; }, revokeObjectURL() {} },
    CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
  });
  context.window = context;
  context.isSecureContext = true;
  context.dispatchEvent = event => stateEvents.push(event.detail.connected);
  for (const file of ['developer-diagnostics.js','ble-transport.js'])
    vm.runInContext(fs.readFileSync(path.join(__dirname, 'js', file), 'utf8'), context);
  let received = 0;
  context.BLE.init({ logger() {}, onAssembled(data) { received = data.length; } });
  await context.BLE.connect('11e56054-0314-4cc3-83e1-440d418c27a8');
  await vm.runInContext('BLE.sendFragmented(new Uint8Array(45).fill(99), 20)', context);
  await rxListener({ target: { value: { buffer: Uint8Array.of(0, 9, 8, 7).buffer } } });
  assert.equal(received, 3);
  assert.equal(context.BLE.isConnected(), true);
  context.BLE.disconnect();
  assert.equal(context.BLE.isConnected(), false);
  assert.equal(stateEvents[0], true);
  assert.equal(stateEvents.at(-1), false);
  elements.downloadDevLog.listeners.click();
  const text = await download.text();
  for (const event of ['environment','ble.characteristic','ble.request_sent','ble.response_assembled','ble.disconnect'])
    assert.ok(text.includes(event), event);
  assert.ok(text.includes('"fragments":3'));
  assert.ok(!text.includes('[99,99'));
  assert.ok(elements.devLog.children.length > 5);
  elements.clearDevLog.listeners.click();
  assert.equal(elements.devLog.children.length, 1);
  console.log('PASS: displayed/downloaded diagnostics, GATT stages, fragmentation, response, disconnect, clear');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
