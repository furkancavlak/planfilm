// Run by tests/test_web_security.py: node tests/web_security.mjs <web/plan.js> <examples/avlu.json>
// Imports plan.js as an ES module (no DOM, no dependencies) and checks what reaches markup.
// Prints "ok" and exits 0, or throws (non-zero exit) with the failing case.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const [planJs, avluJson] = process.argv.slice(2)
const ORIGIN = 'http://127.0.0.1:8871'
globalThis.location = {origin: ORIGIN}
const source = readFileSync(planJs, 'utf8')
const m = await import('data:text/javascript;base64,' + Buffer.from(source, 'utf8').toString('base64'))
const avlu = JSON.parse(readFileSync(avluJson, 'utf8').replace(/^\uFEFF/, ''))

// (a) The one URL check every src and href goes through.
const accept = [
  '/files/x.png', '/files/plan-0a1b2c3d4e5f6a7b.jpg', '/files/kat-1-edit-0123456789.mp4',
  '/files/x-photo.png', '/files/x.blend', '/files/x.glb',
  `blob:${ORIGIN}/1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed`,
]
const reject = [
  '/files/%2e%2e', '/files/%2E%2E/session.json', '/files/..', '/files/.', '/files/../app.js',
  '/files/..%2fapp.js', '/files/a/b.png', '/files/a\\b.png', '/files/', '/files',
  '/files/x.png?v=1', '/files/x.png#t', '/files/x.png?', '/files/x .png', '/files/x\n.png',
  ' /files/x.png', '/files/x.png ', '/files/\u015f.png', '/files/x\t.png', '/app.js', '/catalog/x.webp', 'files/x.png',
  'https://evil.example/render.png', '//evil.example/files/x.png', `${ORIGIN}/files/x.png`,
  'javascript:alert(1)', 'JAVASCRIPT:alert(1)', 'data:image/png;base64,AAAA', 'data:text/html,<b>',
  'blob:https://evil.example/1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed', `blob:${ORIGIN}`, `blob:${ORIGIN}/`,
  `blob:${ORIGIN}/../x`, `blob:${ORIGIN}/a?b`, `blob:${ORIGIN}.evil.example/id`,
  '', null, undefined, 7, {}, ['/files/x.png'], {toString: () => '/files/x.png'}, '/files/' + 'a'.repeat(3000),
]
for (const v of accept) assert.equal(m.mediaURL(v), v, 'should accept ' + JSON.stringify(v))
for (const v of reject) assert.equal(m.mediaURL(v), '', 'should reject ' + String(JSON.stringify(v)))
const png = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=='
assert.equal(m.pngData(png), png)
for (const v of ['data:image/jpeg;base64,/9j/4AAQ', 'data:image/svg+xml;base64,PHN2Zz4=', 'data:text/html;base64,PGI+',
  'data:image/png;base64,<svg>', 'data:image/png,abc', ' data:image/png;base64,AAAA', '/files/x.png', 7, null])
  assert.equal(m.pngData(v), '', 'pngData should reject ' + JSON.stringify(v))

// (b) A hostile plan produces nothing a benign plan does not.
const render = (floor, ui) => {
  const svg = {innerHTML: '', clientWidth: 1000, clientHeight: 660}
  m.draw(svg, floor, {width: 1000, height: 660, zoom: 1, dx: 0, dy: 0, bounds: m.bbox(floor), ...ui})
  return svg.innerHTML
}
const shape = html => {
  const tags = new Set(), attrs = new Set()
  for (const [, tag, rest] of html.matchAll(/<\/?([^\s/>]+)([^>]*)>/g)) {
    tags.add(tag.toLowerCase())
    for (const [, name] of rest.matchAll(/([^\s=]+)=/g)) attrs.add(name.toLowerCase())
  }
  return {tags, attrs}
}
const floor = avlu.floors[0]
const benignUi = {labels: true, dims: true, source: true, url: '/files/plan-ab.png', lower: true, underlay: floor,
  patternPrefix: 'import-', sketch: {rect: [1, 2, 3, 4]}, selected: {type: 'rooms', index: 0},
  flagged: [0], marked: [0], look: {floor: ['#aabbcc', '#112233'], walls: '#ffeedd'}}
const benign = render({...floor, source_box: [0, 0, 800, 600], px_per_m: 50}, benignUi)

