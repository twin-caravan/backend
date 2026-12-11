# 시연 전 검증과 촬영 순서

백엔드와 AI 저장소를 같은 상위 폴더에 두고, 백엔드 폴더에서 Python 가상환경과 Node.js 22 이상을 준비합니다.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r ../ai/requirements.txt
bash scripts/local.sh verify
```

`verify`는 AI 및 백엔드 테스트, 교환·구매 스모크 테스트, 공개 승인과 구매자 가방 API 연동 예제를 순서대로 실행합니다. 연동 예제마다 별도의 초기 DB를 사용합니다. 백엔드 주소는 `http://127.0.0.1:8080`이며 팀원 화면이 5173 이외의 origin을 쓴다면 실행 전 백엔드에 `FRONTEND_ORIGIN`을 설정합니다.

## 촬영 준비

- 템플릿 촬영은 `bash scripts/local.sh demo`로 시작합니다.
- 실제 모델 촬영은 로컬 환경에 `OPENAI_API_KEY`를 설정한 뒤 `bash scripts/local.sh preflight`로 모델 응답을 확인하고 `bash scripts/local.sh demo-live`를 실행합니다.
- 두 촬영 모드 모두 새 임시 DB로 시작합니다. 종료하고 재실행하면 초기 상태에서 다른 거래 경로를 촬영할 수 있습니다.

## 촬영 동선

1. 판매자로 접속해 별빛 리본 모자와 코디를 선택합니다. 태그를 확인하고 사연 없이 소개 초안을 생성합니다. 소개와 아바타 공개에 동의한 뒤 등록합니다.
2. 구매자로 전환해 가방을 새로 조회합니다. 같은 이름의 기본 상품이 있으므로 승인한 소개로 방금 등록한 상품을 확인합니다. 공개 아바타와 소개, 구매자 코디에 맞춘 상인 멘트를 보여줍니다.
3. 교환을 확정하고 구매자 옷장에서 지급된 모자를 확인합니다. 모의 구매 장면은 초기 상태에서 다시 실행해 구매 후 잔액이 1,000에서 700으로 바뀌는 것을 보여줍니다.
4. 공개 철회 장면을 찍을 경우 거래 전에 판매자로 철회한 뒤 구매자로 전환합니다. 상품을 다시 조회해 소개·아바타·태그가 사라진 상태와 새 멘트를 확인합니다.

화면 연결에는 [판매자 등록과 구매자 가방 API](seller-publication-api.md)를 사용합니다. 판매자 화면을 연결하기 전에는 [백엔드 실행 예제](../examples/frontend-flow.mjs)로 같은 등록 흐름을 검증할 수 있습니다.

## OpenAI 결제 없이 로컬 모델로 촬영

[Ollama](https://ollama.com/download)를 설치하고 별도 터미널에서 `OLLAMA_NO_CLOUD=1 ollama serve`로 로컬 서버를 띄웁니다. 다른 터미널에서 이미지 입력을 지원하는 모델을 내려받습니다.

```sh
ollama pull gemma3:4b
AI_PROVIDER=ollama bash scripts/local.sh preflight
AI_PROVIDER=ollama bash scripts/local.sh demo-live
```

기본 모델은 `gemma3:4b`입니다. 다른 Ollama 모델을 쓰려면 이미지 입력과 구조화 출력을 지원하는 모델을 내려받고 `AI_MODEL`에 지정합니다. 모델은 로컬에서 추론하며 OpenAI API 키 없이 실행됩니다. 첫 실행은 모델 적재 시간이 걸리므로 촬영 전에 `preflight`를 실행하세요. 실패하면 API는 템플릿으로 전환하고 `preflight`는 실패 원인을 표시합니다.

## Gemini API로 촬영

백엔드 폴더의 `.gemini-key` 파일에 [Google AI Studio](https://aistudio.google.com/apikey)에서 발급한 API 키 한 줄을 저장합니다. 따옴표나 변수명 없이 키만 넣습니다. 파일은 Git에서 제외되며, 로컬 실행기가 키를 AI 프로세스에만 전달합니다. 이미 `GEMINI_API_KEY` 환경변수를 설정했다면 그 값을 우선 사용합니다.

```sh
AI_PROVIDER=gemini bash scripts/local.sh preflight
AI_PROVIDER=gemini bash scripts/local.sh demo-live
```

기본 모델은 `gemini-3.5-flash-lite`입니다. 프로젝트에서 다른 Gemini 모델을 사용하려면 `AI_MODEL`을 지정합니다. [모델별 Google 요금과 무료 한도](https://ai.google.dev/gemini-api/docs/pricing)는 프로젝트에서 확인하세요. 촬영 전 점검은 데모 이미지 두 장, 상품 소개 두 건, 구매자 맞춤 멘트 한 건을 Gemini에 요청합니다. Gemini가 일시적인 HTTP 503을 반환하면 남은 호출 시간 안에서 한 번 재시도합니다. 모델 응답을 받지 못하면 API는 템플릿으로 전환하고 촬영 전 점검은 실패로 표시합니다.

로컬 모델로 돌아갈 때는 서버를 종료하고 `AI_PROVIDER=ollama bash scripts/local.sh demo-live`로 다시 실행합니다. API 응답 형식은 두 모드에서 같습니다.
