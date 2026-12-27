// Run by tests/test_web_numbers.py: node tests/web_numbers.mjs <web/plan.js>
// Checks how typed metres are read and shown. Prints "ok" and exits 0, or throws.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'

globalThis.location = {origin: 'http://127.0.0.1:8871'}
Object.defineProperty(globalThis, 'navigator', {value: {language: 'tr-TR'}})
const buttons = new Map(['tr', 'en'].map(code=>[code,{setAttribute() {}, focus() {}}]))
const values = new Map()
const root = {dataset: {}}
const marker = {data: 't common.interface.language', replaceWith(node) { this.node = node }}
globalThis.NodeFilter = {SHOW_COMMENT: 128}
globalThis.document = {
  documentElement: root,
  getElementById: id => buttons.get(id.slice(-2)),
  createTreeWalker: () => ({
    currentNode: marker,
    nextNode() { return !this.moved && (this.moved = true) }
  }),
  createTextNode: () => ({isConnected: true}),
  querySelectorAll: () => [],
  dispatchEvent() {}
}
globalThis.localStorage = {
  getItem: key => values.get(key),
  setItem: (key, value) => values.set(key, value)
}
globalThis.window = {addEventListener() {}}
globalThis.fetch = async path => ({
  ok: true,
  json: async () => JSON.parse(readFileSync(new URL('../web' + path, import.meta.url), 'utf8'))
})
const {decimal, typed, roomName} = await import(pathToFileURL(process.argv[2]).href)
const {localized, requestHeaders} = await import('../web/lang.js')

for (const [text, value] of [['17,20', 17.2], ['17.20', 17.2], ['17', 17], [' 12,5 ', 12.5], ['12,', 12],
  [',5', .5], ['0', 0], ['-1,25', -1.25], ['+3', 3], [90, 90], [2.75, 2.75]])
  assert.equal(decimal(text), value, 'should read ' + JSON.stringify(text))
// Two separators could mean 1234.5 or 1.2345, so they are refused instead of guessed.
for (const text of ['', ' ', ',', '-', 'abc', '12 m', '1.234,5', '1,234.5', '1,2,3', '17 20', '1e3', '0x10', 'Infinity', null, undefined])
  assert.ok(Number.isNaN(decimal(text)), 'should refuse ' + JSON.stringify(text))
for (const value of [17.2, 12, -1.25, .05, 3.0500000000000003]) assert.equal(decimal(typed(value)), value)
assert.equal(typed(17.2), '17,2')
assert.equal(typed(undefined), '')
assert.equal(root.lang, 'tr')
assert.equal(marker.node.data, 'Arayüz dili')
const room = {kind: 'living', name: 'Salon'}
const custom = {kind: 'living', name: 'Bizim salon'}
const api = localized({message: 'Tamam', _language: ['tr', [[['message'], 'Done']]]})
assert.equal(api.message, 'Tamam')
await buttons.get('en').onclick()
assert.equal(root.lang, 'en')
assert.equal(typed(17.2), '17.2')
assert.equal(roomName(room), 'Living room')
assert.equal(room.name, 'Salon')
assert.equal(roomName(custom), custom.name)
assert.equal(api.message, 'Done')
assert.equal(values.get('planfilm-language'), 'en')
assert.equal(requestHeaders()['X-PlanFilm-Lang'], 'en')
console.log('ok')
