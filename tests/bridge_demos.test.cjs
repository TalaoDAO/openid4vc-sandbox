const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const code = fs.readFileSync('sandbox_data/static/js/bridge-demos.js', 'utf8');
function setup(blocked = false) {
  const events = {}, timers = new Map(), intervals = new Map(), handlers = {};
  const popup = {closed: false, close() {this.closed = true;}};
  const status = {textContent: ''};
  const form = {addEventListener(name, cb) {handlers['form:' + name] = cb;}, querySelectorAll() {return [button];}, querySelector() {return button;}, parentElement: {querySelector() {return status;}}, dataset: {walletDemo: '/bridge-age-branded'}, elements: {mode: {}, flow: {}},
    removeAttribute(key) {delete this[key];}, submit() {this.submitted = {mode: this.elements.mode.value, flow: this.elements.flow.value, target: this.target};}};
  const button = {disabled: false, addEventListener(name, cb) {handlers[name] = cb;}};
  const window = {location: {origin: 'https://sandbox.example', assign(path) {this.assigned = path;}},
    open() {return blocked ? null : popup;}, addEventListener(name, cb) {events[name] = cb;}, removeEventListener(name) {delete events[name];},
    setTimeout(cb) {timers.set(1, cb); return 1;}, clearTimeout(id) {timers.delete(id);},
    setInterval(cb) {intervals.set(2, cb); return 2;}, clearInterval(id) {intervals.delete(id);}};
  const document = {querySelector() {return null;}, querySelectorAll() {return [form];}};
  vm.runInNewContext(code, {window, document, crypto: {getRandomValues(arr) {return arr.fill(42);}}, Uint8Array});
  return {window, form, button, handlers, events, popup, timers, intervals, status};
}
test('popup rejects wrong origin, source, flow and result path; accepts only correlated completion', () => {
  const s = setup(); s.handlers.click();
  const flow = s.form.submitted.flow, result = 'a'.repeat(43);
  const event = {origin: s.window.location.origin, source: s.popup, data: {type: 'wallet-demo-complete', flow, result}};
  for (const bad of [{...event, origin: 'https://attacker.example'}, {...event, source: {}},
    {...event, data: {...event.data, flow: 'bad'}}, {...event, data: {...event.data, result: '../callback'}}]) {
    s.events.message(bad); assert.equal(s.window.location.assigned, undefined);
  }
  s.events.message(event);
  assert.equal(s.window.location.assigned, '/bridge-age-branded/result/' + result);
  assert.equal(s.timers.size + s.intervals.size, 0);
  assert.equal(s.events.message, undefined);
});
test('blocked popup falls back to same-window POST', () => {
  const s = setup(true); s.handlers.click();
  assert.equal(s.form.submitted.mode, 'redirect'); assert.equal(s.form.submitted.flow, '');
  assert.equal(s.form.submitted.target, undefined);
});
test('closing and expiry remove listeners and re-enable the button', () => {
  for (const close of [true, false]) {
    const s = setup(); s.handlers.click();
    if (close) {s.popup.closed = true; s.intervals.get(2)();} else {s.timers.get(1)();}
    assert.equal(s.timers.size + s.intervals.size, 0); assert.equal(s.events.message, undefined);
    assert.equal(s.button.disabled, false); assert.ok(s.status.textContent);
  }
});

test('redirect form prevents duplicate submissions', () => {
  const s = setup(); let prevented = false;
  s.handlers['form:submit']({preventDefault() {prevented = true;}});
  assert.equal(s.button.disabled, true);
  s.handlers['form:submit']({preventDefault() {prevented = true;}});
  assert.equal(prevented, true);
  s.events.pageshow(); assert.equal(s.button.disabled, false);
});

test('each catalogue form has independent submission controls and status', () => {
  const pageshow = [];
  const forms = Array.from({length: 4}, () => {
    const status = {textContent: ''}, button = {disabled: false}, handlers = {};
    return {status, button, handlers, querySelector() {return null;},
      querySelectorAll() {return [button];}, parentElement: {querySelector() {return status;}},
      addEventListener(name, callback) {handlers[name] = callback;}};
  });
  vm.runInNewContext(code, {
    document: {querySelector() {return null;}, querySelectorAll() {return forms;}},
    window: {addEventListener(name, callback) {if (name === 'pageshow') pageshow.push(callback);}},
  });
  for (const [index, form] of forms.entries()) {
    let prevented = false;
    form.handlers.submit({preventDefault() {prevented = true;}});
    assert.equal(prevented, false);
    assert.equal(form.button.disabled, true);
    assert.ok(form.status.textContent);
    for (const other of forms.slice(index + 1)) {
      assert.equal(other.button.disabled, false);
      assert.equal(other.status.textContent, '');
    }
    form.handlers.submit({preventDefault() {prevented = true;}});
    assert.equal(prevented, true);
  }
  pageshow.forEach(callback => callback());
  assert.ok(forms.every(form => !form.button.disabled));
});
