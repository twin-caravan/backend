"""SQLite persistence for the local demo state."""

import json
import sqlite3
from contextlib import closing, contextmanager

from config import DB, FIXTURE, ITEMS, OUTFITS


def seed():
    listing = FIXTURE["listingPage"]["items"][0]
    listing = {
        **listing,
        "item": ITEMS["hat"],
        "seller": {**listing["seller"], "avatarUrl": "/assets/moon.jpg"},
        "story": {**listing["story"], "generationMode": "TEMPLATE"},
    }
    return {
        "users": {u["id"]: u for u in FIXTURE["users"]},
        "sessions": {},
        "inventory": {
            u: {
                r["itemId"]: [r["quantity"], r["reservedQuantity"]]
                for r in FIXTURE["inventorySeed"]
                if r["userId"] == u
            }
            for u in OUTFITS.values()
        },
        "listings": {listing["id"]: {"owner": "u_seller", "public": listing}},
        "trades": [],
        "keys": {},
    }


@contextmanager
def database(write=False):
    # The connection context commits on success and rolls back on error.
    with closing(sqlite3.connect(DB, timeout=10)) as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS demo (id INTEGER PRIMARY KEY, state TEXT NOT NULL)"
        )
        conn.execute("INSERT OR IGNORE INTO demo VALUES (1, ?)", (json.dumps(seed()),))
        conn.commit()
        if write:
            # Acquire the write lock before reading stock or idempotency records.
            conn.execute("BEGIN IMMEDIATE")
        state = json.loads(
            conn.execute("SELECT state FROM demo WHERE id=1").fetchone()[0]
        )
        yield state
        if write:
            conn.execute("UPDATE demo SET state=? WHERE id=1", (json.dumps(state),))
