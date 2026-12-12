<div align="center">

# 트윈 캐러밴 · 백엔드

**FastAPI · SQLite**

<p>
<a href="https://twin-caravan.github.io/.github/"><img src="https://raw.githubusercontent.com/twin-caravan/.github/main/profile/images/chip-video.png" alt="시연영상 보기" width="139"></a> &nbsp; <a href="https://github.com/twin-caravan/backend#새-클론에서-시작하기"><img src="https://raw.githubusercontent.com/twin-caravan/.github/main/profile/images/chip-quickstart.png" alt="로컬에서 실행하기" width="154"></a>
</p>

</div>


판매자가 맡긴 재고와 공개 동의를 관리하고, 교환·구매 결과를 양쪽 옷장과 거래 내역에 반영해요.

## 새 클론에서 시작하기

**Python 3.11 이상 · Node.js 22.18 이상**

세 저장소를 같은 상위 폴더에 받아요.

```sh
git clone https://github.com/twin-caravan/backend.git
git clone https://github.com/twin-caravan/ai.git
git clone https://github.com/twin-caravan/frontend.git
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r ../ai/requirements.txt
bash scripts/local.sh demo
```

다른 터미널에서 `frontend` 폴더로 이동해 `npm ci && npm run dev -- --strictPort`를 실행해요.

[웹앱 열기](http://127.0.0.1:5173/) · [로컬 API 명세](http://127.0.0.1:8080/docs)

### 실행 모드

| 모드 | 명령 | 동작 |
| --- | --- | --- |
| 기본 데모 | `bash scripts/local.sh demo` | 임시 DB와 템플릿 AI로 시작 |
| Gemini 데모 | `AI_PROVIDER=gemini bash scripts/local.sh demo-live` | 임시 DB와 실제 모델 호출 |
| 전체 검증 | `bash scripts/local.sh verify` | 단위 테스트, 거래 스모크 테스트, 프론트 연동 예제 |

Gemini 모드는 백엔드의 Git 제외 파일 `.gemini-key`에 본인의 키를 한 줄로 저장한 뒤 실행해요. Ollama 및 사전 점검 명령은 [시연 가이드](docs/rehearsal.md#gemini-api로-촬영)에 있어요.

<details>
<summary>기본 포트가 사용 중일 때</summary>

백엔드는 8080, AI는 8001, 프론트는 5173을 사용해요. 기존 서버를 둔 채 별도 포트에서 실행하려면 아래처럼 주소를 맞춰요.

```sh
# backend
CARAVAN_BACKEND_PORT=18080 CARAVAN_AI_PORT=18001 FRONTEND_ORIGIN=http://127.0.0.1:15173 bash scripts/local.sh demo

# frontend
VITE_API_ORIGIN=http://127.0.0.1:18080 npm run dev -- --host 127.0.0.1 --port 15173 --strictPort
```

</details>

## 처리 흐름

| 코드 | 담당 |
| --- | --- |
| [`main.py`](main.py) | HTTP 요청 검증과 오류 응답 |
| [`marketplace.py`](marketplace.py) | 세션, 상품 등록 및 소개 승인 |
| [`inventory.py`](inventory.py) · [`trade.py`](trade.py) | 재고 예약, 구매·교환 정산, 멱등성 키에 연결된 영수증 |
| [`storage.py`](storage.py) | SQLite 읽기와 쓰기 트랜잭션 |
| [`ai_client.py`](ai_client.py) | AI 요청, 응답 검증, 템플릿 전환 |

재고·잔액 이전과 거래 영수증은 하나의 쓰기 트랜잭션에서 저장해요. AI 소개 생성은 쓰기 잠금 밖에서 실행하고, 저장 전에 상품 상태와 버전을 다시 검사해요. 코디 이미지 공개, 소개에 사연 사용, 사연 원문 공개는 각각 처리해요.

[판매자 등록과 구매자 가방 API](docs/seller-publication-api.md) · [연동 예제](examples/frontend-flow.mjs) · [시연·검증 가이드](docs/rehearsal.md)
