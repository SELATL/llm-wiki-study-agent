# LLM wiki based Study Agent

**강의 자료와 오답 노트를 Obsidian 마크다운 위키(LLM Wiki)로 자동 축적해, 시험 출제·채점·1:1 과외까지 한 번에 이어지는 내 컴퓨터 전용 AI 학습 에이전트입니다.**

- **약점 분석(1:1 Interview)**: 선택한 강의 자료를 바탕으로 꼬리 질문을 받으며 내가 정말 이해했는지 점검합니다.
- **주제별 대화**: 과목마다 여러 대화를 만들어 이어서 질문합니다. 새 대화를 시작하면 이전 대화를 볼트에 정리하고, 다음 답변이 그 내용에 맞춰집니다.
- **약점 위키**: 채점 결과와 대화에서 드러난 약점이 한곳에 쌓입니다. 복습 필요도를 상·중·하로 정하면 다음 시험 출제에 반영됩니다.
- **플래너와 자동 복습**: 주차별 진도를 적고 완료로 바꾸면 공부한 날부터 3일, 7일, 1개월 뒤에 복습 시험지를 만들어 알려 줍니다. 앱이 켜져 있을 때 만듭니다.
- **자료 만들기**: 고른 강의 자료로 핵심 개념·공식·비교표·주의할 함정을 담은 요점 정리 노트를 만들어 볼트에 저장하고 PDF로 내려받습니다.
- **공학 시각화 & PDF 시험지**: 수식과 그래프를 화면에서 직접 살펴보고, 시험지를 PDF로 깔끔하게 내려받습니다.
- **iPad 연동**: Mac에서 서버를 켜 두고, 같은 Tailscale 계정에 연결된 iPad Safari에서 편하게 접속합니다.

## 한눈에 보는 동작 구조

```mermaid
flowchart LR
    Browser["Mac / iPad 브라우저"] <--> App["Study Agent<br/>(로컬 웹 대시보드 · API 서버)"]
    App <--> AI["AI 백엔드<br/>(Direct API / Claude Code / Codex / Hermes)"]
    App <--> Vault["Obsidian 볼트<br/>(강의 자료 · 시험 · 오답 Wiki)"]
```

---

## 5분 설치 (macOS)

먼저 Mac에 **Python 3.11 이상**과 **Node.js 22.12 이상**(npm 포함)이 설치되어 있어야 합니다. 런처가 nvm과 Homebrew 환경을 자동으로 찾습니다.
*(선택 사항: 한글 시험지 PDF를 만들려면 한글 지원 TTF 글꼴이, 스캔한 PDF 글자는 macOS 내장 문자 인식으로 읽어 따로 설치할 것이 없습니다. macOS가 아니면 Tesseract OCR과 한국어·영어 언어 데이터가 필요합니다.)*

터미널에서 저장소를 내려받고 프로젝트 폴더로 이동한 뒤 아래 명령어를 순서대로 실행하세요. *(이미 내려받았다면 해당 폴더로 이동만 하시면 되며, 기존 설정 파일은 덮어쓰지 않습니다.)*

```bash
git clone https://github.com/SELATL/llm-wiki-study-agent.git
cd llm-wiki-study-agent
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci)
cp -n .env.example .env
cp -n frontend/.env.example frontend/.env
```

설치가 끝나면 서버를 켜고 브라우저에서 대시보드를 엽니다.

```bash
scripts/launcher.sh start
scripts/launcher.sh open
```

---

## 1분 시작: 대시보드 `⚙️ 설정`

처음 대시보드를 열면 **`⚙️ 설정`** 창이 자동으로 뜹니다. 이후에는 화면 오른쪽 위 `⚙️ 설정` 버튼으로 언제든 다시 열 수 있습니다.
여기에 입력한 정보는 내 컴퓨터 안의 `.runtime/user_config.json` 파일에 **내 컴퓨터에만 안전하게 보관**되며(Git에는 올라가지 않음), 저장하는 즉시 서버 재시작 없이 적용됩니다.

> AI를 연결하기 전에는 **체험 모드**로 동작해, 실제 AI를 호출하지 않고 미리 준비된 예시 응답으로 화면과 기능을 먼저 둘러볼 수 있습니다. 실제 AI에 연결한 뒤에는 외부 모델로 전송해도 괜찮은 학습 자료만 올려 주세요.

