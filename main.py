"""Local demo API with serialized SQLite writes."""
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).parent
SPEC = json.loads((ROOT / "shared/openapi.json").read_text())
FIXTURE = json.loads((ROOT / "shared/fixtures.json").read_text())
DB = os.getenv("CARAVAN_DB", str(ROOT / "demo.sqlite3"))
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("FRONTEND_ORIGIN", "http://localhost:5173,http://127.0.0.1:5173").split(","), allow_methods=["GET","POST"], allow_headers=["Authorization","Content-Type","Idempotency-Key"])
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")
ITEMS = {i["id"]: {**i, "imageUrl": "/assets/" + i["id"] + ".svg"} for i in FIXTURE["items"]}
OUTFITS = {"moon": "u_seller", "forest": "u_buyer"}


class ApiError(Exception):
    def __init__(self, status, code, message=None):
        self.status, self.code, self.message = status, code, message or code


@app.exception_handler(ApiError)
async def errors(request, exc):
    return JSONResponse({"error": {"code": exc.code, "message": exc.message, "requestId": uuid4().hex}}, status_code=exc.status)


def now():
    return datetime.now(timezone.utc).isoformat()


def seed():
    listing = FIXTURE["listingPage"]["items"][0]
    listing = {**listing, "item": ITEMS["hat"], "seller": {**listing["seller"], "avatarUrl": "/assets/moon.jpg"}, "story": {**listing["story"], "generationMode": "TEMPLATE"}}
    return {
        "users": {u["id"]: u for u in FIXTURE["users"]}, "sessions": {},
        "inventory": {u: {r["itemId"]: [r["quantity"], r["reservedQuantity"]] for r in FIXTURE["inventorySeed"] if r["userId"] == u} for u in OUTFITS.values()},
        "listings": {listing["id"]: {"owner": "u_seller", "public": listing}},
        "trades": [], "keys": {},
    }


@contextmanager
def database(write=False):
    with sqlite3.connect(DB, timeout=10) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS demo (id INTEGER PRIMARY KEY, state TEXT NOT NULL)")
        conn.execute("INSERT OR IGNORE INTO demo VALUES (1, ?)", (json.dumps(seed()),))
        conn.commit()
        if write:
            conn.execute("BEGIN IMMEDIATE")
        state = json.loads(conn.execute("SELECT state FROM demo WHERE id=1").fetchone()[0])
        yield state
        if write:
            conn.execute("UPDATE demo SET state=? WHERE id=1", (json.dumps(state),))


def fail(code, status=409):
    raise ApiError(status, code)


def ai(path, payload):
    try:
        response = httpx.post(os.getenv("AI_BASE_URL", "http://127.0.0.1:8001") + "/internal/v1/" + path,
            headers={"X-Internal-Key": os.getenv("AI_INTERNAL_KEY", "local-demo")}, json=payload, timeout=15)
        response.raise_for_status()
        value = response.json()
        schema = SPEC["paths"]["/internal/v1/" + path]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
        Draft202012Validator({**schema, "components": SPEC["components"]}).validate(value)
        return value
    except (httpx.HTTPError, ValueError, ValidationError):
        if path == "outfit-tags":
            return dict(tags=[], summary="", requiresReview=True, generationMode="TEMPLATE", warnings=["AI_UNAVAILABLE"])
        if path == "connection":
            return dict(connection="네 코디에 작은 포인트로 더해봐도 좋겠어.", generationMode="TEMPLATE", warnings=["AI_UNAVAILABLE"])
        return dict(intro="다음 여행자에게 건네려고 맡긴 물건이야.", usedTags=[], generationMode="TEMPLATE", warnings=["AI_UNAVAILABLE"])


def listing_row(state, listing_id):
    row = state["listings"].get(listing_id)
    if not row:
        fail("NOT_FOUND", 404)
    return row


def draft_variants(row):
    drafts = dict(row.get("drafts", {}))
    legacy = row.get("draft")
    if legacy:
        variant = "story" if legacy.get("includesSellerStory") else "outfit"
        drafts.setdefault(variant, legacy)
    return drafts


def own(row, user):
    if row["owner"] != user:
        fail("FORBIDDEN", 403)


def stock(state, user, item):
    return state["inventory"][user].setdefault(item, [0, 0])


def page(request, items):
    try:
        offset = int(request.query_params.get("cursor", 0))
        limit = int(request.query_params.get("limit", 20))
        if offset < 0 or not 1 <= limit <= 50:
            raise ValueError
    except ValueError:
        fail("INVALID_PAGINATION", 422)
    return {"items": items[offset:offset+limit], "nextCursor": str(offset+limit) if offset+limit < len(items) else None}


