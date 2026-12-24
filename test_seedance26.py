import socket
import unittest
from unittest import mock

import seedance26


class Seedance26Tests(unittest.TestCase):
    def test_duration_and_resolution_bounds(self):
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(prompt="test", duration=-1)
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(prompt="test", duration=31)
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(prompt="test", model="seedance-2.6", resolution="480p")
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(prompt="test", model="seedance-2.6-flash", resolution="4k")

    def test_mutual_exclusion_and_first_frame_normalization(self):
        # Reject last_frame without first_frame
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(prompt="test", last_frame="https://example.com/end.png")
        # Reject mixing first/last frame with images
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(
                prompt="test",
                first_frame="https://example.com/start.png",
                images=["https://example.com/ref.png"],
            )
        # Reject mixing last_frame with video_urls
        with self.assertRaises(ValueError):
            seedance26.build_seedance26_payload(
                prompt="test",
                first_frame="https://example.com/start.png",
                last_frame="https://example.com/end.png",
                video_urls=["https://example.com/ref.mp4"],
            )
        # Lone first_frame normalizes to images[] (matches production MCP v1.1.10)
        lone = seedance26.build_seedance26_payload(prompt="test", first_frame="https://example.com/start.png")
        self.assertEqual(lone["images"], ["https://example.com/start.png"])
        self.assertNotIn("first_frame", lone)
        # Dual first+last emits first_frame & last_frame
        pair = seedance26.build_seedance26_payload(
            prompt="test",
            first_frame="https://example.com/start.png",
            last_frame="https://example.com/end.png",
        )
        self.assertEqual(pair["first_frame"], "https://example.com/start.png")
        self.assertEqual(pair["last_frame"], "https://example.com/end.png")

    def test_download_headers_strip_bearer_off_third_party_cdn(self):
        trusted = seedance26.build_download_headers("https://modelpop.dev/v1/media/o/demo.mp4", "sk-secret")
        self.assertEqual(trusted.get("Authorization"), "Bearer sk-secret")
        cdn = seedance26.build_download_headers("https://cdn.example-r2.com/demo.mp4", "sk-secret")
        self.assertNotIn("Authorization", cdn)

    def test_socket_timeout_wrapped_as_transient_and_recovered(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("read timed out")):
            with self.assertRaises(seedance26.TransientAPIError):
                seedance26._request_json("GET", "https://modelpop.dev/v1/videos/t1", "sk-test")
        with mock.patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
            with self.assertRaises(seedance26.TransientAPIError):
                seedance26._request_json("GET", "https://modelpop.dev/v1/videos/t1", "sk-test")

        calls = {"n": 0}

        def fake_req(method, url, key, payload, idem, timeout):
            calls["n"] += 1
            if method == "POST":
                return {"id": "vid_123", "status": "queued"}
            if calls["n"] == 2:
                raise seedance26.TransientAPIError("socket timeout")
            return {"id": "vid_123", "status": "completed", "video_url": "https://modelpop.dev/v1/media/o/123.mp4"}

        res = seedance26.generate_seedance26_video(
            prompt="cinematic test",
            api_key="sk-test",
            poll_interval=0.0,
            timeout_sec=5.0,
            request_fn=fake_req,
            sleep_fn=lambda _: None,
        )
        self.assertEqual(res["task_id"], "vid_123")
        self.assertEqual(res["status"], "completed")

    def test_bounded_timeout_raises_timeout_error(self):
        def always_queued(method, url, key, payload, idem, timeout):
            return {"id": "vid_slow", "status": "queued"}

        with self.assertRaises(TimeoutError):
            seedance26.generate_seedance26_video(
                prompt="slow queue test",
                api_key="sk-test",
                poll_interval=0.01,
                timeout_sec=0.02,
                request_fn=always_queued,
            )


if __name__ == "__main__":
    unittest.main()
