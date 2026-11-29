/**
 * Host half of the DSH plugin.
 *
 * Registers a small set of loopback-only routes that serve the four-step
 * wizard. The wizard is static HTML + JS; all computation happens in the
 * browser, so this half never reads user data and never spawns a process.
 *
 * Boot safety: every registration is guarded. An external plugin that throws
 * during apply can take down the whole web shell, so a missing service means
 * "log and skip", never "throw".
 */

import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'industrial-skills'

/** The web server must be up before the routes can be mounted. */
export const inject = ['webServer']

const WIZARD_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'wizard')
const PREFIX = '/api/industrial-skills'

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.svg': 'image/svg+xml'
}

const FILES = {
  '/': ['wizard.html', '.html'],
  '/wizard.js': ['wizard.js', '.js'],
  '/data.js': ['data.js', '.js'],
  '/vib.js': ['vib.js', '.js']
}

/** Only a browser on this machine may read these files. */
function isLoopback(req) {
  const addr = req.socket && req.socket.remoteAddress
  if (!['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(addr)) return false
  const host = req.headers && req.headers.host
  if (typeof host !== 'string') return false
  if (req.headers['sec-fetch-site'] === 'cross-site') return false
  try {
    const u = new URL('http://' + host)
    return ['127.0.0.1', 'localhost', '[::1]'].includes(u.hostname)
  } catch {
    return false
  }
}

async function serve(req, res, entry) {
  if (!isLoopback(req)) {
    res.writeHead(403, { 'content-type': 'application/json; charset=utf-8' })
    res.end('{"ok":false,"error":"loopback only"}')
    return
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405); res.end(); return
  }
  try {
    let body = await readFile(join(WIZARD_DIR, entry[0]), 'utf8')
    if (entry[1] === '.html') {
      // Point the relative script tags at our loopback routes.
      body = body.replace(/src="(wizard\.js|data\.js|vib\.js)"/g,
        (_, name) => `src="${PREFIX}/${name}"`)
    }
    res.writeHead(200, {
      'content-type': MIME[entry[1]] || 'application/octet-stream',
      'cache-control': 'no-store',
      'referrer-policy': 'no-referrer',
      'x-content-type-options': 'nosniff'
    })
    res.end(req.method === 'HEAD' ? undefined : body)
  } catch (error) {
    res.writeHead(404, { 'content-type': 'application/json; charset=utf-8' })
    res.end(JSON.stringify({ ok: false, error: String(error && error.message || error) }))
  }
}

export function apply(ctx) {
  let disposers = []
  try {
    const server = ctx && ctx.webServer
    if (server && typeof server.register === 'function') {
      for (const [suffix, entry] of Object.entries(FILES)) {
        const path = suffix === '/' ? PREFIX : PREFIX + suffix
        disposers.push(server.register({
          kind: 'exact',
          path,
          handler: (req, res) => serve(req, res, entry)
        }))
      }
    } else {
      console.warn('[industrial-skills] webServer unavailable; wizard routes skipped')
    }
  } catch (error) {
    console.warn('[industrial-skills] route registration failed:', error)
  }

  try {
    if (ctx && ctx.systemPrompt && typeof ctx.systemPrompt.section === 'function') {
      disposers.push(ctx.systemPrompt.section({
        name: 'plugin:industrial-skills',
        order: 170,
        text: '本机已装工业工具台插件：设置页「工业工具台」可打开四步向导（选工具 → 填参数 → 本地体检 → 执行结果），覆盖制图诊断、振动诊断与 Skill 审计。数据只在本机浏览器里计算，不上传。'
      }))
    }
  } catch (error) {
    console.warn('[industrial-skills] prompt section skipped:', error)
  }

  // Returning a disposer keeps the routes from leaking on plugin reload.
  return () => {
    for (const dispose of disposers) {
      try { if (typeof dispose === 'function') dispose() } catch { /* ignore */ }
    }
  }
}
