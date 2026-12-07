"""Exercise public HTTP responses with unavailable AI upstreams."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

import httpx
import uvicorn

from main import app


class WithdrawalOverHttpTest(TestCase):
    def test_withdrawn_outfit_is_absent_during_ai_outages(self):
        upstream_received = Event()
        release_upstream = Event()
        upstream_payloads = []

        class StalledAI(BaseHTTPRequestHandler):
            def do_POST(self):
                upstream_payloads.append(
                    json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                )
                upstream_received.set()
                # Leave the connection open without response headers.
                release_upstream.wait(25)

        with (
            TemporaryDirectory() as directory,
            patch("ai_client.AI_TIMEOUT_SECONDS", 3),
            patch("storage.DB", str(Path(directory) / "test.sqlite3")),
            socket.socket() as public_socket,
            socket.socket() as offline_socket,
            ThreadingHTTPServer(("127.0.0.1", 0), StalledAI) as stalled_ai,
        ):
            public_socket.bind(("127.0.0.1", 0))
            # Keep the upstream port reserved without listening.
            offline_socket.bind(("127.0.0.1", 0))
            server = uvicorn.Server(
                uvicorn.Config(app, log_level="error", lifespan="off")
            )
            backend = Thread(target=server.run, kwargs={"sockets": [public_socket]})
            ai = Thread(target=stalled_ai.serve_forever)
            backend.start()
            ai.start()

            try:
                deadline = monotonic() + 5
                while (
                    not server.started and backend.is_alive() and monotonic() < deadline
                ):
                    sleep(0.01)
                self.assertTrue(server.started)

                origin = f"http://127.0.0.1:{public_socket.getsockname()[1]}"
                with httpx.Client(base_url=origin + "/api/v1", timeout=25) as client:
                    self.check_withdrawal(
                        client,
                        offline_socket.getsockname()[1],
                        stalled_ai.server_port,
                        upstream_received,
                    )

                self.assertTrue(upstream_received.is_set())
                self.assertEqual(len(upstream_payloads), 2)
                self.assertIn("별 장식", upstream_payloads[0]["sellerTags"])
                self.assertEqual(upstream_payloads[1]["sellerTags"], [])
                self.assertEqual(upstream_payloads[1]["approvedIntro"], "")
            finally:
                release_upstream.set()
                stalled_ai.shutdown()
                ai.join()
                server.should_exit = True
                backend.join(timeout=10)
                self.assertFalse(backend.is_alive())

    def check_withdrawal(self, client, offline_port, stalled_port, upstream_received):
        def session(user_id):
            response = client.post("/demo/session", json={"userId": user_id})
            response.raise_for_status()
            return {"Authorization": f"Bearer {response.json()['accessToken']}"}

        seller = session("u_seller")
        buyer = session("u_buyer")
        path = "/listings/lst_hat"
        request = {"buyerTags": ["초록색", "별 장식"], "request": "내 코디와 어울릴까?"}

        def connection(port):
            with patch.dict("os.environ", {"AI_BASE_URL": f"http://127.0.0.1:{port}"}):
                response = client.post(
                    path + "/connection", headers=buyer, json=request
                )
            response.raise_for_status()
            result = response.json()
            self.assertEqual(result["generationMode"], "TEMPLATE")
            self.assertEqual(result["warnings"], ["AI_UNAVAILABLE"])
            return result["connection"]

        self.assertIn("별 장식", connection(offline_port))
        listing = client.get(path, headers=seller)
        listing.raise_for_status()
        with (
            patch.dict(
                "os.environ", {"AI_BASE_URL": f"http://127.0.0.1:{stalled_port}"}
            ),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            pending = pool.submit(
                client.post, path + "/connection", headers=buyer, json=request
            )
            self.assertTrue(upstream_received.wait(2))
            response = client.post(
                path + "/story/withdraw",
                headers=seller,
                json={"expectedRevision": listing.json()["revision"]},
            )
            response.raise_for_status()
            stale = pending.result(timeout=5)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["error"]["code"], "STALE_REVISION")
        self.assertNotIn("별 장식", stale.text)

        bag = client.get("/listings", headers=buyer)
        bag.raise_for_status()
        redacted = next(item for item in bag.json()["items"] if item["id"] == "lst_hat")
        self.assertEqual(redacted["status"], "ACTIVE")
        self.assertIsNone(redacted["story"])
        self.assertIsNone(redacted["seller"]["avatarUrl"])
        self.assertEqual(redacted["seller"]["tags"], [])

        for failure, port in [
            ("connection refused", offline_port),
            ("timeout", stalled_port),
        ]:
            with self.subTest(failure=failure):
                copy = connection(port)
                self.assertIn("초록색", copy)
                self.assertNotIn("별 장식", copy)
                self.assertNotIn("푸른별 여행자", copy)
