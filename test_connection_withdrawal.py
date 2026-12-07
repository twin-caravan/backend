"""Verify withdrawal racing with a buyer's connection request."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app


class ConnectionWithdrawalTest(TestCase):
    def test_discards_copy_generated_from_withdrawn_outfit(self):
        with (
            TemporaryDirectory() as directory,
            patch("storage.DB", str(Path(directory) / "test.sqlite3")),
            TestClient(app) as client,
        ):

            def session(user_id):
                response = client.post("/api/v1/demo/session", json={"userId": user_id})
                return {"Authorization": f"Bearer {response.json()['accessToken']}"}

            seller = session("u_seller")
            buyer = session("u_buyer")
            path = "/api/v1/listings/lst_hat"

            def generate(_, payload):
                self.assertIn("별 장식", payload["sellerTags"])
                withdrawn = client.post(
                    path + "/story/withdraw",
                    headers=seller,
                    json={"expectedRevision": 2},
                )
                self.assertEqual(withdrawn.status_code, 200)
                return {
                    "connection": "이전 코디의 별 장식",
                    "generationMode": "TEMPLATE",
                    "warnings": [],
                }

            with patch("marketplace.ai", side_effect=generate):
                response = client.post(
                    path + "/connection",
                    headers=buyer,
                    json={"buyerTags": ["별 장식"], "request": "내 코디와 어울릴까?"},
                )

            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["error"]["code"], "STALE_REVISION")
            self.assertNotIn("별 장식", response.text)