1. **AI 연결 (LLM 백엔드)**
   원하는 방식을 고른 뒤 **`연결 테스트`** 버튼을 눌러 동작을 확인합니다.
   - **Direct API**: OpenAI, Anthropic, 또는 OpenAI 호환 주소(학교 AI 게이트웨이, OpenRouter, 내 컴퓨터의 Ollama `http://127.0.0.1:11434/v1` 등)를 선택하고 모델명과 API 키를 입력합니다. 저장한 키는 `sk-...1234`처럼 가려져 다시 노출되지 않으며, 원격 주소는 `https`만 허용됩니다.
   - **Claude Code / Codex CLI**: 이 Mac에 `claude` 또는 `codex`가 설치되어 로그인까지 되어 있다면 자동으로 `감지됨` 배지가 표시됩니다. 추가 도구나 웹 검색 없이 순수 모델 응답만 안전하게 받아옵니다. *(CLI 방식은 이미지 입력을 쓰지 않으므로 시험지 그림 교차 검수는 건너뛰고 시험지를 생성합니다.)*
   - **Hermes**: 터미널에서 Hermes CLI를 직접 연결해 쓰는 방식입니다. (아래 고급 설정 참고)

2. **옵시디언 볼트 연결**
   - 이미 쓰는 옵시디언 볼트가 있다면 폴더의 전체 경로(절대 경로)를 넣고 **`경로 확인`**을 누릅니다. 올바른 볼트라면 `.obsidian` 배지가 나타납니다.
   - 처음 연결하는 볼트라면 **`Wiki 구조 초기화`**를 눌러 `00_System/courses.yml`과 `weakness_log.md`를 만듭니다. 기존 노트는 덮어쓰지 않습니다.
   - 아직 옵시디언을 쓰지 않는다면 **`기본 체험 폴더 사용`**을 눌러 프로젝트 안의 `workspace_vault/` 폴더(Git 제외)로 바로 시작할 수 있습니다.

3. **프로필 및 사진 업로드**
   - 워크스페이스 이름과 프로필 이름을 적고 **`저장`**을 누릅니다.
   - **`사진 업로드`**로 2 MiB 이하의 PNG, JPEG, WebP 이미지를 올리면 사이드바 프로필 사진이 즉시 바뀝니다. (사진은 `.runtime/avatar.<확장자>`에 따로 보관되며, **`기본으로 복원`**을 누르면 기본 이미지로 돌아갑니다.)

4. **첫 과목 만들기**
   - 왼쪽 **`+ 새 과목 추가`**로 과목을 만들고 강의 자료를 올리면 `01_Lectures`~`05_Wiki` 폴더와 그림용 `assets/` 폴더가 자동으로 만들어집니다.

---

## iPad에서 접속하기 (Tailscale)

집이나 캠퍼스 어디서든 iPad Safari로 내 Mac의 Study Agent에 접속할 수 있습니다.