def handle(op, request, body, listing_id):
    authorization = request.headers.get("authorization", "")
    token = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
    with database(request.method == "POST" and op not in {"analyzeOutfit", "createConnection", "createStoryDraft"}) as state:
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
            return [dict(assetId=asset, imageUrl=f"/assets/{asset}.jpg") for asset, owner in OUTFITS.items() if owner == user]
        if op == "getItems":
            return list(ITEMS.values())
        if op == "getInventory":
            return [dict(item=ITEMS[key], quantity=q, reservedQuantity=r) for key, (q,r) in state["inventory"][user].items() if q]
        if op in {"getListings", "getMyListings"}:
            return page(request, [row["public"] for row in state["listings"].values() if (row["public"]["status"] == "ACTIVE" if op == "getListings" else row["owner"] == user)])
        if op == "getTrades":
            return page(request, [t["data"] for t in reversed(state["trades"]) if user in t["people"]])
        if op == "analyzeOutfit":
            asset = body["assetId"]
            if OUTFITS.get(asset) != user:
                fail("FORBIDDEN", 403)
            return ai("outfit-tags", {"assetId":asset, "imageUrl": f"http://127.0.0.1:8080/assets/{asset}.jpg"})
        if op == "createListing":
            item_id, asset = body["itemId"], body["outfitAssetId"]
            terms, price = body["exchangeCondition"], body["purchasePrice"]
            if item_id not in ITEMS or (asset and OUTFITS.get(asset) != user):
                fail("INVALID_ITEM_OR_ASSET", 422)
            if (price is None and terms is None) or (price or 0) > 9999 or len(body["sellerTags"]) > 8 or (terms and terms["itemId"] not in ITEMS):
                fail("INVALID_TERMS", 422)
            quantity = stock(state,user,item_id)
            if quantity[0]-quantity[1] < 2:
                fail("INSUFFICIENT_ITEMS")
            quantity[1] += 1
            listing_id = uuid4().hex
            public = dict(id=listing_id,item=ITEMS[item_id],status="DRAFT",revision=1,seller=dict(nickname=state["users"][user]["nickname"],avatarUrl=None,tags=[],source="USER"),story=None,purchasePrice=price,exchangeCondition=terms,createdAt=now(),expiresAt=None)
            state["listings"][listing_id] = dict(owner=user, public=public, inputs=body)
            return public
        if op == "createTrade":
            return trade(state, user, request, body)
        row = listing_row(state, listing_id)
        public = row["public"]
        if op in {"getListing", "createConnection"}:
            if public["status"] not in {"ACTIVE","SOLD"}:
                own(row,user)
            if op == "getListing":
                return public
            if public["status"] not in {"ACTIVE","SOLD"}:
                fail("INVALID_STATE")
            return ai("connection", dict(item=public["item"], approvedIntro=(public["story"] or {}).get("intro",""), sellerTags=public["seller"]["tags"], **body))
        own(row,user)
        if body["expectedRevision"] != public["revision"]:
            fail("STALE_REVISION")
        if op == "createStoryDraft":
            if public["status"] != "DRAFT":
                fail("INVALID_STATE")
            inputs = row["inputs"]
            include_story = bool(body.get("includeSellerStory") and inputs["sellerStory"])
            variant = "story" if include_story else "outfit"
            draft = draft_variants(row).get(variant)
            if draft:
                return draft
        elif op == "publishListing":
            draft = next((d for d in draft_variants(row).values() if d["draftId"] == body["draftId"]), None)
            if public["status"] != "DRAFT" or not draft or not body["consent"]["publishIntro"] or not body["intro"].strip():
                fail("INVALID_STATE")
            data = row["inputs"]
            consent = body["consent"]
            intro = body["intro"].strip()
            public.update(status="ACTIVE", story=dict(intro=intro,version=1,sourceType="OUTFIT_AND_STORY" if draft.get("includesSellerStory") or (consent["publishSellerStory"] and data["sellerStory"]) else "OUTFIT_ONLY",sellerStory=data["sellerStory"] if consent["publishSellerStory"] else None,generationMode=draft["generationMode"] if intro == draft["intro"] else "MANUAL"))
            public["seller"].update(tags=data["sellerTags"],avatarUrl=f'/assets/{data["outfitAssetId"]}.jpg' if consent["publishAvatar"] and data["outfitAssetId"] else None)
        elif op == "withdrawListing":
            if public["status"] not in {"ACTIVE","DRAFT"}:
                fail("INVALID_STATE")
            stock(state,user,public["item"]["id"])[1] -= 1
            public["status"] = "CANCELLED"
        elif op == "withdrawStory":
            if public["status"] not in {"ACTIVE","SOLD"}:
                fail("INVALID_STATE")
        if op in {"withdrawListing","withdrawStory"}:
            public["story"] = None
            public["seller"].update(nickname="여행자", avatarUrl=None,tags=[])
            row.pop("inputs",None)
            row.pop("draft",None)
            row.pop("drafts",None)
        if op != "createStoryDraft":
            public["revision"] += 1
            return public
    generated = ai("story", dict(item=public["item"], sellerTags=inputs["sellerTags"],sellerStory=inputs["sellerStory"] if include_story else None))
    with database(True) as state:
        row = listing_row(state, listing_id)
        if row["public"]["revision"] != body["expectedRevision"] or row["public"]["status"] != "DRAFT":
            fail("STALE_REVISION")
        drafts = draft_variants(row)
        if variant not in drafts:
            drafts[variant] = dict(draftId=uuid4().hex, listingRevision=body["expectedRevision"], includesSellerStory=include_story, **generated)
        row["drafts"] = drafts
        return drafts[variant]


