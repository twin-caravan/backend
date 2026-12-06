"""Check the backend response when the AI service cannot be reached."""

import unittest
from unittest.mock import patch

import httpx

from ai_client import ai


class ConnectionFallbackTest(unittest.TestCase):
    @patch("ai_client.httpx.post", side_effect=httpx.ConnectError("offline"))
    def test_connection_fallback_respects_visible_outfit_tags(self, _post):
        cases = [
            (["초록색", "별 장식"], ["별 장식"], "별 장식"),
            (["초록색", "별 장식"], [], "초록색"),
            ([" "], ["별 장식"], "작은 포인트"),
        ]
        for buyer_tags, seller_tags, expected in cases:
            with self.subTest(buyer_tags=buyer_tags, seller_tags=seller_tags):
                result = ai(
                    "connection",
                    {
                        "buyerTags": buyer_tags,
                        "sellerTags": seller_tags,
                        "approvedIntro": "이전 여행자의 사연",
                    },
                )
                self.assertEqual(result["generationMode"], "TEMPLATE")
                self.assertEqual(result["warnings"], ["AI_UNAVAILABLE"])
                self.assertIn(expected, result["connection"])
                self.assertNotIn("이전 여행자의 사연", result["connection"])
                if expected != "별 장식":
                    self.assertNotIn("별 장식", result["connection"])
