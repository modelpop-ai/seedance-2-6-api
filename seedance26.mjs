#!/usr/bin/env node
/**
 * Zero-dependency Node.js 18+ SDK & CLI for ByteDance Seedance 2.6 & 2.6-Flash via ModelPop AI (/v1/videos).
 */

import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import { fileURLToPath } from 'node:url'

const BASE_URL = (process.env.MODELPOP_BASE_URL || 'https://modelpop.dev').replace(/\/+$/, '')
const MODEL_RULES = {
  'seedance-2.6': { resolutions: new Set(['720p', '1080p', '4k']), maxImages: 30, maxVideos: 10, maxAudios: 10 },
  'seedance-2.6-flash': { resolutions: new Set(['720p', '1080p']), maxImages: 10, maxVideos: 5, maxAudios: 5 },
}
const DONE = new Set(['completed', 'succeeded', 'success', 'done'])
const FAIL = new Set(['failed', 'fail', 'failure', 'error', 'expired', 'cancelled', 'canceled'])
const TRANSIENT_STATUS = new Set([429, 500, 502, 503, 504])

export function isTrustedAuthUrl(targetUrl, baseUrl = BASE_URL) {
  try {
    const parsed = new URL(targetUrl)
    if (parsed.protocol !== 'https:') return false
    const host = parsed.hostname.toLowerCase().replace(/\.$/, '')
    const baseHost = new URL(baseUrl).hostname.toLowerCase().replace(/\.$/, '')
    return host === 'modelpop.dev' || host.endsWith('.modelpop.dev') || (Boolean(baseHost) && host === baseHost)
  } catch {
    return false
  }
}

export function buildDownloadHeaders(downloadUrl, apiKey, baseUrl = BASE_URL) {
  const headers = { 'User-Agent': 'seedance-2-6-api-node/1.1.0' }
  if (isTrustedAuthUrl(downloadUrl, baseUrl)) {
    headers.Authorization = `Bearer ${apiKey}`
  }
  return headers
}

function validateHttpsList(list, label, maxCount) {
  const clean = (list || []).map((u) => String(u || '').trim()).filter(Boolean)
  if (clean.length > maxCount) {
    throw new Error(`Too many ${label}: got ${clean.length}, max allowed is ${maxCount}.`)
  }
  for (const u of clean) {
    if (!/^https:\/\//i.test(u)) {
      throw new Error(`${label} must be public https:// URLs (got ${u.slice(0, 40)}).`)
    }
  }
  return clean
}

function buildRequestSignal(requestTimeoutMs) {
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function' && requestTimeoutMs > 0) {
    return AbortSignal.timeout(requestTimeoutMs)
  }
  return undefined
}

