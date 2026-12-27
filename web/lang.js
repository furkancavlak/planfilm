const storage = 'planfilm-language'
const available = ['tr', 'en']
const hasPage = typeof document !== 'undefined'
const locale = {tr: 'tr-TR', en: 'en-GB'}
const plurals = new Intl.PluralRules(locale.en)

function preferred() {
  if (!hasPage) return 'tr'
  try {
    const saved = localStorage.getItem(storage)
    if (available.includes(saved)) return saved
  } catch { /* Storage can be disabled. */ }
  return navigator.language.toLowerCase().startsWith('tr') ? 'tr' : 'en'
}

export let language = preferred()
const catalogs = {}

async function load(lang) {
  if (catalogs[lang]) return
  const response = await fetch('/lang/' + lang + '.json')
  if (!response.ok) throw new Error('Language catalog unavailable')
  catalogs[lang] = await response.json()
}

function fill(template, values) {
  return template.replace(/\{(\w+)\}/g, (match, key) =>
    Object.hasOwn(values, key) ? String(values[key]) : match)
}

export function t(id, values = {}, lang = language) {
  return fill(catalogs[lang]?.[id] ?? catalogs.tr?.[id] ?? '', values)
}

export function format(value, options = {maximumFractionDigits: 2}) {
  return value.toLocaleString(locale[language], options)
}

export function tn(id, count, values = {}) {
  const template = catalogs[language]?.[id] ?? catalogs.tr?.[id] ?? ''
  const text = typeof template === 'string' ? template : template[plurals.select(count)]
  return fill(text, {count: format(count), ...values})
}

export function decimalText(value) {
  const text = String(value ?? '')
  return language === 'tr' ? text.replace('.', ',') : text
}

export function labels(ids) {
  const result = {}
  for (const [key, id] of Object.entries(ids)) {
    Object.defineProperty(result, key, {get: () => t(id), enumerable: true})
  }
  return result
}

export function onLanguage(callback) {
  document.addEventListener('planfilm-language', callback)
}

export function requestHeaders(headers = {}) {
  return {...headers, 'X-PlanFilm-Lang': language}
}

// A sibling value supplied by Studio lets an already-open preview change languages in place.
export function localized(data) {
  if (!data || typeof data !== 'object' || !Array.isArray(data._language)) return data
  const [lang, values] = data._language
  delete data._language
  for (const [path, alternate] of values) {
    const key = path.at(-1)
    const owner = path.slice(0, -1).reduce((parent, segment) => parent[segment], data)
    const original = owner[key]
    Object.defineProperty(owner, key, {enumerable: true, configurable: true,
      get: () => language === lang ? original : alternate,
      set(value) { Object.defineProperty(owner, key, {value, writable: true,
        enumerable: true, configurable: true}) }})
  }
  return data
}

const staticText = []
const attributes = ['aria-label', 'alt', 'title', 'placeholder', 'wizard', 'document']

function bindStatic() {
  const walk = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_COMMENT)
  const markers = []
  while (walk.nextNode()) if (walk.currentNode.data.startsWith('t ')) markers.push(walk.currentNode)
  for (const marker of markers) {
    const id = marker.data.slice(2)
    const node = document.createTextNode('')
    marker.replaceWith(node)
    staticText.push(() => { if (node.isConnected) node.data = t(id) })
  }
  for (const attr of attributes) {
    for (const el of document.querySelectorAll('[data-t-' + attr + ']')) {
      const id = el.getAttribute('data-t-' + attr)
      if (attr === 'document') staticText.push(() => { document.title = t(id) })
      else staticText.push(() => el.setAttribute(attr === 'wizard' ? 'data-title' : attr, t(id)))
    }
  }
}

function paintStatic() {
  document.documentElement.lang = language
  for (const paint of staticText) paint()
  for (const code of available) {
    document.getElementById('language-' + code).setAttribute('aria-pressed',
      String(code === language))
  }
}

if (hasPage) {
  const initial = language
  try { await Promise.all([...new Set(['tr', initial])].map(load)) }
  catch {
    language = initial === 'en' ? 'tr' : 'en'
    await load(language)
  }
  bindStatic()
  paintStatic()
  async function select(next, remember) {
    if (!available.includes(next) || next === language) return
    try {
      await load(next)
      language = next
      if (remember) {
        try { localStorage.setItem(storage, next) } catch { /* Keep this tab usable. */ }
      }
      paintStatic()
      document.dispatchEvent(new Event('planfilm-language'))
    } catch {
      // Keep the current language when a catalog cannot be loaded.
    }
  }
  for (const code of available) {
    const button = document.getElementById('language-' + code)
    button.onclick = async () => {
      await select(code, true)
      button.focus()
    }
  }
  window.addEventListener('storage', event => {
    if (event.key === storage) select(event.newValue, false)
  })
  document.documentElement.dataset.localized = ''
}
