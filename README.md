# 📚 Study Agent OS

**강의 자료로 모의시험을 만들고, 답안을 채점하고, 1:1 인터뷰로 헷갈리는 개념을 찾아보세요.**

수치해석 시험을 준비한다면 “심슨 공식을 언제 쓸 수 있는지 한 문제씩 물어봐 줘”라고 요청해 보세요. AI가 답변에 맞춰 다음 질문을 던집니다. 반복해서 틀리는 개념은 **약점 위키(LLM Wiki)**에서 다시 볼 수 있습니다.

시험지와 피드백은 Mac에 마크다운 문서로 쌓입니다. **Obsidian이 없어도 시작할 수 있고**, 나중에 같은 폴더를 Obsidian에서 열어 읽을 수 있습니다.

[AI로 설치](#ai-install) · [직접 설치](#manual) · [iPad 접속](#ipad) · [문제 해결](#help)

<a id="ai-install"></a>

## 🚀 내 AI에게 설치 맡기기

Mac에서 **터미널을 실행하고 파일을 만들 수 있는 코딩 AI**를 열어 주세요. 예를 들어 Codex나 Claude Code에 아래 블록 전체를 복사해 보내면 됩니다. 체험 모드에는 별도 API 키가 필요 없습니다.

```text
내 Mac에 Study Agent OS를 설치하고 체험 모드로 대시보드를 열어 줘.
저장소는 https://github.com/SELATL/study-agent-os.git 이고 main 브랜치를 사용해.

1. Git, Python 3.11 이상, Node.js 22.12 이상, npm을 확인해.
   빠진 도구가 있으면 설치 방법을 먼저 설명하고, 시스템을 변경하기 전에 물어봐.
2. 현재 폴더가 이 저장소라면 그대로 사용해. 아니면 ~/Projects/study-agent-os에 복제해.
   같은 이름의 폴더가 있으면 저장소를 확인해. 다른 프로젝트라면 덮어쓰지 말고 멈춰.
3. 저장소 루트에서 README의 '터미널로 직접 설치하기' 절을 따라 설치해.
   Python 패키지는 .venv에, 프론트엔드 패키지는 frontend에서 npm ci로 설치해.
   이미 설치된 환경에서는 필요한 단계만 실행해. 기존 .env, .runtime, 볼트는 보존해.
4. 새 설치라면 tests/fixtures/vault를 새 workspace_vault 폴더로 복사하고
   새 .env의 VAULT_PATH에 그 절대 경로를 넣어. RUNNER_MODE는 fixture로 유지해.
   실제 Obsidian 폴더는 찾거나 수정하지 마. API 키와 비밀번호를 요청하거나 출력하지 마.
5. scripts/launcher.sh start로 실행하고 scripts/launcher.sh url로 주소를 확인해.
   다른 앱이 포트를 쓰고 있다면 종료하지 마. 대시보드와 /health 응답을 확인하고
   정상이라면 scripts/launcher.sh open으로 열어 줘. 새 설치의 정상 상태는
   status가 ok이고 runner_mode가 fixture인 경우야.
6. 마지막으로 설치 폴더, 접속 주소, 종료 방법과 실제 AI를 연결할 메뉴를 알려 줘.
   문제가 있으면 비밀값을 가리고 실패한 단계와 해결 방법을 설명해 줘.
```

**⚙️ 설정 창이 뜨면 설치 완료입니다.** 체험 모드에서는 예시 답변이 나옵니다. 내 자료로 새 문제를 만들려면 다음 단계에서 AI를 연결하세요.

## ⚙️ 처음 한 번만 설정하기

### 1. 답변을 만들 AI를 고르세요

오른쪽 위 **⚙️ 설정 → LLM 백엔드**에서 한 가지를 선택한 뒤 **연결 테스트**를 누르세요. 설치를 도와준 AI와 공부할 때 사용할 AI는 달라도 됩니다.

| 가지고 있는 것 | 선택할 메뉴 | 다음에 할 일 |
| --- | --- | --- |
| 아직 없음 | 체험 모드 유지 | 설정 창을 닫고 화면부터 둘러보세요. |
| OpenAI 또는 Anthropic API 키 | **Direct API** | 제공자를 고르고 모델명과 API 키를 입력하세요. |
| 학교 AI 게이트웨이 또는 Ollama | **Direct API → OpenAI 호환** | Base URL과 모델명을 입력하세요. 인증이 필요한 경우 키도 입력하세요. |
| 로그인한 Claude Code 또는 Codex CLI | **Claude Code** 또는 **Codex CLI** | `감지됨` 표시를 확인하고 연결을 테스트하세요. |
| 이미 쓰고 있는 Hermes | **Hermes** | 아래 고급 설정에서 실행 경로를 먼저 지정하세요. |

Ollama를 같은 Mac에서 실행한다면 Base URL 예시는 `http://127.0.0.1:11434/v1`입니다. 원격 API에는 HTTPS 주소를 사용하세요. 모델 사용료와 한도는 연결한 서비스와 계정에 따라 달라집니다.

> **내 자료는 어디로 가나요?** 학습 기록은 선택한 폴더에 저장됩니다. 외부 AI를 사용하면 요청에 필요한 자료와 답안이 해당 서비스로 전송될 수 있습니다. API 키는 채팅에 붙여 넣지 말고 대시보드에서 직접 입력하세요. 앱은 키를 Mac의 `.runtime/user_config.json`에 저장하고 화면에는 일부만 표시합니다.

### 2. 공부 기록을 저장할 폴더를 정하세요

**볼트**는 Obsidian에서 노트를 모아 두는 폴더입니다. 처음에는 위 안내대로 설치할 때 만든 `workspace_vault/`를 그대로 써도 됩니다.

- **Obsidian 없이 사용한다면** 설정의 **기본 체험 폴더 사용**을 선택하세요. 이미 준비된 경로가 표시되면 그대로 두세요.
- **내 볼트에 저장하려면** **옵시디언 볼트**에 폴더의 전체 경로를 입력하고 **경로 확인**을 누르세요. 새 폴더라면 **Wiki 구조 초기화**로 필요한 파일을 만드세요. 초기화는 기존 파일을 덮어쓰지 않습니다.

### 3. 이름을 정하고 저장하세요 (선택)

**브랜딩 (선택)**에서 앱 이름과 학교 또는 워크스페이스 이름을 바꿀 수 있습니다. 이름은 그대로 두어도 됩니다. AI나 폴더를 변경했다면 **저장**을 눌러 적용하세요.

## 📝 첫 시험부터 복습까지

1. **과목 만들기** — 왼쪽 **+ 새 과목 추가**를 눌러 `수치해석`처럼 과목 이름을 적습니다.
2. **자료 올리기** — **자료 업로드**에서 강의 PDF나 노트를 올리고 시험 범위에 포함할 자료를 선택합니다.
3. **문제 만들기** — **시험 출제**를 고르고 아래 예시처럼 요청합니다. **시험지 & 분석**에서 시험지를 열거나 수식과 그래프가 포함된 PDF를 내려받습니다.
4. **풀이 확인하기** — **답안 채점**에서 시험지와 제출할 답안을 선택합니다. 문항별 피드백을 읽고 **약점 위키**에서 반복한 실수를 확인합니다.
5. **내 말로 설명하기** — **Interview → 과외 시작**을 누르고 내 말로 답을 적어 보세요. AI가 답변을 바탕으로 꼬리 질문을 이어 갑니다.

**첫 출제 요청 예시**

> 올린 자료에서 사다리꼴 공식과 심슨 공식을 비교하는 문제를 3개 내 줘. 첫 문제는 적용 조건, 두 번째는 직접 계산, 마지막은 잘못된 풀이에서 오류 찾기로 구성해 줘.

## 🗺️ 한눈에 보는 구조

```mermaid
flowchart TD
    A["Mac 또는 iPad 브라우저"] -->|대시보드 접속| B["Mac에서 실행되는 Study Agent OS"]
    B <-->|강의 자료와 학습 기록| D[("학습 폴더 · Obsidian 볼트")]
    B -->|출제 · 채점 · 인터뷰| C{"선택한 AI 연결 방식"}
    C -->|Direct API| E["OpenAI · Anthropic · 학교 API · Ollama"]
    C -->|CLI| F["Claude Code · Codex · Hermes"]
```

<a id="ipad"></a>

## 📱 iPad에서 접속하기

Mac과 iPad에 Tailscale을 설치하고 같은 Tailscale 네트워크에 연결하세요. 공부하는 동안 Mac이 켜져 있고 잠자기 상태에 들어가지 않아야 합니다.

1. Mac 터미널에서 설치 폴더로 이동한 뒤 `scripts/launcher.sh start`를 실행합니다.
2. `scripts/launcher.sh url`을 실행합니다.
3. 출력된 주소 전체를 iPad Safari 주소창에 입력합니다. 예를 들어 `http://100.x.y.z:5173`처럼 표시됩니다.

**주소가 `127.0.0.1`로 시작하나요?** 이 주소는 Mac에서만 열립니다. Mac에서 Tailscale 연결을 확인한 뒤 `scripts/launcher.sh start`와 `scripts/launcher.sh url`을 다시 실행하세요.

> 대시보드에는 별도 로그인이 없습니다. 신뢰하는 기기만 접근할 수 있게 설정하고 인터넷에 직접 공개하지 마세요. iPad에서도 같은 주소로 API 요청을 보내도록 `frontend/.env`의 `VITE_API_BASE_URL`은 비워 두세요.

<a id="manual"></a>

## 💻 터미널로 직접 설치하기

**AI가 이미 설치했다면 이 단계는 건너뛰세요.** 아래 명령은 macOS에서 처음 설치할 때 사용합니다.

### 1. 준비물 확인

Git, Python 3.11 이상, Node.js 22.12 이상과 npm이 필요합니다. 스캔한 PDF에서 글자를 읽으려면 Tesseract와 한국어·영어 언어 데이터도 설치하세요. 한글 PDF 출력에는 한글을 지원하는 TTF 글꼴이 필요합니다.

```bash
git --version
python3 --version
node --version
npm --version
```

### 2. 프로젝트 다운로드

```bash
mkdir -p "$HOME/Projects"
git clone --branch main https://github.com/SELATL/study-agent-os.git "$HOME/Projects/study-agent-os"
cd "$HOME/Projects/study-agent-os"
```

이미 복제했다면 해당 폴더로 이동만 하세요. 이후 명령은 모두 `README.md`가 있는 폴더에서 실행합니다.

### 3. 필요한 패키지 설치

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci)
```

### 4. 샘플 학습 폴더 준비

첫 실행에는 앱이 읽을 수 있는 학습 폴더가 필요합니다. 아래 블록 전체를 복사하세요. 샘플 과목을 복사하고 새 설정 파일에 폴더 경로를 자동으로 넣습니다. 기존 설정과 폴더는 덮어쓰지 않습니다.

```bash
if [ ! -e frontend/.env ]; then cp -n frontend/.env.example frontend/.env; fi
.venv/bin/python - <<'PY'
from pathlib import Path
from shutil import copytree

