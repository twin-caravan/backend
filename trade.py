"""Apply a trade inside the caller’s SQLite write transaction."""

from uuid import UUID, uuid4

from errors import fail
from inventory import listing_row, stock
from timestamps import now


def trade(state, user, idempotency_key, body):
    try:
        key = user + ":" + str(UUID(idempotency_key))
    except ValueError:
        fail("INVALID_IDEMPOTENCY_KEY", 422)
    previous = state["keys"].get(key)
    if previous:
        if previous[0] != body:
            fail("IDEMPOTENCY_CONFLICT")
        return previous[1], True
    row = listing_row(state, body["listingId"])
    listing, seller = row["public"], row["owner"]
    if seller == user:
        fail("SELF_TRADE")
    if listing["status"] != "ACTIVE":
        fail("LISTING_UNAVAILABLE")
    item_id = listing["item"]["id"]
    reserved = stock(state, seller, item_id)
    if reserved[1] < 1 or reserved[0] < 1:
        fail("LISTING_UNAVAILABLE")
    # The write transaction covers settlement, inventory transfer, and the receipt.
    if body["mode"] == "PURCHASE":
        paid = _settle_purchase(state, user, seller, listing["purchasePrice"])
        sent = []
    else:
        paid = 0
        sent = _settle_exchange(state, user, seller, listing["exchangeCondition"])

    reserved[0] -= 1
    reserved[1] -= 1
    stock(state, user, item_id)[0] += 1
    listing.update(status="SOLD", revision=listing["revision"] + 1)
    result = dict(
        id=uuid4().hex,
        listingId=listing["id"],
        mode=body["mode"],
        status="COMPLETED",
        receivedItemId=item_id,
        receivedQuantity=1,
        paidCoins=paid,
        sentItems=sent,
        createdAt=now(),
    )
    state["trades"].append(dict(people=[user, seller], data=result))
    state["keys"][key] = [body, result]
    return result, False


def _settle_purchase(state, buyer, seller, price):
    if price is None:
        fail("INVALID_STATE")
    if state["users"][buyer]["balance"] < price:
        fail("INSUFFICIENT_BALANCE")
    state["users"][buyer]["balance"] -= price
    state["users"][seller]["balance"] += price
    return price


def _settle_exchange(state, buyer, seller, terms):
    if terms is None:
        fail("INVALID_STATE")
    item_id, quantity = terms["itemId"], terms["quantity"]
    owned = stock(state, buyer, item_id)
    # Copies reserved for another listing cannot fund this exchange.
    if owned[0] - owned[1] < quantity:
        fail("INSUFFICIENT_ITEMS")
    owned[0] -= quantity
    stock(state, seller, item_id)[0] += quantity
    return [terms]
