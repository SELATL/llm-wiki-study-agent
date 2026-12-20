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

처음이라면 아래 명령으로 **새 폴더**에 샘플 볼트를 복사하세요. 이미 같은 이름의 폴더가 있으면 복사하지 않습니다.

```bash
mkdir "$HOME/StudyVault" && cp -R tests/fixtures/vault/. "$HOME/StudyVault/"
printf '%s\n' "$HOME/StudyVault"
```

루트 `.env`에서 `VAULT_PATH`에 출력된 절대 경로를 넣고 `UNIVERSITY_NAME`에 학교명을 적습니다. 학교명을 비워 두면 `APP_NAME`이 표시됩니다. 기존 전용 볼트를 연결하려면 [볼트 구조](ARCHITECTURE.md)에 맞는 `00_System/courses.yml`이 필요합니다. 심볼릭 링크와 셸 변수는 경로에 사용할 수 없습니다.

```bash
scripts/launcher.sh start
scripts/launcher.sh open
```

기본값인 `fixture`는 모델 호출 없이 정해진 예시로 동작합니다. 이 모드에서도 업로드와 학습 결과는 볼트에 저장됩니다. 대시보드는 실사용 기록을 표시하므로 새 과목을 만들고 자료를 올려 시작하세요.

## 실제 AI 연결

인증을 마친 Hermes CLI를 준비합니다. 루트 `.env`에서 `HERMES_CMD`를 예제의 JSON 배열로 교체하고 Python, `hermes_runner.py`, Hermes 실행 파일의 절대 경로를 지정합니다. `RUNNER_MODE=live`로 바꾼 뒤 재시작하세요. 선택 모델과 작업별 기본값은 `MODEL_CHOICES`, `TASK_MODELS`로 설정합니다. [API 예시](API_SPEC.md)를 참고하세요.

실제 모델로 전송할 수 있는 자료만 사용하세요. 키는 브라우저에 공개되는 `VITE_` 변수나 저장소에 넣지 마세요.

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
(cd frontend && npm run typecheck && npm run build)
```

테스트는 저장소의 샘플 볼트를 복사해 사용합니다. [프론트엔드 안내](frontend/README.md)와 [HTTP API](API_SPEC.md)에서 세부 동작을 확인할 수 있습니다.
