"""Inventory and listing lookups shared by listing and trade operations."""

from errors import fail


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
