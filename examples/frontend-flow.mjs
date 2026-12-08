import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";

const origin = process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8080";
async function api(path, { token, body, key } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch(new URL("/api/v1" + path, origin), {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  assert.equal(response.headers.get("cache-control"), "no-store");
  const data = await response.json();
  if (!response.ok)
    throw new Error(`${response.status} ${data.error?.code ?? path}`);
  return data;
}

// Node does not enforce CORS. Check the preflight response a browser needs.
const frontendOrigin =
  process.env.DEMO_FRONTEND_ORIGIN ?? "http://localhost:5173";
const preflight = await fetch(new URL("/api/v1/trades", origin), {
  method: "OPTIONS",
  headers: {
    Origin: frontendOrigin,
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers":
      "authorization,content-type,idempotency-key",
  },
});
if (
  !preflight.ok ||
  preflight.headers.get("access-control-allow-origin") !== frontendOrigin
) {
  throw new Error("브라우저 거래 요청이 CORS에서 차단됩니다.");
}

const seller = (await api("/demo/session", { body: { userId: "u_seller" } }))
  .accessToken;
const [outfit] = await api("/me/outfits", { token: seller });
const image = await fetch(new URL(outfit.imageUrl, origin));
if (!image.ok) throw new Error("등록 화면 이미지 조회 실패");
await image.arrayBuffer();
const { tags, warnings } = await api("/outfits/analyze", {
  token: seller,
  body: { assetId: outfit.assetId },
});
assert.ok(tags.length > 0);
assert.ok(!warnings.includes("AI_UNAVAILABLE"));
const registration = {
  token: seller,
  body: {
    itemId: "hat",
    outfitAssetId: outfit.assetId,
    sellerTags: tags,
    sellerStory: null,
    purchasePrice: 300,
    exchangeCondition: { itemId: "brooch", quantity: 1 },
  },
};
const originalStock = (await api("/me/inventory", { token: seller })).find(
  ({ item }) => item.id === registration.body.itemId,
);
const cancelledDraft = await api("/listings", registration);
const withdrawPath = `/listings/${cancelledDraft.id}/withdraw`;
const withdrawal = {
  token: seller,
  body: { expectedRevision: cancelledDraft.revision },
};
const cancelled = await api(withdrawPath, withdrawal);
assert.equal(cancelled.status, "CANCELLED");
await assert.rejects(api(withdrawPath, withdrawal), /409 STALE_REVISION/);
assert.deepEqual(
  (await api("/me/inventory", { token: seller })).find(
    ({ item }) => item.id === registration.body.itemId,
  ),
  originalStock,
);
const listing = await api("/listings", registration);
const buyer = (await api("/demo/session", { body: { userId: "u_buyer" } }))
  .accessToken;
async function findInBuyerBag(id) {
  const query = new URLSearchParams({ limit: "1" });
  do {
    const { items, nextCursor } = await api(`/listings?${query}`, {
      token: buyer,
    });
    const match = items.find((item) => item.id === id);
    if (match) return match;
    if (nextCursor === null) return undefined;
    query.set("cursor", nextCursor);
  } while (true);
}

assert.equal(await findInBuyerBag(listing.id), undefined);
const path = `/listings/${listing.id}`;
const draft = await api(path + "/story-drafts", {
  token: seller,
  body: {
    expectedRevision: listing.revision,
    includeSellerStory: false,
  },
});
assert.ok(draft.intro.trim());
assert.ok(!draft.warnings.includes("AI_UNAVAILABLE"));
const publication = {
  token: seller,
  body: {
    expectedRevision: listing.revision,
    draftId: draft.draftId,
    intro: draft.intro,
    consent: {
      publishIntro: true,
      publishAvatar: true,
      publishSellerStory: false,
    },
  },
};
await assert.rejects(
  api(path + "/publish", {
    ...publication,
    body: {
      ...publication.body,
      consent: { ...publication.body.consent, publishIntro: false },
    },
  }),
  /409 INVALID_STATE/,
);
assert.equal(await findInBuyerBag(listing.id), undefined);
await api(path + "/publish", publication);
await assert.rejects(api(path + "/publish", publication), /409 STALE_REVISION/);
const recovered = await api(path, { token: seller });
assert.equal(recovered.status, "ACTIVE");
assert.equal(recovered.revision, listing.revision + 1);
assert.equal(await findInBuyerBag(cancelledDraft.id), undefined);

const item = await findInBuyerBag(listing.id);
assert.ok(item);
assert.equal(item.status, "ACTIVE");
assert.equal(item.story.intro, draft.intro);
assert.equal(item.story.sellerStory, null);
assert.deepEqual(item.seller.tags, tags);
assert.ok(item.seller.avatarUrl);
assert.ok((await fetch(new URL(item.seller.avatarUrl, origin))).ok);
assert.deepEqual(await api(path, { token: buyer }), item);
const [buyerOutfit] = await api("/me/outfits", { token: buyer });
const buyerAnalysis = await api("/outfits/analyze", {
  token: buyer,
  body: { assetId: buyerOutfit.assetId },
});
const connectionRequest = {
  token: buyer,
  body: {
    buyerTags: buyerAnalysis.tags,
    request: "내 코디에 어울리는 점을 알려줘.",
  },
};
const connectionResult = await api(path + "/connection", connectionRequest);
assert.ok(connectionResult.connection.trim());
if (
  connectionResult.generationMode === "TEMPLATE" &&
  tags.includes("별 장식") &&
  buyerAnalysis.tags.includes("별 장식")
) {
  assert.match(connectionResult.connection, /별 장식/);
}
assert.ok(!connectionResult.warnings.includes("AI_UNAVAILABLE"));
const afterConnection = await api(path, { token: buyer });
if (afterConnection.story?.intro !== item.story.intro) {
  throw new Error("구매자 연결 멘트가 판매자 승인 소개를 변경했습니다.");
}

await api(path + "/story/withdraw", {
  token: seller,
  body: { expectedRevision: item.revision },
});
const redacted = await findInBuyerBag(listing.id);
assert.ok(redacted);
assert.equal(redacted.status, "ACTIVE");
assert.equal(redacted.story, null);
assert.equal(redacted.seller.avatarUrl, null);
assert.deepEqual(redacted.seller.tags, []);
assert.equal(redacted.seller.nickname, "여행자");

const afterWithdrawal = await api(path + "/connection", connectionRequest);
assert.ok(afterWithdrawal.connection.trim());
assert.ok(!afterWithdrawal.warnings.includes("AI_UNAVAILABLE"));
if (
  afterWithdrawal.generationMode === "TEMPLATE" &&
  buyerAnalysis.tags[0] === "초록색"
) {
  assert.match(afterWithdrawal.connection, /초록색/);
  assert.doesNotMatch(afterWithdrawal.connection, /별 장식/);
}

const trade = {
  token: buyer,
  key: randomUUID(),
  body: { listingId: listing.id, mode: "PURCHASE" },
};
const first = await api("/trades", trade);
const retry = await api("/trades", trade);
if (first.id !== retry.id)
  throw new Error("재시도에서 거래 ID가 달라졌습니다.");
const [me, inventory] = await Promise.all([
  api("/me", { token: buyer }),
  api("/me/inventory", { token: buyer }),
]);
if (
  !inventory.some(
    ({ item, quantity }) => item.id === first.receivedItemId && quantity > 0,
  )
) {
  throw new Error("구매 아이템 누락");
}
if (
  me.balance !== 700 ||
  (await api(path, { token: buyer })).status !== "SOLD"
) {
  throw new Error(
    "새 데모 DB에서 구매 후 잔액 또는 등록 상태가 예상과 다릅니다.",
  );
}
assert.equal(await findInBuyerBag(listing.id), undefined);
console.log(`구매 완료 · ${item.item.name} · 잔액 ${me.balance} DEMO_COIN`);
