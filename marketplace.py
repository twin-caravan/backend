"""Coordinates sessions, listings, and published introductions."""

import secrets
from datetime import datetime, timezone
from uuid import uuid4

from fastapi.responses import JSONResponse

from ai_client import ai
from config import ITEMS, OUTFITS
from errors import fail
from inventory import draft_variants, listing_row, own, stock
from storage import database
from timestamps import now
from trade import trade


def page(request, items):
    try:
        offset = int(request.query_params.get("cursor", 0))
        limit = int(request.query_params.get("limit", 20))
        if offset < 0 or not 1 <= limit <= 50:
            raise ValueError
    except ValueError:
        fail("INVALID_PAGINATION", 422)
    return {
        "items": items[offset : offset + limit],
        "nextCursor": str(offset + limit) if offset + limit < len(items) else None,
    }


def handle(op, request, body, listing_id):
    authorization = request.headers.get("authorization", "")
    token = (
        authorization.removeprefix("Bearer ")
        if authorization.startswith("Bearer ")
        else ""
    )
    with database(
        request.method == "POST"
        and op not in {"analyzeOutfit", "createConnection", "createStoryDraft"}
    ) as state:
        if op == "createDemoSession":
            from datetime import timedelta

            user = body["userId"]
            token = secrets.token_urlsafe()
            expiry = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
            state["sessions"][token] = [user, expiry]
            return dict(accessToken=token, expiresAt=expiry, user=state["users"][user])
        session = state["sessions"].get(token)
        if not session or session[1] <= now():
            fail("UNAUTHENTICATED", 401)
        user = session[0]
        if op == "getMe":
            return state["users"][user]
        if op == "getOutfits":
            return [
                dict(assetId=asset, imageUrl=f"/assets/demo-{asset}-traveler.png")
                for asset, owner in OUTFITS.items()
                if owner == user
            ]
        if op == "getItems":
            return list(ITEMS.values())
        if op == "getInventory":
            return [
                dict(item=ITEMS[key], quantity=q, reservedQuantity=r)
                for key, (q, r) in state["inventory"][user].items()
                if q
            ]
        if op in {"getListings", "getMyListings"}:
            return page(
                request,
                [
                    row["public"]
                    for row in state["listings"].values()
                    if (
                        row["public"]["status"] == "ACTIVE"
                        if op == "getListings"
                        else row["owner"] == user
                    )
                ],
            )
        if op == "getTrades":
            return page(
                request,
                [t["data"] for t in reversed(state["trades"]) if user in t["people"]],
            )
        if op == "analyzeOutfit":
            asset = body["assetId"]
            if OUTFITS.get(asset) != user:
                fail("FORBIDDEN", 403)
            return ai(
                "outfit-tags",
                {
                    "assetId": asset,
                    "imageUrl": f"http://127.0.0.1:8080/assets/demo-{asset}-traveler.png",
                },
            )
        if op == "createListing":
            item_id, asset = body["itemId"], body["outfitAssetId"]
            terms, price = body["exchangeCondition"], body["purchasePrice"]
            if item_id not in ITEMS or (asset and OUTFITS.get(asset) != user):
                fail("INVALID_ITEM_OR_ASSET", 422)
            if (
                (price is None and terms is None)
                or (price or 0) > 9999
                or len(body["sellerTags"]) > 8
                or (terms and terms["itemId"] not in ITEMS)
            ):
                fail("INVALID_TERMS", 422)
            quantity = stock(state, user, item_id)
            if quantity[0] - quantity[1] < 2:
                fail("INSUFFICIENT_ITEMS")
            quantity[1] += 1
            listing_id = uuid4().hex
            public = dict(
                id=listing_id,
                item=ITEMS[item_id],
                status="DRAFT",
                revision=1,
                seller=dict(
                    nickname=state["users"][user]["nickname"],
                    avatarUrl=None,
                    tags=[],
                    source="USER",
                ),
                story=None,
                purchasePrice=price,
                exchangeCondition=terms,
                createdAt=now(),
                expiresAt=None,
            )
            state["listings"][listing_id] = dict(owner=user, public=public, inputs=body)
            return public
        if op == "createTrade":
            result, replay = trade(
                state, user, request.headers.get("Idempotency-Key", ""), body
            )
            return JSONResponse(result) if replay else result
        row = listing_row(state, listing_id)
        public = row["public"]
        if op in {"getListing", "createConnection"}:
            if public["status"] not in {"ACTIVE", "SOLD"}:
                own(row, user)
            if op == "getListing":
                return public
            if public["status"] not in {"ACTIVE", "SOLD"}:
                fail("INVALID_STATE")
            connection = ai(
                "connection",
                dict(
                    item=public["item"],
                    approvedIntro=(public["story"] or {}).get("intro", ""),
                    sellerTags=public["seller"]["tags"],
                    **body,
                ),
            )
            # The AI call may overlap a seller withdrawing public information.
            with database() as latest:
                if (
                    listing_row(latest, listing_id)["public"]["revision"]
                    != public["revision"]
                ):
                    fail("STALE_REVISION")
            return connection
        own(row, user)
        if body["expectedRevision"] != public["revision"]:
            fail("STALE_REVISION")
        if op == "createStoryDraft":
            if public["status"] != "DRAFT":
                fail("INVALID_STATE")
            inputs = row["inputs"]
            include_story = bool(
                body.get("includeSellerStory") and inputs["sellerStory"]
            )
            variant = "story" if include_story else "outfit"
            draft = draft_variants(row).get(variant)
            if draft:
                return draft
        elif op == "publishListing":
            draft = next(
                (
                    d
                    for d in draft_variants(row).values()
                    if d["draftId"] == body["draftId"]
                ),
                None,
            )
            if (
                public["status"] != "DRAFT"
                or not draft
                or not body["consent"]["publishIntro"]
                or not body["intro"].strip()
            ):
                fail("INVALID_STATE")
            data = row["inputs"]
            consent = body["consent"]
            intro = body["intro"].strip()
            public.update(
                status="ACTIVE",
                story=dict(
                    intro=intro,
                    version=1,
                    sourceType="OUTFIT_AND_STORY"
                    if draft.get("includesSellerStory")
                    or (consent["publishSellerStory"] and data["sellerStory"])
                    else "OUTFIT_ONLY",
                    sellerStory=data["sellerStory"]
                    if consent["publishSellerStory"]
                    else None,
                    generationMode=draft["generationMode"]
                    if intro == draft["intro"]
                    else "MANUAL",
                ),
            )
            public["seller"].update(
                tags=data["sellerTags"],
                avatarUrl=f"/assets/demo-{data['outfitAssetId']}-traveler.png"
                if consent["publishAvatar"] and data["outfitAssetId"]
                else None,
            )
        elif op == "withdrawListing":
            if public["status"] not in {"ACTIVE", "DRAFT"}:
                fail("INVALID_STATE")
            stock(state, user, public["item"]["id"])[1] -= 1
            public["status"] = "CANCELLED"
        elif op == "withdrawStory":
            if public["status"] not in {"ACTIVE", "SOLD"}:
                fail("INVALID_STATE")
        if op in {"withdrawListing", "withdrawStory"}:
            public["story"] = None
            public["seller"].update(nickname="여행자", avatarUrl=None, tags=[])
            row.pop("inputs", None)
            row.pop("draft", None)
            row.pop("drafts", None)
        if op != "createStoryDraft":
            public["revision"] += 1
            return public
    # Call the model outside the write transaction, then recheck the revision.
    generated = ai(
        "story",
        dict(
            item=public["item"],
            sellerTags=inputs["sellerTags"],
            sellerStory=inputs["sellerStory"] if include_story else None,
        ),
    )
    with database(True) as state:
        row = listing_row(state, listing_id)
        if (
            row["public"]["revision"] != body["expectedRevision"]
            or row["public"]["status"] != "DRAFT"
        ):
            fail("STALE_REVISION")
        drafts = draft_variants(row)
        if variant not in drafts:
            drafts[variant] = dict(
                draftId=uuid4().hex,
                listingRevision=body["expectedRevision"],
                includesSellerStory=include_story,
                **generated,
            )
        row["drafts"] = drafts
        return drafts[variant]
