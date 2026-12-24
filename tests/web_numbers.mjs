// Run by tests/test_web_numbers.py: node tests/web_numbers.mjs <web/plan.js>
// Checks how typed metres are read and shown. Prints "ok" and exits 0, or throws.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

globalThis.location = {origin: 'http://127.0.0.1:8871'}
const source = readFileSync(process.argv[2], 'utf8')
const {decimal, typed} = await import('data:text/javascript;base64,' + Buffer.from(source, 'utf8').toString('base64'))

for (const [text, value] of [['17,20', 17.2], ['17.20', 17.2], ['17', 17], [' 12,5 ', 12.5], ['12,', 12],
  [',5', .5], ['0', 0], ['-1,25', -1.25], ['+3', 3], [90, 90], [2.75, 2.75]])
  assert.equal(decimal(text), value, 'should read ' + JSON.stringify(text))
// Two separators could mean 1234.5 or 1.2345, so they are refused instead of guessed.
for (const text of ['', ' ', ',', '-', 'abc', '12 m', '1.234,5', '1,234.5', '1,2,3', '17 20', '1e3', '0x10', 'Infinity', null, undefined])
  assert.ok(Number.isNaN(decimal(text)), 'should refuse ' + JSON.stringify(text))
for (const value of [17.2, 12, -1.25, .05, 3.0500000000000003]) assert.equal(decimal(typed(value)), value)
assert.equal(typed(17.2), '17,2')
assert.equal(typed(undefined), '')
console.log('ok')
