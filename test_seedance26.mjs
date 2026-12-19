import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildDownloadHeaders,
  buildSeedance26Payload,
  generateSeedance26Video,
  parseCliArgs,
} from './seedance26.mjs'

test('validates duration, resolution, and frame/ref mutual exclusion', () => {
  assert.throws(() => buildSeedance26Payload({ prompt: 'x', duration: -1 }), /4\.\.30/)
  assert.throws(() => buildSeedance26Payload({ prompt: 'x', model: 'seedance-2.6-flash', resolution: '4k' }), /720p, 1080p/)
  assert.throws(() => buildSeedance26Payload({ prompt: 'x', lastFrame: 'https://example.com/end.png' }), /requires firstFrame/)
  assert.throws(
    () => buildSeedance26Payload({ prompt: 'x', firstFrame: 'https://example.com/a.png', images: ['https://example.com/b.png'] }),
    /mixing firstFrame\/lastFrame with images/
  )
  assert.throws(
    () =>
      buildSeedance26Payload({
        prompt: 'x',
        firstFrame: 'https://example.com/a.png',
        lastFrame: 'https://example.com/b.png',
        videoUrls: ['https://example.com/v.mp4'],
      }),
    /mixing firstFrame\/lastFrame with videoUrls/
  )

  const lone = buildSeedance26Payload({ prompt: 'x', firstFrame: 'https://example.com/a.png' })
  assert.deepEqual(lone.images, ['https://example.com/a.png'])
  assert.equal(lone.first_frame, undefined)
})

test('strips Bearer token from third-party CDN download URLs', () => {
  const trusted = buildDownloadHeaders('https://modelpop.dev/v1/media/o/x.mp4', 'sk-secret')
  assert.equal(trusted.Authorization, 'Bearer sk-secret')
  const external = buildDownloadHeaders('https://r2.external-cdn.net/x.mp4', 'sk-secret')
  assert.equal(external.Authorization, undefined)
})

test('recovers from ECONNRESET / AbortError during 15-min poll queue and enforces bounded timeout', async () => {
  let step = 0
  const mockFetch = async (_url, init) => {
    step++
    if (step === 1) {
      assert.equal(init.method, 'POST')
      return { ok: true, status: 200, text: async () => JSON.stringify({ id: 't_ok', status: 'queued' }) }
    }
    if (step === 2) {
      throw new TypeError('fetch failed: ECONNRESET')
    }
    return {
      ok: true,
      status: 200,
      text: async () => JSON.stringify({ id: 't_ok', status: 'completed', video_url: 'https://modelpop.dev/v1/media/o/t_ok.mp4' }),
    }
  }

  const out = await generateSeedance26Video({
    prompt: 'resilience test',
    apiKey: 'sk-test',
    pollIntervalMs: 1,
    timeoutMs: 2000,
    fetchImpl: mockFetch,
    sleepImpl: async () => {},
  })
  assert.equal(out.taskId, 't_ok')
  assert.equal(out.status, 'completed')

  await assert.rejects(
    () =>
      generateSeedance26Video({
        prompt: 'timeout test',
        apiKey: 'sk-test',
        pollIntervalMs: 5,
        timeoutMs: 15,
        fetchImpl: async () => ({ ok: true, status: 200, text: async () => JSON.stringify({ id: 't_slow', status: 'queued' }) }),
      }),
    (err) => err.name === 'TimeoutError'
  )
})

test('parses CLI --timeout flag in seconds to timeoutMs', () => {
  const cli = parseCliArgs(['--prompt', 'hello', '--timeout', '1800', '--resolution', '4k'])
  assert.equal(cli.timeoutMs, 1_800_000)
  assert.equal(cli.resolution, '4k')
})
