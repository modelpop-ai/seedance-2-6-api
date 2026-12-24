# Seedance 2.6 & 2.6-Flash Video API SDK & CLI (`seedance-2-6-api`)

Minimal, zero-dependency **Python** and **Node.js 18+** CLI & SDK for **ByteDance `seedance-2.6` (Native 4K `3840×2160` + Full Omni-Reference)** and companion **`seedance-2.6-flash`** over OpenAI-compatible `POST /v1/videos` (and BytePlus-compatible `/api/v3/contents/generations/tasks`) — **25%–31% below BytePlus international official rates on flagship `seedance-2.6`**, with deterministic per-output-second Omni-Reference pricing, `Idempotency-Key` 24h retry protection, and automatic **`$0` refunds on failed renders**.

- **Full Audited Comparison Guide (EN + ZH):** https://modelpop.dev/blog/seedance-2-6-vs-kling-4-5-api-pricing-guide-2026
- **Live Pricing & Calculator (`GET /api/pricing`):** https://modelpop.dev/pricing/seedance-2.6 · https://modelpop.dev/pricing/seedance-2.6-flash
- **30-Day Public `$0` Failure Refund Telemetry:** https://modelpop.dev/api/public/reliability
- **Open-Source Daily Pricing Tracker:** [modelpop-ai/benchmarks](https://github.com/modelpop-ai/benchmarks) · [Hugging Face Space](https://huggingface.co/spaces/modelpop-ai/multimodal-ai-api-pricing-2026)

---

## Live Audited Pricing Comparison (`2026-12-19` — 3 Days Post-Launch)

| Model | Mode | 720p | 1080p | Native 4K (`3840×2160`) | Savings vs BytePlus Official |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **`seedance-2.6`** *(ModelPop AI)* | Standard (no ref video) | **`$0.189/s`** (`$0.945/5s`) | **`$0.429/s`** (`$2.145/5s`) | **`$0.719/s`** (`$3.595/5s`) | **`-25%` to `-31%`** (`$0.253 / $0.622 / $1.011/s` official) |
| **`seedance-2.6`** *(ModelPop AI)* | **Omni-Ref w/ `video_urls` (`@Video1`)** | **`$0.319/s`** flat | **`$0.699/s`** flat | **`$1.29/s`** flat | Deterministic per-output-second rate (no dynamic input-video token surprises; `$0` audio fee) |
| **`seedance-2.6-flash`** *(companion tier)* | Standard (no ref video) | **`$0.119/s`** (`$0.595/5s`) | **`$0.269/s`** (`$1.345/5s`) | — | Companion tier (`-26%` to `-33%` vs BytePlus international official list `$0.160/$0.399/s`; `~16` 5s 720p clips per `$10`) |
| **`seedance-2.6-flash`** *(ModelPop AI)* | **Omni-Ref w/ `video_urls`** | **`$0.199/s`** flat | **`$0.449/s`** flat | — | Flat per-output-second rate; up to `10` imgs / `5` videos / `5` audios |

*`$0/month` subscription · `0%` top-up fee (`$5` min prepaid via Waffo Pancake MoR — Card / Apple Pay / Google Pay / Alipay / WeChat Pay & local wallets; consumed API credits are non-refundable, remaining unused prepaid balance refundable within 14 days) · 44.1 kHz stereo audio always included · **3-tier cross-site redundancy** & **100% true native resolution** (zero upscaling).*

---

## Copy-Ready `cURL` — Native `4K` & Omni-Reference `@Video1` (`POST /v1/videos`)

```bash
# 1. Native 4K (3840x2160) Text-to-Video with synchronized stereo audio ($0.719/s = $3.595 for 5s)
curl -sS -X POST https://modelpop.dev/v1/videos \
  -H "Authorization: Bearer $MODELPOP_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: s26-4k-$(date +%s)" \
  -d '{
    "model": "seedance-2.6",
    "prompt": "Slow 35mm dolly-in on a ceramic espresso bar at dawn, steam curling in warm sunlight, soft cafe ambience and ceramic clink",
    "duration": 5,
    "resolution": "4k",
    "aspect_ratio": "16:9"
  }'

# 2. Omni-Reference (@Image1 + @Video1 camera transfer — deterministic flat per-output-second billing)
curl -sS -X POST https://modelpop.dev/v1/videos \
  -H "Authorization: Bearer $MODELPOP_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: s26-omni-$(date +%s)" \
  -d '{
    "model": "seedance-2.6",
    "prompt": "Preserve the exact camera orbit from @Video1 with the character from @Image1 walking through rain-slicked neon pavement, synchronized rain and footsteps",
    "duration": 6,
    "resolution": "1080p",
    "aspect_ratio": "16:9",
    "images": ["https://example.com/character.png"],
    "video_urls": ["https://example.com/orbit-ref.mp4"]
  }'
```

Poll `GET https://modelpop.dev/v1/videos/<id>` every `15` seconds (`>= 20 min` client timeout) until `status` is `completed`, then download `video_url` (or `GET /v1/videos/<id>/content`).

---

## Multi-Tier Queue Positioning (Why Flagship 2.6 Is 25%–31% Cheaper)

ModelPop's **`seedance-2.6`** & **`seedance-2.6-flash`** routes run on **3-tier cross-site redundancy** optimized for automated production video pipelines:
- **Typical render time:** **`~2.5–3 minutes`** on the fast pure T2V lane (`720p/1080p`), **`~5–15 minutes`** for native 4K, Omni-Reference `video_urls`, or evening peaks.
- **Best fit:** Automated video pipelines (n8n, ComfyUI, cron storyboards, ad batch rendering, YouTube/TikTok production) where saving 25%–31% per flagship clip matters far more than interactive sub-minute previews.
- **Built-in SDK defaults:** Polls every `15s` with a **`1200s` (20-minute) bounded timeout** (`--timeout` on both Python & Node CLIs), attaches `60s` per-request timeouts, retries transient `429/5xx`, socket timeouts, TCP resets (`ECONNRESET`), and non-JSON poll responses, attaches a deterministic `Idempotency-Key` (`24h` `$0` replay), and strips `Authorization: Bearer` on third-party CDN downloads.

---

## Built-In `$0` Pre-Flight Guardrails (Aligned 1:1 with Production MCP `v1.1.10`)

1. **Integer Duration Only (`4..30`):** Rejects fractional durations and `duration=-1` pre-flight (`$0` charged).
2. **Resolution Tier Guard:** Rejects `480p` on both 2.6 models and rejects `4k` on `seedance-2.6-flash` pre-flight (`$0` charged).
3. **Frame & Reference Mutual-Exclusion Guard:** Rejects `last_frame` without `first_frame`, rejects mixing `first_frame`/`last_frame` with `images`, rejects mixing `last_frame` with `video_urls`, and normalizes a lone `first_frame` into `images: [first_frame]` to match the gateway contract.
4. **Omni-Reference Asset Caps & HTTPS Guard:** Enforces `≤30` images / `≤10` videos / `≤10` audios on `seedance-2.6` (`≤10` / `≤5` / `≤5` on `seedance-2.6-flash`) and rejects inline `data:` base64 or non-HTTPS URLs pre-flight.

---

## Quick Start — Python (Zero Dependencies Beyond Stdlib)

```bash
export MODELPOP_API_KEY="sk-your-key"   # Create at https://modelpop.dev ($5 min prepaid)

# 1. Seedance 2.6 Native 4K (5s = $3.595 vs ~$5.05 BytePlus official)
python seedance26.py \
  --model seedance-2.6 \
  --prompt "Slow aerial 35mm dolly over misty cedar mountains at sunrise, golden volumetric rays, crisp mountain wind and distant birdsong" \
  --resolution 4k \
  --duration 5 \
  --ratio 16:9 \
  --out cedar_4k.mp4

# 2. Seedance 2.6 Omni-Reference with @Video1 motion reference + character image
python seedance26.py \
  --model seedance-2.6 \
  --prompt "Preserve the exact camera orbit from @Video1 with the cyberpunk courier from @Image1 walking through rain-slicked neon pavement, synchronized rain and footsteps" \
  --resolution 1080p \
  --duration 6 \
  --image "https://example.com/courier.png" \
  --video "https://example.com/orbit-ref.mp4" \
  --out courier_omni_1080p.mp4

# 3. Seedance 2.6-Flash 720p Batch Draft ($0.595 per 5s clip — ~16 clips per $10)
python seedance26.py \
  --model seedance-2.6-flash \
  --prompt "Macro studio turntable of a matte ceramic pour-over kettle pouring steaming coffee, warm morning light and gentle pouring sound" \
  --resolution 720p \
  --duration 5 \
  --out kettle_720p.mp4
```

## Quick Start — Node.js 18+ (Zero Dependencies)

```bash
export MODELPOP_API_KEY="sk-your-key"

node seedance26.mjs \
  --model seedance-2.6 \
  --prompt "Cinematic tracking shot inside a sunlit Tokyo vinyl listening bar, warm analog lighting and soft jazz ambience" \
  --resolution 1080p \
  --duration 6 \
  --ratio 16:9 \
  --out vinyl_bar_1080p.mp4
```

---

## Ecosystem Integrations (All MIT Open-Source)

- **Hosted Remote HTTP MCP (`https://modelpop.dev/mcp`, `v1.1.10` · `mcptry 100/100`, `#1` in Design & Creative) & npm Server:** https://github.com/modelpop-ai/modelpop-mcp-server
- **Agent Skills (`npx skills add modelpop-ai/skills`, `v1.2.3`):** https://github.com/modelpop-ai/skills
- **ComfyUI Manager (Official 1-Click Install, `v1.0.3`) & n8n Node (`v1.0.6`):** https://github.com/modelpop-ai/comfyui-modelpop · https://github.com/modelpop-ai/n8n-nodes-modelpop
- **Companion Zero-Dependency SDKs:** [`claude-opus-5-6-api`](https://github.com/modelpop-ai/claude-opus-5-6-api) · [`gpt-6-3-astra-api`](https://github.com/modelpop-ai/gpt-6-3-astra-api) · [`kling-4-5-api`](https://github.com/modelpop-ai/kling-4-5-api) · [`minimax-h3-api`](https://github.com/modelpop-ai/minimax-h3-api) · [`magi-2-api`](https://github.com/modelpop-ai/magi-2-api) · [`happywan-api`](https://github.com/modelpop-ai/happywan-api) · [`midjourney-rest-api`](https://github.com/modelpop-ai/midjourney-rest-api) · [`nano-banana-3-api`](https://github.com/modelpop-ai/nano-banana-3-api)

## Run Unit Tests (Zero External Dependencies)

```bash
python3 -m unittest discover -s . -p "test_*.py" -v
node --test test_seedance26.mjs
```

## License

MIT
