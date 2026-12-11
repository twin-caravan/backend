"""Run against both local servers and a fresh demo database."""

import os
from uuid import uuid4

import httpx

origin = os.getenv("BACKEND_ORIGIN", "http://127.0.0.1:8080")

with httpx.Client(base_url=f"{origin}/api/v1", timeout=30) as client:

    def call(method, path, user=None, body=None, key=None, expected=200):
        headers = {"Authorization": "Bearer " + user} if user else {}
        if key:
            headers["Idempotency-Key"] = key
        response = client.request(method, path, json=body, headers=headers)
        assert response.status_code == expected, response.text
        return response.json()

    seller = call("POST", "/demo/session", body={"userId": "u_seller"})["accessToken"]
    buyer = call("POST", "/demo/session", body={"userId": "u_buyer"})["accessToken"]
    initial_bag = call("GET", "/listings", buyer)["items"]
    assert len(initial_bag) == len({row["item"]["id"] for row in initial_bag}) == 10
    call("GET", "/me/outfits", expected=401)
    seller_outfits = call("GET", "/me/outfits", seller)
    buyer_outfits = call("GET", "/me/outfits", buyer)
    assert seller_outfits[0]["assetId"] != buyer_outfits[0]["assetId"]
    assert (
        client.get(origin + seller_outfits[0]["imageUrl"]).status_code
        == 200
    )
    call(
        "POST",
        "/outfits/analyze",
        buyer,
        {"assetId": seller_outfits[0]["assetId"]},
        expected=403,
    )
    tags = call("POST", "/outfits/analyze", seller, {"assetId": "moon"})["tags"]
    listing = call(
        "POST",
        "/listings",
        seller,
        dict(
            itemId="hat",
            outfitAssetId="moon",
            sellerTags=tags,
            sellerStory="친구와 맞춰 입었어요.",
            purchasePrice=300,
            exchangeCondition=dict(itemId="brooch", quantity=1),
        ),
        expected=201,
    )
    path = "/listings/" + listing["id"]
    call("GET", path, buyer, expected=403)
    draft = call("POST", path + "/story-drafts", seller, dict(expectedRevision=1))
    assert draft == call(
        "POST", path + "/story-drafts", seller, dict(expectedRevision=1)
    )
    assert draft["includesSellerStory"] is False
    assert "친구" not in draft["intro"]
    with_story = call(
        "POST",
        path + "/story-drafts",
        seller,
        dict(expectedRevision=1, includeSellerStory=True),
    )
    assert with_story["includesSellerStory"] is True
    assert draft == call(
        "POST",
        path + "/story-drafts",
        seller,
        dict(expectedRevision=1, includeSellerStory=False),
    )
    assert draft["draftId"] != with_story["draftId"]
    active = call(
        "POST",
        path + "/publish",
        seller,
        dict(
            expectedRevision=1,
            draftId=draft["draftId"],
            intro=draft["intro"],
            consent=dict(
                publishIntro=True, publishAvatar=True, publishSellerStory=False
            ),
        ),
    )
    assert active["seller"]["avatarUrl"] == seller_outfits[0]["imageUrl"]
    assert active["story"]["sellerStory"] is None
    assert active["story"]["sourceType"] == "OUTFIT_ONLY"
    key = str(uuid4())
    trade = dict(listingId=listing["id"], mode="EXCHANGE")
    first = call("POST", "/trades", buyer, trade, key, 201)
    assert first == call("POST", "/trades", buyer, trade, key)
    call("POST", "/trades", buyer, trade, str(uuid4()), 409)
    call(
        "POST",
        "/trades",
        buyer,
        dict(listingId="lst_hat", mode="PURCHASE"),
        str(uuid4()),
        201,
    )
    assert call("GET", "/me", buyer)["balance"] == 700
    assert call("GET", "/me", seller)["balance"] == 300
    withdrawn = call("POST", path + "/story/withdraw", seller, dict(expectedRevision=3))
    assert withdrawn["story"] is None and withdrawn["seller"]["avatarUrl"] is None
    assert len(call("GET", "/me/trades", buyer)["items"]) == 2
    print(
        "PASS: analysis, draft privacy, approval, exchange, replay, purchase, balances, withdrawal"
    )

    from concurrent.futures import ThreadPoolExecutor

    second = call(
        "POST",
        "/listings",
        buyer,
        dict(
            itemId="hat",
            outfitAssetId=None,
            sellerTags=[],
            sellerStory=None,
            purchasePrice=100,
            exchangeCondition=None,
        ),
        expected=201,
    )
    second_path = "/listings/" + second["id"]
    draft = call("POST", second_path + "/story-drafts", buyer, dict(expectedRevision=1))
    call(
        "POST",
        second_path + "/publish",
        buyer,
        dict(
            expectedRevision=1,
            draftId=draft["draftId"],
            intro=draft["intro"],
            consent=dict(
                publishIntro=True, publishAvatar=False, publishSellerStory=False
            ),
        ),
    )

    def buy_once(_):
        return client.post(
            "/trades",
            headers={
                "Authorization": "Bearer " + seller,
                "Idempotency-Key": str(uuid4()),
            },
            json={"listingId": second["id"], "mode": "PURCHASE"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(buy_once, range(2)))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert (
        next(r for r in results if r.status_code == 409).json()["error"]["code"]
        == "LISTING_UNAVAILABLE"
    )
    assert call("GET", "/me", buyer)["balance"] == 800
    assert call("GET", "/me", seller)["balance"] == 200
    print("PASS: simultaneous purchase transfers assets once")

    bag = call("GET", "/listings", buyer)["items"]
    added_items = {"moon_clasp", "petal_cape", "petal_bag"}
    assert added_items <= {listing["item"]["id"] for listing in bag}
    for listing in bag:
        if listing["item"]["id"] in added_items:
            assert listing["status"] == "ACTIVE"
            image = client.get(origin + listing["item"]["imageUrl"])
            assert image.status_code == 200
            assert image.headers["content-type"] == "image/png"
            avatar_url = listing["seller"]["avatarUrl"]
            assert avatar_url
            avatar = client.get(origin + avatar_url)
            assert avatar.status_code == 200
            assert avatar.headers["content-type"] == "image/png"
    purchase = call(
        "POST",
        "/trades",
        buyer,
        dict(listingId="lst_moon_clasp", mode="PURCHASE"),
        str(uuid4()),
        201,
    )
    assert purchase["receivedItemId"] == "moon_clasp"
    assert purchase["paidCoins"] == 180
    print("PASS: expanded merchant inventory, images, and purchase")