1. Mac과 iPad 모두에 [Tailscale](https://tailscale.com/)을 설치하고 **같은 Tailscale 계정**으로 로그인합니다.
2. Mac에서 서버를 실행하면 Tailscale IP 주소가 있을 때 자동으로 그 주소(`5173` 포트)로 열리고, Tailscale이 꺼져 있으면 내 Mac(`127.0.0.1`)에서만 열립니다.
3. Mac 터미널에서 아래 명령어로 접속 주소를 확인한 뒤, 출력된 주소를 iPad Safari 주소창에 입력합니다.

```bash
scripts/launcher.sh url
```

> `frontend/.env`의 `VITE_API_BASE_URL` 항목은 비워 두세요. 별도 로그인 기능이 없으므로 신뢰하는 내 기기만 같은 Tailscale 계정에 연결해 사용하고, 외부 인터넷에 공개하지 마세요.

### 앱처럼 쓰기 (PWA 홈 화면 추가)

Safari에서 매번 주소를 입력하지 않고 일반 iPad 앱처럼 바로 열어 쓸 수 있습니다.

1. Tailscale이 연결된 상태에서 iPad Safari로 위 주소에 접속합니다.
2. 오른쪽 상단 **공유** 버튼을 누른 뒤 **홈 화면에 추가**를 선택합니다.
3. 이름을 **`Study Agent`**로 저장해 홈 화면에 추가합니다.

홈 화면 아이콘으로 실행하면 Safari 상단 주소창이 없는 전체 화면(`standalone`) 앱으로 열립니다.
*(팁: 기존에 추가해 둔 아이콘이 있다면 먼저 삭제한 뒤 다시 추가해야 최신 아이콘과 전체 화면 설정이 적용됩니다.)*

### 서버 관리 명령어

설정을 `.env` 파일에서 직접 바꿨다면 `restart`로 서버를 다시 켜 주세요. 실행 로그는 `.runtime/logs/` 폴더에 쌓입니다.

```bash
scripts/launcher.sh status   # 실행 상태 확인
scripts/launcher.sh restart  # 서버 재시작
scripts/launcher.sh url      # 접속 주소 확인
scripts/launcher.sh stop     # 서버 중지
```

---

## 고급 설정 및 개발자 안내

<details>
<summary>고급 설정: Hermes CLI 연결과 .env 직접 설정하기</summary>

대시보드 **`⚙️ 설정`**에 저장한 값이 루트 `.env` 파일보다 우선 적용됩니다. `⚙️ 설정`에서 비워 둔 항목이나 설정 파일이 아직 없을 때만 `.env` 값을 사용합니다. (API 키는 브라우저에 노출되는 `VITE_` 변수나 Git 저장소에 절대 넣지 마세요.)

1. 인증을 마친 **Hermes CLI**를 쓰려면 루트 `.env`에서 `HERMES_CMD`를 JSON 배열 형식으로 바꾸고 Python, `study_engine/hermes_runner.py`, Hermes 실행 파일의 절대 경로를 지정합니다.
2. `RUNNER_MODE=live`로 변경한 뒤 `scripts/launcher.sh restart`를 실행하세요.
3. 선택 가능한 모델 목록과 작업별 기본 모델은 `.env`의 `MODEL_CHOICES`, `TASK_MODELS`로 지정할 수 있습니다.
4. 볼트 경로를 `.env`로 고정하려면 `VAULT_PATH`에 절대 경로를 입력합니다.
5. 예제 과목이 들어 있는 볼트로 시작하고 싶다면 아래처럼 예제 볼트 폴더를 복사해 사용하세요.

```bash
mkdir -p "$HOME/StudyVault" && cp -R tests/fixtures/vault/. "$HOME/StudyVault/"
```

</details>

<details>
<summary>macOS 앱(.app)으로 만들어 실행하기</summary>

터미널 명령어 대신 응용 프로그램 폴더에서 아이콘을 눌러 실행하고 싶다면 로컬 `.app` 번들을 빌드할 수 있습니다.

- 커스텀 아이콘을 쓰고 싶다면 먼저 정사각형에 가까운 PNG 이미지로 `.icns` 파일을 만듭니다. (생략하면 기본 아이콘으로 만들어집니다.)
  ```bash
  scripts/make_icns.sh <정사각형에 가까운 PNG 경로>
  ```
- 앱을 빌드합니다. 생성된 앱은 현재 프로젝트 폴더를 자동으로 가리킵니다.
  ```bash
  scripts/build_app.sh
  ```

</details>

<details>
<summary>Windows 사용자 안내 (WSL 2 / 수동 실행)</summary>

기본 원클릭 스크립트(`scripts/launcher.sh`)는 macOS와 Linux 환경을 기준으로 작성되어 있습니다.
Windows 사용자는 **WSL 2(Ubuntu)** 환경에서 위 설치·실행 안내를 동일하게 실행하거나, 백엔드(`.venv\Scripts\python entrypoint.py`)와 프론트엔드(`cd frontend && npm run dev`)를 각각 수동으로 실행해 주세요.

</details>

<details>
<summary>개발자용: 테스트 실행 및 상세 문서</summary>

전체 백엔드 테스트 및 프론트엔드 타입 검사·빌드·검증 스크립트는 다음과 같습니다. 테스트는 저장소의 예제 볼트를 임시 복사해 안전하게 실행합니다.

```bash
.venv/bin/python -m pytest -q
(cd frontend && npm run typecheck && npm run build && node scripts/check-settings.mjs && node scripts/check-visualization.mjs)
```

세부 동작과 API 규격은 아래 문서에서 확인할 수 있습니다.
- [프론트엔드 안내](frontend/README.md)
- [HTTP API 명세](API_SPEC.md)
- [아키텍처 문서](ARCHITECTURE.md)

</details>
