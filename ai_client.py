"""Calls the AI service and validates its response before use."""

import os

import httpx
from jsonschema import Draft202012Validator, ValidationError

from config import SPEC

AI_TIMEOUT_SECONDS = 15


def _connection_fallback(payload: dict) -> str:
    buyer_tags = [tag.strip() for tag in payload["buyerTags"] if tag.strip()]
    seller_tags = {tag.strip() for tag in payload["sellerTags"]}
    shared_tag = next((tag for tag in buyer_tags if tag in seller_tags), None)

    if shared_tag:
        return f"이 물건을 맡긴 여행자의 코디에도 ‘{shared_tag}’ 포인트가 있었어. 네 코디에서도 그 느낌을 이어갈 수 있겠어."
    if buyer_tags:
        return f"네 코디의 ‘{buyer_tags[0]}’ 포인트 곁에 이 물건을 더해보면 어떨까?"
    return "네 코디에 작은 포인트로 더해봐도 좋겠어."


def ai(path, payload):
    try:
        response = httpx.post(
            os.getenv("AI_BASE_URL", "http://127.0.0.1:8001") + "/internal/v1/" + path,
            headers={"X-Internal-Key": os.getenv("AI_INTERNAL_KEY", "local-demo")},
            json=payload,
            timeout=100 if os.getenv("AI_PROVIDER") == "ollama" else AI_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        value = response.json()
        schema = SPEC["paths"]["/internal/v1/" + path]["post"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]
        Draft202012Validator({**schema, "components": SPEC["components"]}).validate(
            value
        )
        return value
    except (httpx.HTTPError, ValueError, ValidationError):
        if path == "outfit-tags":
            return dict(
                tags=[],
                summary="",
                requiresReview=True,
                generationMode="TEMPLATE",
                warnings=["AI_UNAVAILABLE"],
            )
        if path == "connection":
            return dict(
                connection=_connection_fallback(payload),
                generationMode="TEMPLATE",
                warnings=["AI_UNAVAILABLE"],
            )
        return dict(
            intro="다음 여행자에게 건네려고 맡긴 물건이야.",
            usedTags=[],
            generationMode="TEMPLATE",
            warnings=["AI_UNAVAILABLE"],
        )
