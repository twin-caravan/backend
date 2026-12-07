"""Exercise backend-to-AI HTTP calls with a malformed provider response."""

import os
import socket
import subprocess
import sys
from pathlib import Path
from select import select
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app

AI_DIR = Path(__file__).resolve().parent.parent / "ai"
AI_SERVER = """
import os
import socket
from unittest.mock import patch

import httpx
import uvicorn

from main import app

listener = socket.socket(fileno=int(os.environ["TEST_AI_SOCKET"]))
response = httpx.Response(
    200, request=httpx.Request("POST", "https://api.openai.com/v1/responses"), json=[]
)

class ReadyServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            print("READY", flush=True)

with patch("model_client.httpx.post", return_value=response):
    ReadyServer(uvicorn.Config(app, log_level="error")).run(sockets=[listener])
"""


class ModelFallbackIntegrationTest(TestCase):
    def test_backend_receives_ai_template_when_provider_json_is_malformed(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            env = dict(
                os.environ,
                TEST_AI_SOCKET=str(listener.fileno()),
                OPENAI_API_KEY="unused-test-key",
                AI_INTERNAL_KEY="integration-test",
            )
            with subprocess.Popen(
                [sys.executable, "-c", AI_SERVER],
                cwd=AI_DIR,
                env=env,
                pass_fds=(listener.fileno(),),
                stdout=subprocess.PIPE,
                text=True,
            ) as server:
                try:
                    ready, _, _ = select([server.stdout], [], [], 10)
                    self.assertTrue(ready, "AI test server failed to start")
                    self.assertEqual(server.stdout.readline().strip(), "READY")
                    self.check_fallback(port)
                finally:
                    server.terminate()
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()

    def check_fallback(self, port):
        with (
            TemporaryDirectory() as directory,
            patch("storage.DB", str(Path(directory) / "test.sqlite3")),
            patch.dict(
                os.environ,
                {
                    "AI_BASE_URL": f"http://127.0.0.1:{port}",
                    "AI_INTERNAL_KEY": "integration-test",
                },
            ),
            TestClient(app) as client,
        ):
            session = client.post("/api/v1/demo/session", json={"userId": "u_buyer"})
            session.raise_for_status()
            headers = {"Authorization": f"Bearer {session.json()['accessToken']}"}
            response = client.post(
                "/api/v1/listings/lst_hat/connection",
                headers=headers,
                json={"buyerTags": ["별 장식"], "request": "내 코디와 어울릴까?"},
            )
            response.raise_for_status()
            result = response.json()
            self.assertEqual(result["generationMode"], "TEMPLATE")
            self.assertEqual(result["warnings"], ["MODEL_UNAVAILABLE"])
            self.assertIn("별 장식", result["connection"])