const X = '"><script>alert(1)</script><img src=x onerror=alert(1)>'
const hostile = JSON.parse(JSON.stringify(floor))
hostile.rooms.forEach((r, i) => { r.name = X + i; r.kind = X; r.rect = [X, NaN, '3" onload="x', Infinity] })
hostile.rooms.push(JSON.parse('{"__proto__":{"polluted":"' + 'x\\" onload=\\"y' + '"},"name":"Oda 9","kind":"other","rect":[1,1,2,2]}'))
hostile.items.forEach(it => { it.kind = X; it.rotation = '0) scale(9)" onclick="x'; it.rect = [X, 1, 'NaN', -Infinity] })
hostile.walls = hostile.walls.map(w => [X, w[1], NaN, Infinity, '0.2" onmouseover="x'])
hostile.walls.push({0: 1, length: 5})
hostile.openings.forEach(o => { o.width = X; o.offset = '1"/><foreignObject>'; o.origin = X; o.kind = X })
hostile.openings.push({wall: 999, kind: 'door', width: 1, offset: 1}, {wall: '0', kind: 'door', width: 1, offset: 1},
  {wall: -1, kind: 'door', width: 1, offset: 1}, {wall: 1.5, kind: 'door', width: 1, offset: 1}, null)
hostile.parapets = ['0"><x', 0, X]
hostile.source_box = [X, '1', NaN, {}]
hostile.px_per_m = '50"><x'
const hostileUi = {...benignUi, patternPrefix: '"><script>x</script>', url: 'javascript:alert(1)',
  sketch: {rect: [X, '2"><x', NaN, Infinity], line: [X]}, dx: '5"><x', dy: X, zoom: X, width: X, height: '660"',
  bounds: [X, '0', NaN, Infinity], underlay: {walls: [[X, '1"><x', NaN, 2, 0.2]]},
  look: {floor: [X, '#12345g', '#aabbcc'], walls: 'red;"><x'}, flagged: [X, 0], marked: ['0']}
const cases = [
  ['hostile plan, hostile ui', hostile, hostileUi],
  ['hostile plan, benign ui', hostile, benignUi],
  ['benign plan, hostile ui', floor, hostileUi],
  ['old string sketch', floor, {...benignUi, sketch: '<script>alert(1)</script>'}],
  ['blob from another origin', floor, {...benignUi, url: 'blob:https://evil.example/1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed'}],
  ['traversal url', floor, {...benignUi, url: '/files/../app.js'}],
]
const allowed = shape(benign)
for (const [label, plan, ui] of cases) {
  const html = render(plan, ui)
  assert.ok(html.length > 0, label + ': empty')
  assert.doesNotMatch(html, /<script/i, label)
  assert.doesNotMatch(html, /javascript:|evil\.example|\/files\/\.\./i, label)
  const {tags, attrs} = shape(html)
  for (const t of tags) assert.ok(allowed.tags.has(t), `${label}: new element <${t}>`)
  for (const a of attrs) assert.ok(allowed.attrs.has(a), `${label}: new attribute ${a}`)
  for (const a of attrs) assert.ok(!a.startsWith('on'), `${label}: event attribute ${a}`)
  // Markup in names stays text: no raw < or > outside the tags draw() writes.
  assert.doesNotMatch(html.replace(/<\/?[^\s/>]+[^<>]*>/g, ''), /[<>]/, label)
}
const named = JSON.parse(JSON.stringify(floor))
named.rooms.forEach(r => { r.name = X })
const shown = render(named, benignUi)
assert.match(shown, /&#60;script&#62;/, 'room names are shown escaped')
assert.deepEqual(shape(shown).tags, shape(render(floor, benignUi)).tags, 'names add no elements')
assert.equal(Object.prototype.polluted, undefined)

// (c) The bundled example draws, completely and the same way twice.
for (const ui of [{}, {labels: true, dims: true}, {compact: true, labels: true, width: 600, height: 400},
  {zoom: 2.5, dx: 40, dy: -20, selected: {type: 'walls', index: 1}}]) {
  const a = render(floor, ui), b = render(floor, ui)
  assert.equal(a, b, 'draw is deterministic')
  const count = type => (a.match(new RegExp(`data-type="${type}"`, 'g')) || []).length
  assert.equal(count('walls'), floor.walls.length)
  assert.equal(count('rooms'), floor.rooms.length)
  assert.equal(count('items'), floor.items.length)
  assert.equal(count('openings'), floor.openings.length)
  if (ui.labels) for (const room of new Set(floor.rooms.map(r => r.name)))
    assert.ok(a.includes(m.escape(room).slice(0, 4)), 'label for ' + room)
}
console.log('ok')