export function buildSeedance26Payload({
  prompt,
  model = 'seedance-2.6',
  duration = 5,
  resolution = '720p',
  aspectRatio = '16:9',
  firstFrame = '',
  lastFrame = '',
  images = [],
  videoUrls = [],
  audioUrls = [],
}) {
  const cleanModel = String(model || '').trim().toLowerCase()
  const rules = MODEL_RULES[cleanModel]
  if (!rules) {
    throw new Error(`Unsupported model "${model}". Expected seedance-2.6 or seedance-2.6-flash.`)
  }
  const cleanPrompt = String(prompt || '').trim()
  if (!cleanPrompt) throw new Error('Prompt is required.')
  if (!Number.isInteger(duration) || duration < 4 || duration > 30) {
    throw new Error(`${cleanModel} requires integer duration 4..30s (got ${duration}; -1 is disabled).`)
  }
  const cleanRes = String(resolution || '720p').trim().toLowerCase()
  if (!rules.resolutions.has(cleanRes)) {
    throw new Error(`${cleanModel} supports resolutions ${[...rules.resolutions].join(', ')} (got ${resolution}).`)
  }
  const cleanFirst = String(firstFrame || '').trim()
  const cleanLast = String(lastFrame || '').trim()
  if (cleanFirst && !/^https:\/\//i.test(cleanFirst)) throw new Error('firstFrame must be public https:// URL.')
  if (cleanLast && !/^https:\/\//i.test(cleanLast)) throw new Error('lastFrame must be public https:// URL.')

  const cleanImages = validateHttpsList(images, 'images', rules.maxImages)
  const cleanVideos = validateHttpsList(videoUrls, 'videoUrls', rules.maxVideos)
  const cleanAudios = validateHttpsList(audioUrls, 'audioUrls', rules.maxAudios)

  // Production backend mutual-exclusion rules (aligned 1:1 with ModelPop MCP v1.1.10)
  if (cleanLast && !cleanFirst) {
    throw new Error(`${cleanModel} requires firstFrame whenever lastFrame is provided.`)
  }
  if ((cleanFirst || cleanLast) && cleanImages.length > 0) {
    throw new Error(`${cleanModel} does not allow mixing firstFrame/lastFrame with images.`)
  }
  if (cleanLast && cleanVideos.length > 0) {
    throw new Error(`${cleanModel} does not allow mixing firstFrame/lastFrame with videoUrls.`)
  }

  const body = {
    model: cleanModel,
    prompt: cleanPrompt,
    duration,
    seconds: String(duration),
    resolution: cleanRes,
    generate_audio: true,
  }
  const cleanRatio = String(aspectRatio || '').trim()
  if (cleanRatio) body.aspect_ratio = cleanRatio
  if (cleanFirst && cleanLast) {
    body.first_frame = cleanFirst
    body.last_frame = cleanLast
  } else if (cleanFirst) {
    // Single firstFrame normalizes into images[] to match production gateway & MCP v1.1.10
    body.images = [cleanFirst]
  } else if (cleanImages.length) {
    body.images = cleanImages
  }
  if (cleanVideos.length) body.video_urls = cleanVideos
  if (cleanAudios.length) body.audio_urls = cleanAudios
  return body
}

function extractVideoUrl(obj) {
  if (!obj || typeof obj !== 'object') return ''
  for (const k of ['url', 'video_url', 'output_url']) {
    if (typeof obj[k] === 'string' && /^https:\/\//i.test(obj[k])) return obj[k]
  }
  for (const k of ['video', 'output', 'result', 'data', 'file']) {
    const found = extractVideoUrl(obj[k])
    if (found) return found
  }
  return ''
}

const defaultSleep = (ms) => new Promise((r) => setTimeout(r, ms))

export async function generateSeedance26Video(opts) {
  const fetchImpl = opts.fetchImpl || fetch
  const sleepImpl = opts.sleepImpl || defaultSleep
  const root = (opts.baseUrl || BASE_URL).replace(/\/+$/, '')
  const apiKey = (opts.apiKey || process.env.MODELPOP_API_KEY || '').trim()
  if (!apiKey) throw new Error('Set MODELPOP_API_KEY (create one at https://modelpop.dev).')

  const payload = buildSeedance26Payload(opts)
  const idemKey = opts.idempotencyKey || `s26-${crypto.randomBytes(8).toString('hex')}`
  const pollIntervalMs = opts.pollIntervalMs ?? 15_000
  const timeoutMs = opts.timeoutMs ?? 1_200_000
  const requestTimeoutMs = opts.requestTimeoutMs ?? 60_000

  let created = null
  let lastErr = null
  for (let attempt = 0; attempt < 3; attempt++) {
    let res
    try {
      res = await fetchImpl(`${root}/v1/videos`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${apiKey}`,
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'Idempotency-Key': idemKey,
          'User-Agent': 'seedance-2-6-api-node/1.1.0',
        },
        body: JSON.stringify(payload),
        signal: buildRequestSignal(requestTimeoutMs),
      })
    } catch (err) {
      lastErr = err
      if (attempt < 2) {
        await sleepImpl(Math.min(3000 * (attempt + 1), pollIntervalMs))
        continue
      }
      throw new Error(`Seedance 2.6 create network/timeout error after retries: ${err?.message || err}`)
    }

    const text = await res.text()
    try {
      const json = JSON.parse(text)
      if (!res.ok) {
        if (TRANSIENT_STATUS.has(res.status) && attempt < 2) {
          lastErr = new Error(`Transient HTTP ${res.status}`)
          await sleepImpl(Math.min(3000 * (attempt + 1), pollIntervalMs))
          continue
        }
        throw new Error(`HTTP ${res.status}: ${JSON.stringify(json)}`)
      }
      created = json
      break
    } catch (err) {
      if (err instanceof SyntaxError && TRANSIENT_STATUS.has(res.status) && attempt < 2) {
        lastErr = new Error(`Transient HTTP ${res.status} non-JSON`)
        await sleepImpl(Math.min(3000 * (attempt + 1), pollIntervalMs))
        continue
      }
      throw err
    }
  }
  if (!created) throw lastErr || new Error('Seedance 2.6 create failed.')

  const taskId = String(created.id || created.task_id || created?.data?.id || '').trim()
  if (!taskId) throw new Error(`Missing task id: ${JSON.stringify(created)}`)

  let state = created
  let lastStatus = String(state.status || state?.data?.status || 'submitted').toLowerCase()
  const deadline = Date.now() + timeoutMs

  while (Date.now() < deadline) {
    if (DONE.has(lastStatus)) {
      if (state.error) throw new Error(`Seedance 2.6 task ${taskId} returned error (auto $0 refunded): ${JSON.stringify(state)}`)
      return {
        model: payload.model,
        taskId,
        idempotencyKey: idemKey,
        status: lastStatus,
        videoUrl: extractVideoUrl(state) || `${root}/v1/videos/${taskId}/content`,
        raw: state,
      }
    }
    if (FAIL.has(lastStatus)) {
      throw new Error(`Seedance 2.6 task ${taskId} failed (auto $0 refunded): ${JSON.stringify(state)}`)
    }
    await sleepImpl(pollIntervalMs)
    let pollRes
    try {
      pollRes = await fetchImpl(`${root}/v1/videos/${taskId}`, {
        headers: { Authorization: `Bearer ${apiKey}`, Accept: 'application/json' },
        signal: buildRequestSignal(requestTimeoutMs),
      })
    } catch {
      // Transient TCP reset / ECONNRESET / single-request timeout during 5-15 min queue — keep polling until deadline
      continue
    }
    const pollText = await pollRes.text()
    if (TRANSIENT_STATUS.has(pollRes.status)) continue
    let parsedPoll
    try {
      parsedPoll = JSON.parse(pollText)
    } catch {
      continue
    }
    if (!pollRes.ok) throw new Error(`Poll HTTP ${pollRes.status}: ${JSON.stringify(parsedPoll)}`)
    state = parsedPoll
    lastStatus = String(state.status || state?.data?.status || '').toLowerCase()
  }

  const err = new Error(
    `Timed out after ${Math.round(timeoutMs / 1000)}s waiting for Seedance 2.6 task ${taskId} (lastStatus=${lastStatus}). Poll GET ${root}/v1/videos/${taskId} before retrying.`
  )
  err.name = 'TimeoutError'
  throw err
}

export function parseCliArgs(argv) {
  const get = (flag, fallback = '') => {
    const i = argv.indexOf(flag)
    return i >= 0 && i + 1 < argv.length ? argv[i + 1] : fallback
  }
  const getAll = (flag) => {
    const out = []
    for (let i = 0; i < argv.length - 1; i++) if (argv[i] === flag) out.push(argv[i + 1])
    return out
  }
  const timeoutSec = Number(get('--timeout', '1200'))
  return {
    prompt: get('--prompt'),
    model: get('--model', 'seedance-2.6'),
    duration: Number(get('--duration', '5')),
    resolution: get('--resolution', '720p'),
    aspectRatio: get('--ratio', '16:9'),
    firstFrame: get('--first-frame', ''),
    lastFrame: get('--last-frame', ''),
    images: getAll('--image'),
    videoUrls: getAll('--video'),
    audioUrls: getAll('--audio'),
    idempotencyKey: get('--idempotency-key', '') || undefined,
    timeoutMs: Number.isFinite(timeoutSec) && timeoutSec > 0 ? timeoutSec * 1000 : 1_200_000,
    out: get('--out', ''),
  }
}

const isMain = Boolean(process.argv[1]) && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)
if (isMain) {
  const cli = parseCliArgs(process.argv.slice(2))
  if (!cli.prompt) {
    console.error('Usage: node seedance26.mjs --prompt "..." [--model seedance-2.6|seedance-2.6-flash] [--duration 5] [--resolution 720p|1080p|4k] [--timeout 1200] [--out out.mp4]')
    process.exit(1)
  }
  const res = await generateSeedance26Video(cli)
  if (cli.out) {
    const dl = await fetch(res.videoUrl, {
      headers: buildDownloadHeaders(res.videoUrl, process.env.MODELPOP_API_KEY || '', BASE_URL),
      signal: buildRequestSignal(180_000),
    })
    if (!dl.ok) throw new Error(`Download failed HTTP ${dl.status}`)
    fs.writeFileSync(cli.out, Buffer.from(await dl.arrayBuffer()))
    res.savedFile = cli.out
  }
  const { raw: _raw, ...summary } = res
  console.log(JSON.stringify(summary, null, 2))
}
