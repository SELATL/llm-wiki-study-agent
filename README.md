# Study Agent OS

강의 자료와 풀이 기록을 Obsidian에서 읽을 수 있는 Markdown으로 관리하는 개인용 AI 학습 에이전트입니다. 과목별로 시험을 출제하고 답안을 채점합니다. LLM Wiki에는 반복 오답과 오개념을 모아 다음 복습에 활용합니다.

- **1:1 Interview**에서 선택한 자료를 바탕으로 꼬리 질문을 받고 이해가 부족한 부분을 확인합니다.
- **공학 시각화**로 수식과 그래프를 살펴보고 시험지를 PDF로 내려받습니다.
- **Tailscale**로 같은 네트워크의 iPad에서 Mac의 대시보드에 접속합니다.

## macOS에서 시작하기

Python 3.11 이상, Node.js 22.12 이상과 npm이 필요합니다. 런처는 nvm과 Homebrew 설치를 자동으로 찾습니다. 한글 PDF에는 한글 지원 TTF가 필요하고, 스캔 자료 OCR에는 Tesseract와 한국어·영어 언어 데이터가 필요합니다.

저장소 루트에서 처음 설치할 때 실행합니다. 예제 설정은 기존 파일을 덮어쓰지 않습니다.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci)
cp -n .env.example .env
cp -n frontend/.env.example frontend/.env
```

서버를 켜고 대시보드를 엽니다.

```bash
scripts/launcher.sh start
scripts/launcher.sh open
```

### 1분 시작: 대시보드 `⚙️ 설정`

처음 열면 `⚙️ 설정` 창이 자동으로 뜹니다. 나중에는 오른쪽 위 `⚙️ 설정` 버튼으로 엽니다. 입력한 값은 이 컴퓨터의 `.runtime/user_config.json`(권한 0600, Git 제외)에만 저장되고, 저장하면 재시작 없이 바로 적용됩니다.

1. **LLM 백엔드**를 고르고 `연결 테스트`를 누릅니다.
   - **Direct API**: OpenAI, Anthropic, 또는 OpenAI 호환 Base URL(학교 AI 게이트웨이, OpenRouter, 로컬 Ollama `http://127.0.0.1:11434/v1` 등)을 고르고 모델명과 API 키를 넣습니다. 키는 화면에 다시 표시되지 않고 `sk-...1234`처럼 가려집니다. 원격 주소는 https만 허용합니다.
   - **Claude Code / Codex CLI**: 이 컴퓨터에 `claude` 또는 `codex`가 설치되어 로그인되어 있으면 `감지됨` 배지가 붙습니다. 도구·MCP·웹 검색을 끄고(Codex는 읽기 전용 샌드박스까지) 모델 응답만 받습니다. CLI 백엔드는 이미지 입력을 쓰지 않으므로 시험지 그림 교차 검수는 건너뛰고 시험지는 그대로 만듭니다.
   - **Hermes**: 루트 `.env`의 `HERMES_CMD`, `MODEL_CHOICES`, `TASK_MODELS`를 그대로 씁니다(아래 고급 설정).
2. **옵시디언 볼트**에 볼트의 절대 경로를 넣고 `경로 확인`을 누릅니다. 옵시디언 볼트면 `.obsidian` 배지가 붙습니다. 처음 쓰는 볼트면 `Wiki 구조 초기화`로 `00_System/courses.yml`과 `weakness_log.md`를 만듭니다. 기존 파일은 덮어쓰지 않습니다. 옵시디언을 아직 쓰지 않는다면 `기본 체험 폴더 사용`으로 프로젝트 안의 `workspace_vault/`(Git 제외)를 만듭니다.
3. **프로필**에 워크스페이스 이름과 선택 사항인 프로필 이름을 적고 `저장`합니다. `사진 업로드`는 PNG, JPEG, WebP 형식의 2 MiB 이하 사진을 받습니다. 사진은 다른 설정과 별도로 `.runtime/avatar.<ext>`에 저장되며 사이드바에 즉시 표시됩니다. `기본으로 복원`을 누르면 업로드한 사진을 삭제하고 `AVATAR_URL` 또는 `/avatar.svg`를 표시합니다.
4. 왼쪽 `+ 새 과목 추가`로 과목을 만들고 강의 자료를 올립니다. 과목 폴더(`01_Lectures`…`05_Wiki`)와 그림 폴더 `assets/`는 과목마다 자동으로 생깁니다.

LLM을 연결하기 전에는 `fixture` 모드로, 모델 호출 없이 정해진 예시 응답으로 동작합니다. 실제 모델로 보내도 되는 자료만 올리세요.

### 설정 우선순위

`⚙️ 설정`에서 저장한 값이 루트 `.env`보다 우선합니다. 비워 둔 항목과, `user_config.json`이 없을 때는 `.env`(`RUNNER_MODE`, `HERMES_CMD`, `VAULT_PATH`, `APP_NAME` 등)를 그대로 씁니다. 키는 브라우저에 공개되는 `VITE_` 변수나 저장소에 넣지 마세요. 세부 계약은 [HTTP API](API_SPEC.md)의 "설정과 온보딩" 절에 있습니다.

## 고급 설정: Hermes와 `.env`

인증을 마친 Hermes CLI를 쓰려면 루트 `.env`에서 `HERMES_CMD`를 예제의 JSON 배열로 교체하고 Python, `hermes_runner.py`, Hermes 실행 파일의 절대 경로를 지정합니다. `RUNNER_MODE=live`로 바꾼 뒤 재시작하세요. 선택 모델과 작업별 기본값은 `MODEL_CHOICES`, `TASK_MODELS`로 설정합니다. 볼트를 `.env`로 지정하려면 `VAULT_PATH`에 절대 경로를 넣습니다. 샘플 과목이 든 볼트로 시작하려면 새 폴더에 `tests/fixtures/vault`를 복사하세요(`mkdir "$HOME/StudyVault" && cp -R tests/fixtures/vault/. "$HOME/StudyVault/"`).

## 실행 관리와 iPad 접속

```bash
scripts/launcher.sh restart
scripts/launcher.sh status
scripts/launcher.sh url
scripts/launcher.sh stop
```

백엔드는 `127.0.0.1:8000`에서 실행합니다. 프론트엔드는 Tailscale의 활성 IPv4 주소가 있으면 해당 주소의 5173 포트에, 없으면 로컬에만 열립니다. Mac과 iPad를 같은 tailnet에 연결하고 `url`이 출력한 주소를 Safari에서 여세요. `frontend/.env`의 `VITE_API_BASE_URL`은 비워 두세요. 별도 로그인 기능이 없으므로 신뢰하는 기기만 접근하도록 제한하고 인터넷에 공개하지 마세요.

설정 변경 후에는 재시작합니다. 로그는 `.runtime/logs/`에 있습니다. 선택 사항인 `scripts/build_app.sh`는 현재 프로젝트를 가리키는 macOS 앱을 만듭니다. 앱 아이콘은 저장소에 포함되지 않으므로, 원하면 먼저 `scripts/make_icns.sh <정사각형에 가까운 PNG>`로 `scripts/StudyAgent.icns`를 만드세요. 아이콘이 없으면 기본 아이콘으로 빌드됩니다.

## 개발 검증

```bash
.venv/bin/python -m pytest -q
(cd frontend && npm run typecheck && npm run build && node scripts/check-settings.mjs && node scripts/check-visualization.mjs)
```

테스트는 저장소의 샘플 볼트를 복사해 사용합니다. [프론트엔드 안내](frontend/README.md)와 [HTTP API](API_SPEC.md)에서 세부 동작을 확인할 수 있습니다.
