#!/usr/bin/env python3
"""Zero-dependency Python SDK & CLI for ByteDance Seedance 2.6 & 2.6-Flash via ModelPop AI (/v1/videos)."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

DEFAULT_BASE_URL = "https://modelpop.dev"
ALLOWED_MODELS = {"seedance-2.6", "seedance-2.6-flash"}
MODEL_RULES: dict[str, dict[str, Any]] = {
    "seedance-2.6": {
        "resolutions": {"720p", "1080p", "4k"},
        "max_images": 30,
        "max_videos": 10,
        "max_audios": 10,
    },
    "seedance-2.6-flash": {
        "resolutions": {"720p", "1080p"},
        "max_images": 10,
        "max_videos": 5,
        "max_audios": 5,
    },
}
DONE_STATUSES = {"completed", "succeeded", "success", "done"}
FAIL_STATUSES = {"failed", "fail", "failure", "error", "expired", "cancelled", "canceled"}
TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


class TransientAPIError(RuntimeError):
    """Raised on retryable HTTP 429/5xx, socket/timeout disconnects, or non-JSON upstream responses."""


def is_trusted_auth_url(target_url: str, base_url: str = DEFAULT_BASE_URL) -> bool:
    """Return True ONLY when target_url is HTTPS on modelpop.dev or the configured base_url host."""
    parsed = urllib.parse.urlsplit(target_url)
    if parsed.scheme.lower() != "https":
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False
    base_host = (urllib.parse.urlsplit(base_url).hostname or "").strip().lower().rstrip(".")
    return host == "modelpop.dev" or host.endswith(".modelpop.dev") or (bool(base_host) and host == base_host)


def build_download_headers(download_url: str, api_key: str, base_url: str = DEFAULT_BASE_URL) -> dict[str, str]:
    """Attach Authorization Bearer ONLY for trusted ModelPop hosts (never leak keys to third-party CDNs)."""
    headers = {"User-Agent": "seedance-2-6-api-python/1.1.0"}
    if is_trusted_auth_url(download_url, base_url):
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _validate_https_urls(urls: list[str], label: str, max_count: int) -> list[str]:
    clean = [str(u).strip() for u in urls if str(u).strip()]
    if len(clean) > max_count:
        raise ValueError(f"Too many {label}: got {len(clean)}, max allowed is {max_count}.")
    for u in clean:
        if not u.lower().startswith("https://"):
            raise ValueError(f"{label} must be public https:// URLs (rejecting {u[:40]!r}).")
    return clean


def build_seedance26_payload(
    *,
    prompt: str,
    model: str = "seedance-2.6",
    duration: int = 5,
    resolution: str = "720p",
    aspect_ratio: str = "16:9",
    first_frame: str = "",
    last_frame: str = "",
    images: list[str] | None = None,
    video_urls: list[str] | None = None,
    audio_urls: list[str] | None = None,
) -> dict[str, Any]:
    clean_model = (model or "").strip().lower()
    if clean_model not in ALLOWED_MODELS:
        raise ValueError(f"Unsupported model {model!r}; expected one of {sorted(ALLOWED_MODELS)}.")
    rules = MODEL_RULES[clean_model]

    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        raise ValueError("Prompt must be non-empty.")
    if isinstance(duration, bool) or not isinstance(duration, int) or duration < 4 or duration > 30:
        raise ValueError(f"{clean_model} requires integer duration in 4..30 seconds (got {duration!r}; -1 is disabled).")

    clean_res = (resolution or "720p").strip().lower()
    if clean_res not in rules["resolutions"]:
        raise ValueError(
            f"{clean_model} supports resolutions {sorted(rules['resolutions'])} (got {resolution!r}; rejected at $0)."
        )

    clean_first = (first_frame or "").strip()
    clean_last = (last_frame or "").strip()
    if clean_first and not clean_first.lower().startswith("https://"):
        raise ValueError(f"first_frame must be a public https:// URL (got {clean_first[:40]!r}).")
    if clean_last and not clean_last.lower().startswith("https://"):
        raise ValueError(f"last_frame must be a public https:// URL (got {clean_last[:40]!r}).")

    extra_imgs = _validate_https_urls(images or [], "images", rules["max_images"])
    clean_videos = _validate_https_urls(video_urls or [], "video_urls", rules["max_videos"])
    clean_audios = _validate_https_urls(audio_urls or [], "audio_urls", rules["max_audios"])

    # Production backend mutual-exclusion rules (aligned 1:1 with ModelPop MCP v1.1.10)
    if clean_last and not clean_first:
        raise ValueError(f"{clean_model} requires first_frame whenever last_frame is provided.")
    if (clean_first or clean_last) and extra_imgs:
        raise ValueError(f"{clean_model} does not allow mixing first_frame/last_frame with images.")
    if clean_last and clean_videos:
        raise ValueError(f"{clean_model} does not allow mixing first_frame/last_frame with video_urls.")

    body: dict[str, Any] = {
        "model": clean_model,
        "prompt": clean_prompt,
        "duration": duration,
        "seconds": str(duration),
        "resolution": clean_res,
        "generate_audio": True,
    }
    clean_ratio = (aspect_ratio or "").strip()
    if clean_ratio:
        body["aspect_ratio"] = clean_ratio
    if clean_first and clean_last:
        body["first_frame"] = clean_first
        body["last_frame"] = clean_last
    elif clean_first:
        # Single first_frame normalizes into images[] to match production gateway & MCP v1.1.10
        body["images"] = [clean_first]
    elif extra_imgs:
        body["images"] = extra_imgs
    if clean_videos:
        body["video_urls"] = clean_videos
    if clean_audios:
        body["audio_urls"] = clean_audios
    return body


def extract_video_url(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    for k in ("url", "video_url", "output_url"):
        val = obj.get(k)
        if isinstance(val, str) and val.lower().startswith("https://"):
            return val
    for k in ("video", "output", "result", "data", "file"):
        found = extract_video_url(obj.get(k))
        if found:
            return found
    return ""


def _request_json(
    method: str,
    url: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": "seedance-2-6-api-python/1.1.0",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise TransientAPIError(f"Non-JSON response from {url}: {raw[:240]}") from exc
            if not isinstance(parsed, dict):
                raise TransientAPIError(f"Unexpected JSON type from {url}: {type(parsed).__name__}")
            return parsed
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if exc.code in TRANSIENT_HTTP_CODES:
            raise TransientAPIError(f"Transient HTTP {exc.code} on {method} {url}: {body[:300]}") from exc
        raise RuntimeError(f"HTTP {exc.code} on {method} {url}: {body[:500]}") from exc
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        raise TransientAPIError(f"Network/timeout error on {method} {url}: {exc}") from exc


def generate_seedance26_video(
    *,
    prompt: str,
    model: str = "seedance-2.6",
    duration: int = 5,
    resolution: str = "720p",
    aspect_ratio: str = "16:9",
    first_frame: str = "",
    last_frame: str = "",
    images: list[str] | None = None,
    video_urls: list[str] | None = None,
    audio_urls: list[str] | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    idempotency_key: str | None = None,
    poll_interval: float = 15.0,
    timeout_sec: float = 1200.0,
    request_fn=_request_json,
    sleep_fn=time.sleep,
) -> dict[str, Any]:
    key = (api_key or os.environ.get("MODELPOP_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("Set MODELPOP_API_KEY (create one at https://modelpop.dev).")
    root = (base_url or os.environ.get("MODELPOP_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    payload = build_seedance26_payload(
        prompt=prompt,
        model=model,
        duration=duration,
        resolution=resolution,
        aspect_ratio=aspect_ratio,
        first_frame=first_frame,
        last_frame=last_frame,
        images=images,
        video_urls=video_urls,
        audio_urls=audio_urls,
    )
    idem = idempotency_key or f"s26-{uuid.uuid4().hex[:16]}"
    create_url = f"{root}/v1/videos"

    created: dict[str, Any] | None = None
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            created = request_fn("POST", create_url, key, payload, idem, 60)
            break
        except TransientAPIError as exc:
            last_err = exc
            if attempt < 2:
                sleep_fn(min(3.0 * (attempt + 1), poll_interval))
    if created is None:
        raise RuntimeError(f"Seedance 2.6 create failed after retries: {last_err}")

    task_id = str(created.get("id") or created.get("task_id") or (created.get("data") or {}).get("id") or "").strip()
    if not task_id:
        raise RuntimeError(f"Missing task id from {create_url}: {created}")

    deadline = time.monotonic() + timeout_sec
    state = created
    last_status = str(state.get("status") or (state.get("data") or {}).get("status") or "submitted").lower()
    while time.monotonic() < deadline:
        if last_status in DONE_STATUSES:
            if state.get("error"):
                raise RuntimeError(f"Seedance 2.6 task {task_id} returned error (auto $0 refunded): {state}")
            video_url = extract_video_url(state) or f"{root}/v1/videos/{task_id}/content"
            return {
                "model": payload["model"],
                "task_id": task_id,
                "idempotency_key": idem,
                "status": last_status,
                "video_url": video_url,
                "raw": state,
            }
        if last_status in FAIL_STATUSES:
            raise RuntimeError(f"Seedance 2.6 task {task_id} failed (auto $0 refunded): {state}")
        sleep_fn(poll_interval)
        try:
            state = request_fn("GET", f"{root}/v1/videos/{task_id}", key, None, None, 60)
            last_status = str(state.get("status") or (state.get("data") or {}).get("status") or "").lower()
        except TransientAPIError:
            continue

    raise TimeoutError(
        f"Timed out after {timeout_sec:.0f}s waiting for Seedance 2.6 task {task_id} (last_status={last_status!r}). "
        f"Async production queue takes ~5–15 min; poll GET {root}/v1/videos/{task_id} before retrying."
    )


def download_video(video_url: str, out_path: str, api_key: str, base_url: str = DEFAULT_BASE_URL) -> str:
    headers = build_download_headers(video_url, api_key, base_url)
    req = urllib.request.Request(video_url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=180) as resp:
        with open(out_path, "wb") as fh:
            fh.write(resp.read())
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seedance 2.6 / 2.6-Flash Video API CLI via ModelPop AI")
    parser.add_argument("--prompt", required=True, help="Video prompt (use @Image1 / @Video1 for Omni-Reference)")
    parser.add_argument("--model", default="seedance-2.6", choices=sorted(ALLOWED_MODELS))
    parser.add_argument("--duration", type=int, default=5, help="Integer seconds 4..30")
    parser.add_argument("--resolution", default="720p", choices=["720p", "1080p", "4k"])
    parser.add_argument("--ratio", default="16:9", help="Aspect ratio (e.g. 16:9, 9:16, 1:1)")
    parser.add_argument("--first-frame", default="", help="Public https:// first frame image URL")
    parser.add_argument("--last-frame", default="", help="Public https:// last frame image URL")
    parser.add_argument("--image", action="append", default=[], help="Public https:// reference image URL (repeatable)")
    parser.add_argument("--video", action="append", default=[], help="Public https:// reference video URL (repeatable)")
    parser.add_argument("--audio", action="append", default=[], help="Public https:// reference audio URL (repeatable)")
    parser.add_argument("--idempotency-key", default="", help="Optional Idempotency-Key for 24h $0 replay")
    parser.add_argument("--timeout", type=float, default=1200.0, help="Async poll timeout in seconds (default 1200s / 20m)")
    parser.add_argument("--out", default="", help="Optional output .mp4 path")
    args = parser.parse_args(argv)

    res = generate_seedance26_video(
        prompt=args.prompt,
        model=args.model,
        duration=args.duration,
        resolution=args.resolution,
        aspect_ratio=args.ratio,
        first_frame=args.first_frame,
        last_frame=args.last_frame,
        images=args.image,
        video_urls=args.video,
        audio_urls=args.audio,
        idempotency_key=args.idempotency_key or None,
        timeout_sec=args.timeout,
    )
    if args.out:
        res["saved_file"] = download_video(
            res["video_url"], args.out, os.environ.get("MODELPOP_API_KEY", "").strip(), os.environ.get("MODELPOP_BASE_URL", DEFAULT_BASE_URL)
        )
    print(json.dumps({k: v for k, v in res.items() if k != "raw"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
