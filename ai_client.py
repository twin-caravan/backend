"""Calls the AI service and validates its response before use."""

import os

import httpx
from jsonschema import Draft202012Validator, ValidationError

from config import SPEC


def ai(path, payload):
    try:
        response = httpx.post(
            os.getenv("AI_BASE_URL", "http://127.0.0.1:8001") + "/internal/v1/" + path,
            headers={"X-Internal-Key": os.getenv("AI_INTERNAL_KEY", "local-demo")},
            json=payload,
            timeout=15,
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
                connection="네 코디에 작은 포인트로 더해봐도 좋겠어.",
                generationMode="TEMPLATE",
                warnings=["AI_UNAVAILABLE"],
            )
        return dict(
            intro="다음 여행자에게 건네려고 맡긴 물건이야.",
            usedTags=[],
            generationMode="TEMPLATE",
            warnings=["AI_UNAVAILABLE"],
        )
