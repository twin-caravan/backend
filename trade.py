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
        outgoing = stock(state, user, terms["itemId"])
        if outgoing[0] - outgoing[1] < terms["quantity"]:
            fail("INSUFFICIENT_ITEMS")
        outgoing[0] -= terms["quantity"]
        stock(state, seller, terms["itemId"])[0] += terms["quantity"]
        sent = [terms]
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
