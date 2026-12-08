# 판매자 등록과 구매자 가방 연동

로컬 API는 `http://127.0.0.1:8080/api/v1`을 사용합니다. 요청·응답 전체 스키마는 [OpenAPI 계약](../shared/openapi.json)과 실행 중인 서버의 [Swagger UI](http://127.0.0.1:8080/docs)에서 확인할 수 있습니다.

| 화면 단계 | 요청 | 화면에서 사용할 데이터 |
| --- | --- | --- |
| 데모 계정 접속 | `POST /demo/session` | `{"userId":"u_seller"}` 또는 `{"userId":"u_buyer"}`를 보내고 발급받은 `accessToken`을 이후 요청의 `Authorization: Bearer …`에 사용 |
| 물건과 코디 선택 | `GET /me/inventory`, `GET /me/outfits` | 재고는 `quantity - reservedQuantity`가 2 이상인 물건을 등록할 수 있음. 코디는 `assetId`와 `imageUrl`을 사용 |
| 코디 분석 | `POST /outfits/analyze` | `{"assetId":"moon"}`처럼 목록에서 고른 ID를 전송. 반환된 `tags`를 검토하고 `warnings`가 있으면 표시 |
| 비공개 등록 | `POST /listings` | 아래 예시의 품목·코디·거래 조건을 전송. 반환된 `id`와 `revision`을 보관 |
| 소개 미리보기 | `POST /listings/{id}/story-drafts` | `{"expectedRevision":1,"includeSellerStory":false}`의 버전은 등록 응답에서 가져옴. `draftId`를 보관하고 `intro`를 확인·수정할 수 있게 표시 |
| 공개 확정 | `POST /listings/{id}/publish` | 사용자가 선택한 공개 범위와 최종 소개를 전송. 성공 응답의 `status`는 `ACTIVE` |
| 구매자 가방 | `GET /listings?limit=20` | 구매자 토큰으로 다시 조회. `nextCursor`가 있으면 다음 요청의 `cursor`로 전달. 상품 화면에서는 `GET /listings/{id}` 사용 |

등록 요청 예시입니다. `purchasePrice`와 `exchangeCondition` 중 적어도 하나를 설정합니다.

```json
{
  "itemId": "hat",
  "outfitAssetId": "moon",
  "sellerTags": ["보라색", "별 장식"],
  "sellerStory": null,
  "purchasePrice": 300,
  "exchangeCondition": { "itemId": "brooch", "quantity": 1 }
}
```

공개 요청은 다음 형태입니다. 화면에서는 실제 `revision`, `draftId`, 사용자가 확인한 최종 문구와 체크박스 값을 넣습니다.

```json
{
  "expectedRevision": 1,
  "draftId": "<초안 응답의 draftId>",
  "intro": "별 장식이 들어간 코디를 즐기던 여행자가 맡긴 모자야.",
  "consent": {
    "publishIntro": true,
    "publishAvatar": true,
    "publishSellerStory": false
  }
}
```

- `publishIntro`는 소개 공개 확정에 필요합니다. 공개 전 초안은 판매자만 조회할 수 있고 구매자 가방에 나타나지 않습니다.
- `publishAvatar`는 아바타 이미지 공개 선택입니다. 코디 태그는 공개 상품의 일부로 전달되므로 승인 화면에서 함께 보여주세요. 구매자 화면에서는 `seller.avatarUrl`이 있을 때만 이미지를 표시합니다. 상대 경로는 백엔드 주소를 기준으로 해석합니다.
- `includeSellerStory`는 초안 생성에 사연을 전달할지 결정합니다. `publishSellerStory`는 사연 원문을 응답에 붙일지 결정합니다. 사연을 초안에 사용한 경우 승인 화면에서 최종 문구에 사연 내용이 남아 있는지 확인할 수 있어야 합니다.
- 오류는 `error.code`, `error.message`, `error.requestId`로 전달됩니다. `STALE_REVISION`이면 판매자 토큰으로 현재 상품을 다시 조회하세요. 작성 중 취소할 때 `POST /listings/{id}/withdraw`에 현재 `expectedRevision`을 보내면 예약 재고가 풀립니다.

[실행 가능한 예제](../examples/frontend-flow.mjs)는 코디 선택부터 구매자 가방·상세 조회 및 모의 구매까지 같은 API로 실행합니다. AI 저장소와 백엔드 저장소를 나란히 두고 백엔드에서 `bash scripts/local.sh test-frontend`를 실행하면 임시 DB와 템플릿 AI로 검증할 수 있습니다.

## 응답을 받지 못했을 때

공개 확정이나 철회 요청의 응답을 받지 못하면 판매자 토큰으로 `GET /listings/{id}`를 호출해 서버 상태를 확인합니다. 공개를 보낸 뒤 `ACTIVE`가 확인되면 공개 성공으로 처리합니다. 이미 거래된 경우 `SOLD`가 반환될 수 있습니다. 철회를 보낸 뒤 `CANCELLED`이면 목록을 갱신합니다. 이전 버전으로 다시 요청하면 `409 STALE_REVISION`이 반환될 수 있으므로 서버에서 확인한 상태를 화면에 표시합니다.

## 코디 공개 철회

`POST /listings/{id}/story/withdraw`에 판매자 토큰과 현재 `expectedRevision`을 보냅니다. 구매자 가방과 상세를 다시 조회하면 소개, 아바타, 코디 태그가 제거되고 판매자 표기는 ‘여행자’로 바뀝니다. 판매 중인 상품은 거래할 수 있습니다.

멘트를 생성하는 동안 상품 버전이 바뀌면 `409 STALE_REVISION`을 반환합니다. 화면에서는 기존 멘트를 비우고 상품 상세를 다시 조회한 뒤 새 멘트를 요청할 수 있습니다. 이미 표시한 내용도 상품을 새로 조회할 때 최신 응답으로 교체합니다.

AI 서버 연결이 거부되거나 응답 시간이 초과되면 멘트 응답에 `generationMode: "TEMPLATE"`과 `warnings: ["AI_UNAVAILABLE"]`이 포함됩니다. 코디 공개가 철회된 상품의 대체 멘트는 구매자 코디만 참고합니다.

AI 서버가 응답했지만 외부 모델 호출이나 응답 검증에 실패한 경우, AI 서버의 대체 멘트에는 `MODEL_UNAVAILABLE` 경고가 붙습니다. 두 경우 모두 반환된 `connection`을 화면에 표시할 수 있습니다.

API 응답은 `Cache-Control: no-store`를 반환합니다. 화면 내부에 보관하는 상품 데이터는 재조회 결과로 갱신합니다.
