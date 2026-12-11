# Twin Caravan backend

## 새 클론에서 시작하기

Python 3.11 이상과 Node.js 22.18 이상을 준비합니다. 아래 명령은 세 저장소를 같은 폴더에 둡니다.

```sh
git clone https://github.com/twin-caravan/backend.git
git clone https://github.com/twin-caravan/ai.git
git clone https://github.com/twin-caravan/frontend.git
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r ../ai/requirements.txt
bash scripts/local.sh demo
```

다른 터미널에서 `frontend`로 이동해 `npm ci && npm run dev -- --strictPort`를 실행하고 [웹앱](http://127.0.0.1:5173/)을 엽니다. 기본 데모는 키 없이 임시 DB와 템플릿 AI로 시작합니다.

실제 Gemini를 사용하려면 백엔드의 Git 제외 파일 `.gemini-key`에 본인 키를 한 줄로 저장한 뒤 `AI_PROVIDER=gemini bash scripts/local.sh demo-live`로 서버를 시작합니다. [촬영 가이드](docs/rehearsal.md#gemini-api로-촬영)에 사전 점검 명령이 있습니다.

기본 포트가 사용 중이면 백엔드 실행 명령 앞에 `CARAVAN_BACKEND_PORT=18080 CARAVAN_AI_PORT=18001 FRONTEND_ORIGIN=http://127.0.0.1:15173`를 붙입니다. 프론트는 `VITE_API_ORIGIN=http://127.0.0.1:18080 npm run dev -- --host 127.0.0.1 --port 15173 --strictPort`로 실행합니다.

## 서버 설정과 검증

Python 3.11 이상. 저장소 안에서 가상환경을 만들고 requirements.txt를 설치합니다.

```sh
python -m uvicorn main:app --host 127.0.0.1 --port 8080
```

API 문서는 http://127.0.0.1:8080/docs 에서 볼 수 있습니다. 프론트의 API origin은 http://127.0.0.1:8080 입니다. 다른 로컬 포트를 사용하면 FRONTEND_ORIGIN을 설정합니다.

기본 AI 주소는 http://127.0.0.1:8001 입니다. AI_BASE_URL과 AI_INTERNAL_KEY를 환경변수로 지정할 수 있습니다. 로컬 데모 전용 SQLite 파일은 첫 요청에 자동 생성됩니다. 촬영을 처음부터 다시 시작하려면 아래의 `demo` 모드를 사용하세요. 테스트는 별도 새 파일을 사용하는 서버에서 python smoke.py로 실행합니다.

데모 자산은 가상이며 실제 결제는 없습니다. 운영 환경에서는 데모 인증을 교체해야 합니다.

두 저장소를 같은 상위 폴더에 클론했다면 백엔드 디렉터리에서 아래처럼 실행합니다.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
bash scripts/local.sh test
bash scripts/local.sh
```

`bash scripts/local.sh demo`는 촬영용 초기 재고가 담긴 임시 DB와 템플릿 AI를 사용합니다. 준비 메시지가 표시되면 프론트에서 http://127.0.0.1:8080 으로 연결하세요. Ctrl+C로 종료하면 임시 DB를 정리합니다. 다음 실행은 초기 재고에서 시작하며 기존 시연 DB 파일은 보존됩니다.

test 모드는 임시 DB와 템플릿 AI를 사용합니다. 일반 실행에서 실제 모델을 사용하려면 실행 전 OPENAI_API_KEY를 로컬 환경에 설정합니다.

등록 화면은 GET /api/v1/me/outfits에서 assetId와 이미지 경로를 받습니다. 이미지 경로는 백엔드 주소를 기준으로 해석합니다.

소개 초안 생성 시 includeSellerStory의 기본값은 false입니다. true를 선택하면 사연이 모델에 전달되고 초안에 반영될 수 있습니다. 승인 화면은 전체 소개를 보여주고, 사연 원문을 별도 공개하는 선택과 구분합니다.

촬영 전에 AI 저장소의 최신 main을 받아 두고, 로컬 환경에 OPENAI_API_KEY를 설정한 뒤 `bash scripts/local.sh preflight`를 실행합니다. 두 서버가 공유 내부 키로 실행되며, 샘플 이미지 두 장의 분석과 소개를 실제 모델로 확인한 뒤 종료합니다. 이 점검은 모델 API를 다섯 번 호출하며 임시 DB를 사용합니다.

프론트 연동을 확인할 때는 새 시연 DB로 두 서버를 띄운 뒤 Node.js 22 이상에서 `node examples/frontend-flow.mjs`를 실행합니다. 예제는 코디 목록에서 ID를 가져와 소개를 승인하고, 구매자로 전환해 같은 키로 구매를 재시도합니다. 실행 시 시연 DB의 자산이 바뀝니다.

상품·아바타 이미지의 상대 경로는 백엔드 주소를 기준으로 조합합니다. 역할을 바꿀 때 프론트 캐시를 비우고, 거래 성공 후에는 잔액·옷장·상품 상세를 다시 조회합니다. 사연 포함 생성과 원문 공개 동의는 각각 별도 입력입니다.

프론트 연동 예제를 독립된 임시 DB에서 확인하려면 Node.js 22 이상에서 `bash scripts/local.sh test-frontend`를 실행합니다. PR에서도 같은 명령을 실행합니다.

## 백엔드 구조

- `main.py`가 HTTP 요청 검증과 오류 응답을 처리합니다.
- `marketplace.py`가 세션, 등록, 소개 승인 흐름을 조율합니다.
- `trade.py`가 소유권과 잔액을 이전하고 재시도 결과를 기록합니다.
- `storage.py`가 SQLite 읽기와 쓰기 트랜잭션을 관리합니다.
- `ai_client.py`가 AI 호출, 응답 스키마 검증, 템플릿 전환을 처리합니다.

거래는 쓰기 잠금을 획득한 뒤 재고를 읽고, 자산 변경과 재시도 기록을 함께 저장합니다. 소개 생성은 DB 쓰기 잠금 밖에서 실행하고 결과를 저장하기 전에 등록 상태와 버전을 다시 확인합니다.

Python은 Ruff로 검사하고 포맷합니다. 프론트 연동 예제는 Prettier로 포맷하며, 두 검사 모두 PR에서 실행합니다.

연동 예제는 CORS 사전 요청과 구매자 연결 멘트도 검사합니다. 기본값과 다른 프론트 주소를 쓰는 경우 서버의 FRONTEND_ORIGIN과 예제의 DEMO_FRONTEND_ORIGIN을 같은 주소로 설정합니다.

[판매자 등록과 구매자 가방 API 명세](docs/seller-publication-api.md)에는 화면별 요청, 공개 동의 필드, 실패 시 처리와 실행 예제가 들어 있습니다.

[최종 시연 가이드](docs/rehearsal.md)에서 일괄 검증 명령과 촬영 모드별 실행 방법을 확인할 수 있습니다.

### 거래 적용 순서

`trade.py`는 기존 거래 영수증을 먼저 확인하고, 새 요청이면 상품 상태와 판매자 예약 재고를 검사합니다. 구매와 교환의 정산 규칙은 독립된 함수가 담당합니다. 공통 흐름에서 판매자 재고를 확정하고 구매자 옷장과 영수증을 기록합니다. 호출자가 여는 SQLite 쓰기 트랜잭션이 이 변경들을 한 번에 커밋합니다.
