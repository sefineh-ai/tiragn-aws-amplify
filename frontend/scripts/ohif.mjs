#!/usr/bin/env node
/**
 * Adds the OHIF Viewer v3 (FR-VIEW-01) to the built site at dist/ohif/.
 *
 * OHIF ships a prebuilt viewer in the @ohif/app npm package. Installing that package would pull
 * the whole OHIF monorepo's dependencies, so this script downloads only its tarball, pinned to
 * one version and checked against the registry's SHA-512 integrity, and copies the built files.
 * Then it:
 *   - moves the viewer from "/" to "/ohif/" (the bundles hard-code their public path);
 *   - leaves out what Tiragn does not use: the AI segmentation models (ort/, 136 MB), the
 *     microscopy viewer, and the service worker (no offline image cache on shared computers);
 *   - installs Tiragn's app-config.js (frontend/ohif/), which points OHIF at the DICOMweb proxy.
 * The tarball is cached in node_modules/.cache, so repeat builds do not download it again.
 */
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const VERSION = '3.13.18'
const INTEGRITY = 'sha512-jk3QWZeYnwuv38wXZfjhJ2NZrhNU23ESZ3TeBvCWRwGmsEkt6VUTHG6Nz8ELS+910Ls2RbaPCfWq2vUmHLO5EQ=='
const URL_ = `https://registry.npmjs.org/@ohif/app/-/app-${VERSION}.tgz`
const BASE = '/ohif/'
const SKIP = new Set(['ort', 'dicom-microscopy-viewer', 'sw.js', 'init-service-worker.js', 'google.js',
  'serve.json', '_redirects', 'app-config.js', 'silent-refresh.html', 'oidc-client.min.js'])

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const cache = join(root, 'node_modules', '.cache', 'ohif')
const tgz = join(cache, `app-${VERSION}.tgz`)
const out = join(root, 'dist', 'ohif')

const sri = (buf) => 'sha512-' + createHash('sha512').update(buf).digest('base64')

async function download() {
  mkdirSync(cache, { recursive: true })
  if (existsSync(tgz) && sri(readFileSync(tgz)) === INTEGRITY) return
  for (let attempt = 1; ; attempt++) {
    try {
      const res = await fetch(URL_)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const buf = Buffer.from(await res.arrayBuffer())
      if (sri(buf) !== INTEGRITY) throw new Error('integrity check failed')
      writeFileSync(tgz, buf)
      return
    } catch (e) {
      if (attempt >= 3) throw new Error(`could not download OHIF ${VERSION}: ${e.message}`)
      console.warn(`OHIF download failed (${e.message}); retrying`)
    }
  }
}

await download()
const work = join(cache, `extract-${VERSION}`)
rmSync(work, { recursive: true, force: true })
mkdirSync(work, { recursive: true })
execFileSync('tar', ['-xzf', tgz, '-C', work, 'package/dist'])
const dist = join(work, 'package', 'dist')

rmSync(out, { recursive: true, force: true })
mkdirSync(out, { recursive: true })
for (const name of readdirSync(dist)) {
  if (!SKIP.has(name)) cpSync(join(dist, name), join(out, name), { recursive: true })
}

// Public path: "/" → "/ohif/" in every bundle that sets it, and in the page.
let patched = 0
for (const name of readdirSync(out).filter((n) => n.endsWith('.js'))) {
  const file = join(out, name)
  const src = readFileSync(file, 'utf8')
  const next = src.replace('__webpack_require__.p = "/";', `__webpack_require__.p = "${BASE}";`)
  if (next !== src) { writeFileSync(file, next); patched++ }
}
for (const name of readdirSync(out).filter((n) => n.endsWith('.css'))) {
  const file = join(out, name)
  writeFileSync(file, readFileSync(file, 'utf8').replace(/url\(\/(?!\/)/g, `url(${BASE}`))
}
if (patched < 1) throw new Error('OHIF public path not found: check the bundle before changing VERSION')
let html = readFileSync(join(out, 'index.html'), 'utf8')
html = html
  .replace(/<script[^>]*init-service-worker\.js[^>]*><\/script>/g, '')
  .replaceAll('window.PUBLIC_URL="/"', `window.PUBLIC_URL="${BASE}"`)
  .replace(/(src|href)="\/(?!\/)/g, `$1="${BASE}`)
// OHIF is third-party code on our origin: it may contact only our site and the DICOMweb proxy, so it
// could not send anything stored in this browser (our radiologists' AI keys) elsewhere.
// The main page's policy is in csp.ts.
const dicomweb = (() => { try { return new URL(process.env.TIRAGN_DICOMWEB_URL ?? '').origin } catch { return '' } })()
const ohifCsp = [`connect-src 'self'${dicomweb ? ` ${dicomweb}` : ''}`, "object-src 'none'", "base-uri 'self'", "form-action 'self'"].join('; ')
html = html.replace(/<head>/i, `<head><meta http-equiv="Content-Security-Policy" content="${ohifCsp}">`)
if (!html.includes('Content-Security-Policy')) throw new Error('could not add the OHIF Content-Security-Policy')
writeFileSync(join(out, 'index.html'), html)
cpSync(join(root, 'ohif', 'app-config.js'), join(out, 'app-config.js'))
rmSync(work, { recursive: true, force: true })
console.log(`OHIF ${VERSION} added at ${BASE} (${patched} bundles re-based)`)