vault = Path.cwd() / "workspace_vault"
env = Path(".env")
if env.exists():
    print("기존 .env를 유지합니다. 학습 폴더 경로를 확인하세요.")
else:
    if not vault.exists():
        copytree("tests/fixtures/vault", vault)
    if not (vault / "00_System/courses.yml").is_file():
        raise SystemExit("기존 폴더에 과목 목록이 없습니다. 아래 문제 해결을 확인하세요.")
    template = Path(".env.example").read_text(encoding="utf-8")
    with env.open("x", encoding="utf-8") as file:
        file.write(template.replace("/absolute/path/to/study-vault", str(vault)))
    print("준비 완료", vault)
PY
```

### 5. 대시보드 열기

```bash
scripts/launcher.sh start
scripts/launcher.sh open
```

<a id="help"></a>

## 🧰 다시 켜거나 문제가 생겼을 때

새 터미널에서는 먼저 `cd "$HOME/Projects/study-agent-os"`를 실행하세요. 다른 위치에 설치했다면 그 폴더로 이동합니다.

| 하고 싶은 일 | 명령어 |
| --- | --- |
| 서버 켜기 | `scripts/launcher.sh start` |
| 대시보드 열기 | `scripts/launcher.sh open` |
| 실행 상태 확인 | `scripts/launcher.sh status` |
| 접속 주소 확인 | `scripts/launcher.sh url` |
| 서버 재시작 | `scripts/launcher.sh restart` |
| 서버 끄기 | `scripts/launcher.sh stop` |

- **백엔드가 시작되지 않아요.** 루트 `.env`의 `VAULT_PATH`에 예시 경로가 남아 있는지 확인하세요. `00_System/courses.yml`이 있는 학습 폴더의 전체 경로가 필요합니다. 새로 시작하려면 기존 파일을 지우지 말고 빈 설치 폴더에서 위 절차를 진행하세요. 오류 기록은 `.runtime/logs/backend.log`에 있습니다.
- **같은 답만 나와요.** 체험 모드에서는 예시 답변이 나옵니다. **⚙️ 설정**에서 AI를 고르고 **연결 테스트 → 저장**을 진행하세요.
- **포트가 사용 중이라고 나와요.** `scripts/launcher.sh status`로 이미 실행 중인지 확인하세요. 실행 중이면 `scripts/launcher.sh open`으로 다시 열 수 있습니다.

<details>
<summary>🛠️ <b>고급 설정과 개발자 테스트 펼치기</b></summary>

## Hermes CLI 연결

로그인한 Hermes CLI를 사용하려면 루트 `.env.example`의 `HERMES_CMD` 예시를 참고하세요. 루트 `.env`에서 가상환경의 Python, `hermes_runner.py`, Hermes 실행 파일 경로를 모두 절대 경로로 지정하고 `RUNNER_MODE=live`로 변경하세요. `scripts/launcher.sh restart`로 적용합니다.

대시보드에 저장한 설정이 `.env`보다 우선합니다. 다른 AI를 이미 저장했다면 설정에서 **Hermes**를 선택하세요. 모델 목록은 `MODEL_CHOICES`, 작업별 기본 모델은 `TASK_MODELS`로 지정합니다.

## macOS 앱 만들기

`scripts/build_app.sh`를 실행하면 응용 프로그램 폴더에 현재 설치 경로를 사용하는 앱이 만들어집니다. 맞춤 아이콘이 필요하면 빌드 전에 `scripts/make_icns.sh "원하는 이미지.png"`를 실행하세요.

## 개발자 테스트

```bash
.venv/bin/python -m pytest -q
(cd frontend && npm run typecheck && npm run build && node scripts/check-settings.mjs && node scripts/check-visualization.mjs)
```

[아키텍처](ARCHITECTURE.md) · [HTTP API 명세](API_SPEC.md) · [프론트엔드 안내](frontend/README.md)

</details>
