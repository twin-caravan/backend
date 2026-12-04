# Twin Caravan backend
Python 3.11 이상. 저장소 안에서 가상환경을 만들고 requirements.txt를 설치합니다.

```sh
python -m uvicorn main:app --host 127.0.0.1 --port 8080
```

API 문서는 http://127.0.0.1:8080/docs 에서 볼 수 있습니다. 프론트의 API origin은 http://127.0.0.1:8080 입니다. 다른 로컬 포트를 사용하면 FRONTEND_ORIGIN을 설정합니다.

기본 AI 주소는 http://127.0.0.1:8001 입니다. AI_BASE_URL과 AI_INTERNAL_KEY를 환경변수로 지정할 수 있습니다. 로컬 데모 전용 SQLite 파일은 첫 요청에 자동 생성됩니다. 처음부터 촬영하려면 CARAVAN_DB를 새로운 파일 경로로 설정하고 서버를 다시 시작하세요. 테스트는 별도 새 파일을 사용하는 서버에서 python smoke.py로 실행합니다.

데모 자산은 가상이며 실제 결제는 없습니다. 운영 환경에서는 데모 인증을 교체해야 합니다.

두 저장소를 같은 상위 폴더에 클론했다면 백엔드 디렉터리에서 아래처럼 실행합니다.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
bash scripts/local.sh test
bash scripts/local.sh
```

test 모드는 임시 DB와 템플릿 AI를 사용합니다. 일반 실행에서 실제 모델을 사용하려면 실행 전 OPENAI_API_KEY를 로컬 환경에 설정합니다.

등록 화면은 GET /api/v1/me/outfits에서 assetId와 이미지 경로를 받습니다. 이미지 경로는 백엔드 주소를 기준으로 해석합니다.

소개 초안 생성 시 includeSellerStory의 기본값은 false입니다. true를 선택하면 사연이 모델에 전달되고 초안에 반영될 수 있습니다. 승인 화면은 전체 소개를 보여주고, 사연 원문을 별도 공개하는 선택과 구분합니다.

촬영 전에 AI 저장소의 최신 main을 받아 두고, 로컬 환경에 OPENAI_API_KEY를 설정한 뒤 `bash scripts/local.sh preflight`를 실행합니다. 두 서버가 공유 내부 키로 실행되며, 샘플 이미지 두 장의 분석과 소개를 실제 모델로 확인한 뒤 종료합니다. 이 점검은 모델 API를 네 번 호출하며 임시 DB를 사용합니다.

프론트 연동을 확인할 때는 새 시연 DB로 두 서버를 띄운 뒤 Node.js 22 이상에서 `node examples/frontend-flow.mjs`를 실행합니다. 예제는 코디 목록에서 ID를 가져와 소개를 승인하고, 구매자로 전환해 같은 키로 구매를 재시도합니다. 실행 시 시연 DB의 자산이 바뀝니다.

상품·아바타 이미지의 상대 경로는 백엔드 주소를 기준으로 조합합니다. 역할을 바꿀 때 프론트 캐시를 비우고, 거래 성공 후에는 잔액·옷장·상품 상세를 다시 조회합니다. 사연 포함 생성과 원문 공개 동의는 각각 별도 입력입니다.

프론트 연동 예제를 독립된 임시 DB에서 확인하려면 Node.js 22 이상에서 `bash scripts/local.sh test-frontend`를 실행합니다. PR에서도 같은 명령을 실행합니다.
