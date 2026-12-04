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
const { tags } = await api("/outfits/analyze", {
  token: seller,
  body: { assetId: outfit.assetId },
});
const listing = await api("/listings", {
  token: seller,
  body: {
    itemId: "hat",
    outfitAssetId: outfit.assetId,
    sellerTags: tags,
    sellerStory: null,
    purchasePrice: 300,
    exchangeCondition: { itemId: "brooch", quantity: 1 },
  },
});
const path = `/listings/${listing.id}`;
const draft = await api(path + "/story-drafts", {
  token: seller,
  body: {
    expectedRevision: listing.revision,
    includeSellerStory: false,
  },
});
await api(path + "/publish", {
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
});

const buyer = (await api("/demo/session", { body: { userId: "u_buyer" } }))
  .accessToken;
const item = await api(path, { token: buyer });
if (!item.seller.avatarUrl || !item.story?.intro)
  throw new Error("공개 코디·소개 누락");
const [buyerOutfit] = await api("/me/outfits", { token: buyer });
const buyerAnalysis = await api("/outfits/analyze", {
  token: buyer,
  body: { assetId: buyerOutfit.assetId },
});
const { connection } = await api(path + "/connection", {
  token: buyer,
  body: {
    buyerTags: buyerAnalysis.tags,
    request: "내 코디에 어울리는 점을 알려줘.",
  },
});
if (!connection.trim()) throw new Error("구매자 연결 멘트 누락");
const afterConnection = await api(path, { token: buyer });
if (afterConnection.story?.intro !== item.story.intro) {
  throw new Error("구매자 연결 멘트가 판매자 승인 소개를 변경했습니다.");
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
console.log(`구매 완료 · ${item.item.name} · 잔액 ${me.balance} DEMO_COIN`);