def trade(state,user,request,body):
    try:
        key = user + ":" + str(UUID(request.headers.get("Idempotency-Key","")))
    except ValueError:
        fail("INVALID_IDEMPOTENCY_KEY",422)
    previous = state["keys"].get(key)
    if previous:
        if previous[0] != body:
            fail("IDEMPOTENCY_CONFLICT")
        return JSONResponse(previous[1])
    row = listing_row(state,body["listingId"])
    listing, seller = row["public"], row["owner"]
    if seller == user:
        fail("SELF_TRADE")
    if listing["status"] != "ACTIVE":
        fail("LISTING_UNAVAILABLE")
    item_id = listing["item"]["id"]
    reserved = stock(state,seller,item_id)
    if reserved[1] < 1 or reserved[0] < 1:
        fail("LISTING_UNAVAILABLE")
    paid, sent = 0, []
    if body["mode"] == "PURCHASE":
        paid = listing["purchasePrice"]
        if paid is None:
            fail("INVALID_STATE")
        if state["users"][user]["balance"] < paid:
            fail("INSUFFICIENT_BALANCE")
        state["users"][user]["balance"] -= paid
        state["users"][seller]["balance"] += paid
    else:
        terms = listing["exchangeCondition"]
        if terms is None:
            fail("INVALID_STATE")
        outgoing = stock(state,user,terms["itemId"])
        if outgoing[0]-outgoing[1] < terms["quantity"]:
            fail("INSUFFICIENT_ITEMS")
        outgoing[0] -= terms["quantity"]
        stock(state,seller,terms["itemId"])[0] += terms["quantity"]
        sent = [terms]
    reserved[0] -= 1
    reserved[1] -= 1
    stock(state,user,item_id)[0] += 1
    listing.update(status="SOLD",revision=listing["revision"]+1)
    result = dict(id=uuid4().hex,listingId=listing["id"],mode=body["mode"],status="COMPLETED",receivedItemId=item_id,receivedQuantity=1,paidCoins=paid,sentItems=sent,createdAt=now())
    state["trades"].append(dict(people=[user,seller],data=result))
    state["keys"][key] = [body,result]
    return result


def endpoint(operation):
    schema = operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
    validator = Draft202012Validator({**schema, "components":SPEC["components"]}) if schema else None
    async def run(request: Request):
        body = {}
        if validator:
            try:
                body = await request.json()
            except ValueError:
                fail("INVALID_JSON",400)
            error = next(validator.iter_errors(body), None)
            if error:
                fail("VALIDATION_ERROR",422)
        return await run_in_threadpool(handle, operation["operationId"], request, body, request.path_params.get("listingId"))
    return run


@app.get("/health")
def health():
    with database():
        return {"ok": True}


for path, operations in SPEC["paths"].items():
    if path.startswith("/api/"):
        for method, operation in operations.items():
            status = 201 if "201" in operation["responses"] else 200
            app.add_api_route(path, endpoint(operation), methods=[method.upper()], status_code=status, name=operation["operationId"])


app.openapi = lambda: {**SPEC, "paths": {p:o for p,o in SPEC["paths"].items() if p.startswith("/api/")}}
