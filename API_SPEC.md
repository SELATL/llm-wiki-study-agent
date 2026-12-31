# Study Agent OS HTTP API

기본 URL `http://127.0.0.1:8000`. 단일 사용자용이며 인증 API는 없다. 브라우저는 Vite 프록시(`/api`, `/health`)를 거쳐 같은 출처로 호출한다.

**요청 출처 검사 (2026-12-20)**: Host가 IP, `localhost`, `*.ts.net`이 아니면 400 `invalid_request`다(DNS 리바인딩 차단). GET·HEAD·OPTIONS가 아닌 요청에 `Origin`이 있으면, 그 값이 `CORS_ORIGINS`에 있거나 Host와 같아야 한다. 아니면 403 `forbidden_origin`이다(다른 사이트의 폼 전송 차단). `Origin`이 없는 요청(curl, 앱의 상태 확인)은 그대로 통과한다. Vite 프록시는 브라우저의 Host를 그대로 넘기므로 Tailscale IP가 바뀌어도 설정을 고칠 필요가 없다. JSON UTF-8, 날짜 UTC 초 단위 (`Z`). OpenAPI UI `/docs`; multipart·조건부 Job 필드의 통합 계약은 이 문서가 기준이다. 파일 경로는 별도 표기 없으면 **과목 상대**다.

| Method | Route | 성공 | 응답 |
|---|---|---:|---|
| GET | `/health` | 200 | `{"status":"ok","runner_mode":"fixture"}` (`live` 가능; 외부 인증 확인 아님) |
| GET | `/api/courses` | 200 | `{"courses":[{"id":"01_Sample_Course","title":"샘플 — 데이터베이스 기초","archived":false}]}` (숨긴 과목 포함 전체, `id` 순) |
| POST | `/api/courses` | 201 | `Course` |
| PATCH | `/api/courses/{course_id}` | 200 | `Course` |
| GET | `/api/courses/{course_id}/exam-guide` | 200 | `{"content":"..."}` (파일 없으면 `""`) |
| PUT | `/api/courses/{course_id}/exam-guide` | 200 | `{"content":"..."}` (저장된 내용) |
| POST | `/api/uploads` | 201 | `Upload` |
| POST | `/api/jobs` | 202 | `Job`, `Location: /api/jobs/{job_id}` |
| GET | `/api/jobs/{job_id}` | 200 | `Job` (실패·타임아웃 포함) |
| GET | `/api/models` | 200 | `{"choices":[...],"defaults":{...}}` (아래 모델 선택) |
| GET | `/api/courses/{course}/files/{path}` | 200 | `.md` → `text/markdown; charset=utf-8`; `.pdf` 또는 `.md?format=pdf` → `application/pdf` |
| GET | `/api/courses/{course}/wiki` | 200 | `WikiSnapshot` |
| PATCH | `/api/courses/{course}/wiki/{issue_id}` | 200 | `{"issue_id":"…","record_type":"live","priority":"high"}` |
| GET·PUT | `/api/courses/{course}/planner` | 200 | `{"weeks":15,"rows":[...]}` (아래 플래너; 설정 전에는 `weeks`가 `null`) |
| PATCH | `/api/courses/{course}/planner/{week}` | 200 | 위와 같은 플래너 전체 |
| GET | `/api/recalls` | 200 | `{"unread":1,"items":[...]}` (액티브 리콜 알림, 최신순 50개) |
| POST | `/api/recalls/read` | 200 | 위와 같은 알림 |
| GET | `/api/courses/{course}/exams` | 200 | `{"exams":[...]}` (아래 시험 목록, 회차 순) |
| GET | `/api/courses/{course}/sources` | 200 | `{"sources":[...]}` (아래 자료 목록, 오래된 순) |
| GET | `/api/settings` | 200 | `Settings` (아래 설정과 온보딩. 볼트가 준비되지 않아도 동작) |
| PUT | `/api/settings` | 200 | `Settings` |
| POST | `/api/settings/avatar` | 200 | `{avatar_url, has_custom_avatar}` |
| GET | `/api/settings/avatar` | 200 | 이미지 바이트. 업로드한 사진이 없으면 404 |
| DELETE | `/api/settings/avatar` | 200 | 기본 사진으로 복원한 `{avatar_url, has_custom_avatar}` |
| POST | `/api/settings/test-llm` | 200 | `{"ok":true,"backend":"direct","latency_ms":812}` 또는 `{"ok":false,...}` |
| POST | `/api/settings/vault/validate` | 200 | `VaultCheck` |
| POST | `/api/settings/vault/init` | 200 | `{"path","created","existing","validate"}` |
| GET | `/api/courses/{course}/chats` | 200 | `{"chats":[...]}` (아래 대화, 최근 사용 순) |
| GET | `/api/courses/{course}/chats/{chat_id}` | 200 | `{"id":"chat-…","turns":[...]}` (오래된 순) |
| DELETE | `/api/courses/{course}/chats/{chat_id}` | 204 | 본문 없음 |

## 과목 관리

`Course`는 `{"id":"02_Course","title":"자료구조","archived":false}`. `archived`는 목록 표시용 플래그일 뿐이며 숨긴 과목도 업로드·작업·파일·위키 라우트를 그대로 쓸 수 있다. 화면 필터링은 클라이언트가 한다. 두 라우트 모두 `Content-Type: application/json`이고 정해진 필드만 보낸다.

`POST /api/courses` 본문 `{"display_name":"자료구조","course_id":"02_Course","exam_guide":"- 경계조건을 묻는다."}`. `display_name`은 필수, 앞뒤 공백 제거 후 1–120자, 줄바꿈 등 제어 문자 불가. `course_id`는 선택이며 `[A-Za-z0-9][A-Za-z0-9_-]{0,47}`과 정확히 일치해야 하고 변형하지 않는다. 생략하면 서버가 `{NN}_{slug}`를 만든다. `NN`은 등록된 ID와 볼트 최상위 폴더의 2–3자리 숫자 접두어 최댓값 + 1, `slug`는 과목명의 영문·숫자 묶음을 `_`로 이은 값이며 없으면 `Course`(예: 한글만 있는 `자료구조` → `02_Course`). 이미 등록된 ID나 볼트 최상위에 같은 이름의 항목이 있으면(대소문자 무시, `00_System` 포함) 409. 생성 시 볼트에 `01_Lectures/ 02_Exams/ 03_Submissions/ 04_Feedback/ 05_Wiki/{unknowns,misconceptions,recurring_mistakes}.md COURSE.md`를 만들고 `00_System/courses.yml`에 등록한다. `sample|live` 하위 폴더는 첫 저장 때 생긴다. `exam_guide`는 선택이며 아래 출제 가이드 규칙을 따른다. 공백만 있거나 생략하면 `exam_guide.md`를 만들지 않고, 그 외에는 보낸 그대로 과목 폴더 최상위에 함께 만든다(과목 생성과 함께 원자적으로 반영).

`PATCH /api/courses/{course_id}` 본문은 정확히 `{"archived":true}` 또는 `{"archived":false}`. `courses.yml`의 숨김 상태만 바꾸며 볼트 파일·폴더는 지우거나 옮기지 않는다. 같은 값으로 반복 호출해도 결과가 같다.

| 상황 | HTTP | 코드 |
|---|---:|---|
| JSON이 아니거나 중복 키 | 400 | `invalid_request` |
| `course_id`(본문 또는 경로) 형식 위반 (`../x`, `a/b`, `.x`, 한글, 49자 이상 등) | 400 | `invalid_path` |
| 미등록 과목 숨김/복원 | 404 | `course_not_found` |
| 과목 ID 중복 | 409 | `course_exists` |
| 본문 필드 누락·추가·타입 오류, 빈 과목명 | 422 | `validation_error` |

### 출제·채점 가이드

과목 폴더 최상위 `exam_guide.md`(선택, UTF-8 평문, frontmatter 없음)는 교수자 가이드다. 내용은 문자열 최대 20,000자, `\n` `\r` `\t` 외 제어 문자 불가.

- `GET /api/courses/{course_id}/exam-guide` → `{"content":"..."}`. 파일이 없으면 `""`. 숨긴 과목도 조회 가능.
- `PUT /api/courses/{course_id}/exam-guide` 본문은 정확히 `{"content":"..."}`. 원자적으로 저장·교체하고 저장한 내용을 그대로 돌려준다. 빈 문자열은 빈 파일로 저장(삭제하지 않음). 같은 내용 반복 호출은 결과가 같다.
- 작업 연동: examiner·grader 작업은 가이드가 있고 공백이 아니면 runner 입력에 `course_guide`(파일 내용 그대로)를 넣고, 없거나 공백뿐이면 키를 생략한다. tutor·wiki_curator에는 넣지 않는다. 모델은 가이드의 문항 스타일·함정·부분점수 기준을 따르되 사실 근거는 강의 자료(채점 시 시험·답안 포함)에서만 가져오며 출력 스키마·ID 규칙은 바뀌지 않는다.
- Obsidian에서 직접 고친 파일이 UTF-8이 아니거나 위 제한을 벗어나면 GET과 examiner·grader 작업이 `exam_guide_invalid`(422)로 실패한다. PUT으로 덮어쓰면 복구된다.

| 상황 | HTTP | 코드 |
|---|---:|---|
| 경로 `course_id` 형식 위반 | 400 | `invalid_path` |
| JSON이 아니거나 중복 키 | 400 | `invalid_request` |
| 미등록 과목 | 404 | `course_not_found` |
| 본문 필드 누락·추가·타입 오류, 20,000자 초과, 제어 문자 | 422 | `validation_error` |
| 저장된 파일이 UTF-8이 아니거나 제한 위반 | 422 | `exam_guide_invalid` |

`courses.yml` 항목은 `{id, title}` 또는 `{id, title, archived}`이며 `archived`는 YAML 불리언(`true`/`false`)만 허용한다. 생략은 `false`이고 서버는 `true`일 때만 기록한다. 그 외 값이면 과목 API가 503 `service_unavailable`.

## 업로드

`multipart/form-data`에 `course=01_Sample_Course`, `record_type=sample`, `kind=lecture`, `file=<단일 파일>`을 담는다. `record_type`은 `sample`/`live`, `kind`는 `lecture`/`submission`. PDF, JPG/JPEG, PNG, TXT, MD (대소문자 무관; JPEG는 jpg로 저장). 파일 최대 20 MiB(운영자가 낮출 수 있음), 전체 multipart는 파일 한도 + 64 KiB. `application/pdf`·`image/jpeg`·`image/png`·`text/plain`·`text/markdown` 중 일치 MIME 또는 `application/octet-stream`을 사용한다. 브라우저가 boundary를 생성하도록 `FormData`로 전송할 때 `Content-Type`을 수동 설정하지 않는다.

```json
{"id":"lec-10000000-0000-4000-8000-000000000005","course":"01_Sample_Course","record_type":"sample","kind":"lecture","original_name":"lecture.md","path":"01_Lectures/sample/lec-10000000-0000-4000-8000-000000000005.md","media_type":"text/markdown","size_bytes":128}
```

## 작업 요청

`Content-Type: application/json`. 필수 공통 `course`, `record_type`, `skill` 또는 `mode`(둘을 함께 주면 동일해야 한다). 정해진 필드만 보낸다. 첨부 경로는 배열 최대 10개, 중복 없이 동일 과목·기록 유형 파일만 가능. `prompt`는 최대 2,000자 비공백 텍스트이며 모델 설정을 바꾸지 않는다.

```json
{"skill":"examiner","course":"01_Sample_Course","record_type":"sample","lecture_ids":["lec-10000000-0000-4000-8000-000000000001"],"prompt":"근거를 포함해 주세요"}
```
```json
{"skill":"grader","course":"01_Sample_Course","record_type":"sample","exam_id":"exam-10000000-0000-4000-8000-000000000002","submission_id":"sub-10000000-0000-4000-8000-000000000003"}
```

```json
{"skill":"notes","course":"01_Sample_Course","record_type":"sample","lecture_ids":["lec-10000000-0000-4000-8000-000000000001"],"prompt":"공식과 오차 비교 위주로 요점 정리해 줘"}
```

`notes`(자료 만들기)는 examiner처럼 `lecture_ids` 1–10개가 필수이고 `prompt`는 선택이다. 실행기 출력은 `{"title","markdown","source_refs"}`이며 `source_refs`의 인용은 강의 세그먼트에 그대로 있어야 한다(아니면 `runner_output_invalid`). 결과는 `07_Notes/{sample|live}/note-<UUIDv4>.md` 한 건(`kind: note`)이며 본문의 HTML과 외부 이미지는 저장 전에 제거한다.

```json
{"skill":"wiki_curator","course":"01_Sample_Course","record_type":"sample","feedback_id":"fb-10000000-0000-4000-8000-000000000004"}
```
```json
{"mode":"tutor","course":"01_Sample_Course","record_type":"sample","prompt":"기본키를 설명해 주세요","attachment_paths":["01_Lectures/sample/lec-10000000-0000-4000-8000-000000000001.md"]}
```

- examiner: 강의 ID 1–10개 또는 강의 경로. 둘 다 주면 순서까지 일치. `prompt` 선택.
- grader: 시험·답안 각각 ID 또는 경로. 동시에 지정한 자원은 같은 ID를 가리켜야 한다. `prompt` 선택.
- wiki_curator: `feedback_id`만 추가 가능. 수동 검토 피드백은 누적하지 않는다.
- tutor: `prompt` 필수. 선택된 강의·시험·제출·피드백 읽기만 허용. 세 위키의 열린 항목은 서버가 기록 유형을 필터링해 전달한다. 위키 원본은 혼합 기록이므로 직접 첨부할 수 없다. 선택하지 않은 강의를 자동 탐색하지 않는다. 글자를 읽을 수 없는 쪽(그림으로만 된 표지 등)은 빼고 그 위치를 `unreadable`로 모델에 알린다. 첨부 전체에서 읽을 수 있는 쪽이 하나도 없으면 `attachment_unreadable`로 실패한다.
- examiner·grader·tutor·notes는 선택 필드 `chat_id`로 요청을 대화에 담는다. `"new"`면 새 대화를 만들고, 기존 대화의 ID면 그 대화에 이어 붙인다. 응답 `Job`에 `chat_id`가 담긴다. 과목이나 기록 유형이 다른 대화, 없는 대화는 404 `chat_not_found`. 생략하면 어느 대화에도 속하지 않는다.
- examiner·grader·tutor는 선택 필드 `model`(아래 `choices`의 `id`)로 이번 작업의 모델을 고를 수 있다. 등록되지 않은 값은 400 `unknown_model`, wiki_curator에 보내면 422 `validation_error`. 생략하면 작업 종류의 기본 모델(자동)을 쓴다.

### 대화

대화는 한 과목·기록 유형 안에서 주제별로 묶은 요청들이다. 런타임 DB에 볼트 경로와 함께 저장하며 그 볼트를 쓸 때만 보인다. 볼트 폴더를 옮기거나 이름을 바꾸면 이전 대화는 새 경로에서 보이지 않는다. 대화에 속한 작업은 7일이 지나도 지우지 않는다.

- 목록의 행: `id`, `record_type`, `title`(첫 요청의 `prompt` 앞 80자, 없으면 빈 문자열), `skill`(첫 요청의 종류), `turns`(요청 수), `running`, `updated_at`(마지막 요청 시각). 두 기록 유형을 모두 담으며 필터링은 클라이언트가 한다.
- `turns`의 행: `job`(`Job`), `prompt`, `exam_id`(grader만, 그 외 `null`), `source_ids`(함께 보낸 강의·답안 등의 ID).
- tutor·examiner·notes는 작업을 실행할 때 같은 대화에서 성공한 요청을 최근 10개까지(합계 100,000자 이내) 읽어 모델에 `conversation`으로 전달한다. tutor는 답, examiner는 시험 문항과 채점 기준, grader는 그 시험과 채점 결과, notes는 노트 본문을 담는다. 파일이 없거나 읽을 수 없는 결과는 뺀다. examiner·notes는 이를 요청의 뜻과 초점을 정하는 데만 쓰고 사실과 인용은 강의에서만 가져온다. grader는 대화를 받지 않는다. 다른 대화의 내용은 전달하지 않는다.
- 삭제하면 목록과 기억에서 빠지고, 속했던 작업은 일반 작업처럼 7일 보존 기간을 따른다. 그 대화의 정리 노트, 그 대화에서 배운 프로필 줄, 약점 위키의 그 대화 근거도 지운다(그 대화만이 근거이고 `notes`가 빈 약점은 항목째 지운다). 학생이 고친 노트와 줄, 볼트에 만든 시험지·노트는 남는다.
- `live` 대화를 새로 시작하면, 마지막 정리 뒤에 답이 더 생긴 다른 대화를 최근 것부터 3개까지 `memory` 작업으로 정리한다. 이 작업은 내부용이라 API로 요청할 수 없고, 기다리는 다른 작업이 모두 끝난 뒤에 돌며 대기열 정원에 세지 않는다. 실패하면 다음 새 대화 때 다시 시도하고, 같은 내용으로 3번 실패하면 멈춘다. 모델은 `TASK_MODELS.memory`를 쓰고, 없으면 `tutor`의 경로를 따른다.
- 정리 결과는 대화 정리 노트와 학습 프로필([볼트 구조](ARCHITECTURE.md))이다. 프로필에는 학생이 쓴 말이나 채점 결과를 그대로 인용할 수 있는 내용만 더한다. 앱이 쓰는 줄은 설명 방식 10개, 이해한 것 20개까지이며 넘으면 오래된 것부터 뺀다.
- 같은 작업이 대화에서 약점을 찾아 채점과 같은 약점 위키(`05_Wiki`)에 넣는다. 모델은 후보만 내고, 넣을지는 고정 규칙(`study_engine/memory.py`의 `spot`·`record`)이 정한다.
  1. 인용은 학생이 쓴 질문에 글자 그대로 있어야 한다.
  2. `said_confused`는 그 질문에 "헷갈려", "모르겠어" 같은 표현이 있어야 하고, `asked_again`은 서로 다른 질문 2개가 있어야 하며, `wrong_claim`은 틀린 말 자체를 인용해야 한다. 한 번 물어본 것은 약점이 아니다.
  3. 같은 대화의 뒤쪽에서 학생이 자기 말로 설명했으면(15자 이상) 해결된 것으로 본다. 새로 넣지 않고, 대화에서만 나온 기존 항목은 `resolved`로 바꾼다. 채점에서 나온 항목은 대화로 해결되지 않는다.
  4. `wrong_claim`은 `misconceptions`, 나머지는 `unknowns`에 넣는다. 이미 있는 `issue_id`면 그 항목에 근거로 더하며, 한 대화는 한 번만 센다. 새 대화에서 다시 나오면 `open`으로 되돌린다.
- `live` 채점이 `graded`로 끝나면 `wiki_curator` 작업이 자동으로 이어진다. `manual_review_required`는 넣지 않는다.
- tutor·examiner는 인터뷰에서 아직 해결되지 않은 약점을 최근 10개까지 `interview_weaknesses`로 받는다.
- `live`의 tutor·examiner·notes는 두 프로필을 각각 앞 6,000자까지 `profile`로 받아 설명 방식과 초점에만 쓴다. grader와 인터뷰는 받지 않는다.
- 대화 기능 이전에 남아 있던 작업은 첫 실행 때 과목·기록 유형별로 대화 하나에 모은다.

### 모델 선택

`GET /api/models`는 고를 수 있는 모델과 작업 종류별 기본 모델을 돌려준다. 키 이름은 skill 이름(`examiner`, `grader`, `tutor`, `interviewer`, `notes`)이며 설정에 없는 skill은 `defaults`에서 빠진다. 라우팅을 설정하지 않으면 `{"choices":[],"defaults":{}}`.

```json
{"choices":[{"id":"gpt-astra","label":"GPT Astra","provider":"openai-codex","model":"gpt-6.3-astra"},{"id":"gpt-sol","label":"GPT Sol","provider":"openai-codex","model":"gpt-6.2-sol"},{"id":"claude-sonnet","label":"Claude Sonnet","provider":"example-provider","model":"claude-sonnet-5-5"}],"defaults":{"examiner":{"choice":"gpt-astra","label":"GPT Astra","reasoning":"medium","fallback":null},"tutor":{"choice":"claude-sonnet","label":"Claude Sonnet","reasoning":"medium","fallback":"gpt-sol"}}}
```

- 설정은 환경 변수 두 개다. `MODEL_CHOICES`는 `{id, label, provider, model}` 배열(`id`는 `[a-z0-9][a-z0-9_-]{0,31}`, `label` 1–40자), `TASK_MODELS`는 skill별 `{choice, reasoning?, fallback?}` 객체다. `reasoning`은 `none`·`minimal`·`low`·`medium`·`high`·`xhigh`·`max`·`ultra` 중 하나, `fallback`은 `choice`와 다른 `MODEL_CHOICES` id. 형식이 틀리면 `entrypoint.py`는 시작하지 않고, 앱만 띄운 경우 모든 API가 503 `service_unavailable`이며 서버 로그에 잘못된 항목을 남긴다. 예시는 `.env.example`.
- live 모드에서 hermes 실행기에 `--provider`·`--model`·`--reasoning`을 넘긴다. `model`을 직접 고르면 그 모델 하나만 시도하고 effort는 그 작업 종류의 `reasoning`을 따른다.
- 대체 모델은 자동 경로에서만 쓴다. 기본 모델이 크레딧·할당량 소진(실행기 종료 코드 3)으로 실패하면 `fallback`으로 한 번 다시 시도한다. 직접 고른 모델이 소진되면 대체 없이 작업이 `model_unavailable`로 실패한다.
- `inference_runner.py`(OpenAI 호환 단일 엔드포인트 실행기)는 이 플래그를 무시하고 `MODEL_NAME`만 쓴다. fixture 모드도 라우팅을 쓰지 않으며 결과에 `answered_by`가 없다.

## 작업 응답과 화면 상태

```json
{"job_id":"job-10000000-0000-4000-8000-000000000010","skill":"examiner","course":"01_Sample_Course","record_type":"sample","status":"queued","created_at":"2026-01-01T00:00:00Z","started_at":null,"finished_at":null,"result":null,"error":null}
```

작업 제출 후 `Location`으로 폴링(예: 500–1000 ms). `queued` → `running` → `succeeded` / `failed` / `timed_out`. 성공 작업의 `result` 예시:

```json
{"artifacts":[{"kind":"exam","id":"exam-10000000-0000-4000-8000-000000000011","scope":"course","path":"02_Exams/sample/exam-10000000-0000-4000-8000-000000000011.md","media_type":"text/markdown","download_url":"/api/courses/01_Sample_Course/files/02_Exams/sample/exam-10000000-0000-4000-8000-000000000011.md"}],"changed":true,"grading_status":null}
```

라우팅된 모델이 답한 examiner·grader·tutor 결과에는 `"answered_by":{"id":"claude-sonnet","label":"Claude Sonnet","reasoning":"medium","fallback_from":null}`가 붙는다. 대체 모델이 답했으면 `fallback_from`에 원래 기본 모델 id가 들어간다. 라우팅이 없거나 모델을 부르지 않은 결과에는 키가 없다.

`kind`: `exam`/`feedback`/`wiki`/`weakness_log`. grader는 `grading_status=graded` 또는 `manual_review_required`이며 둘 다 Job 성공일 수 있다. 큐레이터는 위키 3개(`id:null`) + 전역 로그 1개(`scope:vault`, `path:00_System/weakness_log.md`, `id:null`, `download_url:null`), 이미 반영된 경우 `changed:false`. tutor는 `{"artifacts":[],"changed":false,"grading_status":null,"answer":"답변"}`이고 렌더러에서 평문으로 표시한다. 실패 시 `result:null`, `error`는 아래 오류의 내부 객체; `started_at`은 큐 만료 등 시작하지 않은 경우 null. 종료 작업은 기본 7일 보존.

## 플래너와 액티브 리콜

플래너는 볼트의 `<과목>/planner.md`에 저장한다. `PUT .../planner`의 본문은 `{"weeks": 1~99 정수}`다. 주차를 줄여도 적어 둔 행은 파일에 남고, 다시 늘리면 보인다. `PATCH .../planner/{week}`는 `progress`(한 줄, 500자까지), `difficulty`(`high`·`medium`·`low`·`null`), `studied_on`(`YYYY-MM-DD`·`null`), `status`(`planned`·`in_progress`·`done`) 중 바꿀 것만 받는다. 손으로 고친 파일이 형식에 맞지 않으면 409 `planner_schema_conflict`이며 앱은 그 파일을 쓰지 않는다.

- `done`이 되면 `studied_on`이 비어 있을 때 오늘로 채우고, 그날부터 3·7·30일 뒤에 시험을 만든다. 일정은 저장하지 않고 플래너에서 매번 계산한다. 날짜를 바꾸거나 `done`을 풀면 일정도 바뀐다. 날짜는 서버의 현지 날짜다.
- 각 행의 `recalls`는 `stage`(3·7·30), `due_on`, `state`, `exam_id`다. `state`는 `scheduled`, `due`, `making`, `ready`, `retrying`, `failed`, `no_lecture`(강의 자료 없음), `passed`(만들지 않음)다.
- `passed`가 되는 경우는 둘이다. 완료로 바꾼 날에 이미 지난 단계, 그리고 같은 주차의 더 뒤 단계도 날짜가 된 단계.
- 서버의 작업 스레드가 약 1분마다 확인한다. 다른 작업이 없을 때 한 번에 하나만 만든다. 서버가 꺼져 있던 동안의 일정은 켜진 뒤에 만든다. 숨긴 과목은 만들지도 알리지도 않는다.
- 실패하면 10분, 1시간, 6시간, 24시간 뒤에 다시 시도하고 다섯 번째 실패에서 멈춘다. 서버 종료와 대기 시간 초과는 횟수에 넣지 않는다.
- 강의는 진도와 미해결 약점(복습 필요도 하 제외)의 낱말이 많이 나오는 순서로 최대 5개를 고른다. 읽은 본문은 `lecture_text` 표에 두어 한 번만 판독한다.
- 만든 기록과 알림도 볼트마다 따로 센다.
- `POST /api/recalls/read`의 본문은 `{"exam_ids":[...]}`다.

시험 목록의 `recall`은 이렇게 만든 시험이면 `{"week","stage","studied_on"}`, 아니면 `null`이다. 이 시험은 회차 번호를 쓰지 않으며 제목은 `<3일 액티브 리콜>`, `<7일 액티브 리콜>`, `<1개월 액티브 리콜>`이다. `POST /api/jobs`로는 요청할 수 없다.

## 파일과 위키

`PATCH /api/courses/{course}/wiki/{issue_id}`는 약점의 복습 필요도를 바꾼다. 본문은 `record_type`과 `priority`(`high`·`medium`·`low`)다. 없는 항목은 404 `issue_not_found`. examiner는 `high`를 맨 앞에 두고 항목마다 한 문제 이상 내도록 지시받는다. `low`는 자리가 남을 때 한 항목만 전달된다. 새 근거가 쌓여도 `priority`는 바뀌지 않는다.

다운로드 예: `/api/courses/01_Sample_Course/files/02_Exams/sample/exam-10000000-0000-4000-8000-000000000002.md?format=pdf`. `format=pdf`는 MD를 메모리에서 변환; PDF에 붙이면 원본 반환. 그 외 쿼리/포맷 불가. `01_Lectures`, `02_Exams`, `03_Submissions`, `04_Feedback`, `07_Notes` 아래 정해진 `sample|live`·UUIDv4 파일명과 `05_Wiki/{unknowns,misconceptions,recurring_mistakes}.md`만 허용하며 TXT/이미지·설정·전역 로그는 다운로드 라우트에서 제외한다. MD를 브라우저에서 렌더링하는 클라이언트는 비신뢰 콘텐츠로 처리한다.

```json
{"schema_version":1,"course":"01_Sample_Course","unknowns":[],"misconceptions":[{"issue_id":"pk-allows-null","title":"기본키는 NULL을 허용한다","record_type":"sample","origin":"phase1","status":"open","notes":"","feedback_ids":["fb-10000000-0000-4000-8000-000000000004"],"count":1,"distinct_submission_count":1,"is_recurring":false}],"recurring_mistakes":[]}
```

`count`는 피드백 개수, `distinct_submission_count`는 고유 제출 개수다. `is_recurring`은 반복 실수 분류에서 고유 제출 2개 이상일 때만 true. 화면은 `record_type`별로 분리한다.

### 시험 목록

`GET /api/courses/{course}/exams`는 볼트에 저장된 과목의 시험과 각 시험의 채점 결과 요약을 읽기 전용으로 돌려준다. `sample`·`live` 두 기록 유형을 모두 담으며 필터링은 클라이언트가 한다. 숨긴 과목도 조회 가능.

```json
{"exams":[{"id":"exam-10000000-0000-4000-8000-000000000002","record_type":"sample","created_at":"2026-01-01T00:00:00Z","question_count":1,"total_possible":2,"download_url":"/api/courses/01_Sample_Course/files/02_Exams/sample/exam-10000000-0000-4000-8000-000000000002.md","feedbacks":[{"id":"fb-10000000-0000-4000-8000-000000000004","submission_id":"sub-10000000-0000-4000-8000-000000000003","created_at":"2026-01-01T00:00:00Z","status":"graded","total_awarded":1,"total_possible":2,"download_url":"/api/courses/01_Sample_Course/files/04_Feedback/sample/fb-10000000-0000-4000-8000-000000000004.md"}]}]}
```

- 시험은 `(created_at, id)` 오름차순이다. 기록 유형별로 거른 뒤의 순번 + 1을 회차로 쓸 수 있다. `total_possible`은 모든 문항 기준 배점의 합.
- `feedbacks`는 `exam_id`가 이 시험이고 기록 유형이 같은 피드백만 `(created_at, id)` 오름차순으로 담는다. 없으면 `[]`(미채점). `status`는 `graded` 또는 `manual_review_required`이며 후자는 `total_awarded`가 `null`.
- `02_Exams/{sample|live}/exam-<UUIDv4>.md`, `04_Feedback/{sample|live}/fb-<UUIDv4>.md` 이름의 일반 파일만 읽는다(심볼릭 링크·하드 링크 제외). 폴더가 없으면 빈 목록. 파싱에 실패하거나 frontmatter의 `course`·`record_type`·`id`가 위치와 다른 파일, 존재하지 않는 시험을 가리키는 피드백은 목록에서 빠지고 전체 요청은 실패하지 않는다(서버 로그에 파일명만 경고).
- 오류: 과목 ID 형식 위반 400 `invalid_path`, 미등록 과목 404 `course_not_found`.

### 자료 목록

`GET /api/courses/{course}/sources`는 볼트에 있는 과목의 강의 자료와 제출 답안 파일을 읽기 전용으로 돌려준다. `sample`·`live` 두 기록 유형을 모두 담으며 필터링은 클라이언트가 한다. 숨긴 과목도 조회 가능. 파일 본문은 읽지 않는다.

```json
{"sources":[{"id":"lec-10000000-0000-4000-8000-000000000001","kind":"lecture","record_type":"sample","path":"01_Lectures/sample/lec-10000000-0000-4000-8000-000000000001.md","media_type":"text/markdown","size_bytes":170,"modified_at":"2026-01-01T00:00:00Z","original_name":null,"download_url":"/api/courses/01_Sample_Course/files/01_Lectures/sample/lec-10000000-0000-4000-8000-000000000001.md"}]}
```

- `kind`는 `lecture`(`01_Lectures`) 또는 `submission`(`03_Submissions`). `modified_at`은 파일 수정 시각(UTC)이며 목록은 `(modified_at, id)` 오름차순이다.
- `original_name`은 업로드 때 보낸 파일명으로, 볼트가 아니라 런타임 DB(`upload_names` 표)에 저장된다. 이 기능 이전에 올렸거나 Obsidian에서 직접 넣은 파일은 `null`.
- `download_url`은 다운로드 라우트가 내주는 MD·PDF만 채우고 TXT·이미지는 `null`.
- `01_Lectures/{sample|live}/lec-<UUIDv4>.{pdf,jpg,png,txt,md}`, `03_Submissions/{sample|live}/sub-<UUIDv4>.{…}` 이름의 일반 파일만 담는다(심볼릭 링크·하드 링크·20 MiB 초과 제외). 폴더가 없으면 빈 목록. 조건에 맞지 않거나 읽을 수 없는 파일은 빠지고 전체 요청은 실패하지 않는다(서버 로그에 파일명만 경고).
- 오류: 과목 ID 형식 위반 400 `invalid_path`, 미등록 과목 404 `course_not_found`.

## 설정과 온보딩 (2026-12-20)

대시보드 ⚙ 설정 화면이 쓰는 API다. 모두 위 요청 출처 검사를 그대로 거치며, 볼트가 없거나 준비되지 않아 다른 API가 503일 때도 동작한다.

**저장 위치와 우선순위.** 사용자가 저장한 값은 `<RUNTIME_DIR>/user_config.json`(기본 `.runtime/`, git 제외)에 둔다. 임시 파일에 쓴 뒤 교체하며 권한은 매번 `0600`으로 맞춘다. 파일이 없거나 필드가 `null`이면 `.env` 값을 그대로 쓴다. 그래서 이 파일이 없는 기존 설치(`.env`의 `RUNNER_MODE`, `HERMES_CMD`, `MODEL_CHOICES`/`TASK_MODELS`, `VAULT_PATH`)는 동작이 바뀌지 않는다. 파일을 읽을 수 없거나 형식이 틀리면 무시하고 `.env`를 쓰며, 서버 로그에는 내용 없이 경고만 남기고 `config_error: true`로 알린다. 다음 저장이 파일을 새로 쓴다.

| 항목 | 파일 값이 있을 때 | 없을 때 (`.env`) |
|---|---|---|
| LLM 백엔드 `llm.backend` | `direct`·`claude_cli`·`codex_cli`·`hermes` | `RUNNER_MODE=fixture` → fixture, `live` → `HERMES_CMD` 그대로 |
| 볼트 `vault_path` | 절대 경로, 쓰기 가능, `00_System/courses.yml`이 있을 때만 `VAULT_PATH` 대신 사용 | `VAULT_PATH` |
| 프로필 이름 설정 | `app_name`, `workspace_name` | `APP_NAME`, `DASHBOARD_NAME` 또는 `UNIVERSITY_NAME` |

`hermes`는 `.env`의 `HERMES_CMD`와 모델 라우팅을 그대로 쓴다. 모델 라우팅(`MODEL_CHOICES`/`TASK_MODELS`)과 작업별 `model` 선택은 hermes 경로(과 fixture)에서만 적용된다. `direct`·`claude_cli`·`codex_cli`에서는 `GET /api/models`가 `{"choices":[],"defaults":{}}`이고 작업에 `model`을 보내면 400 `unknown_model`이다. LLM 설정은 작업마다 새로 읽으므로 저장 즉시 다음 호출부터 적용된다.

**백엔드.** 모든 백엔드는 같은 runner 프로토콜을 쓰는 자식 프로세스라서 시간 제한·중단·출력 한도·프로세스 그룹 종료가 동일하게 적용된다.

| backend | 실행 | 그림 검수 |
|---|---|---|
| `direct` | `inference_runner.py`. `openai`는 `https://api.openai.com/v1/chat/completions`, `anthropic`은 `https://api.anthropic.com/v1/messages`(`x-api-key`, `anthropic-version: 2023-06-01`), `openai_compatible`은 `base_url` + `/chat/completions`. API 키는 자식 프로세스 환경 변수로만 넘기고 argv·로그·응답에 남기지 않는다 | 설정한 모델로 1회 (대체 없음) |
| `claude_cli` | `cli_runner.py --cli claude`. `claude -p --output-format json --tools "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --safe-mode --disable-slash-commands --no-session-persistence --permission-mode dontAsk [--model]`, 프롬프트는 stdin | 생략 |
| `codex_cli` | `cli_runner.py --cli codex`. `codex exec --json --ephemeral --skip-git-repo-check --ignore-user-config --ignore-rules --sandbox read-only -c approval_policy="never" -c web_search="disabled"`, 그리고 `shell_tool`·`unified_exec`·`view_image`·`image_generation`·`apps`·`plugins`·`multi_agent`·`computer_use`·`browser_use`·`hooks` 기능을 `--disable`한다. 명령 실행·파일 변경 같은 도구 이벤트가 나오면 실패 처리한다 | 생략 |
| `hermes` | `HERMES_CMD` + 라우팅 플래그 (기존과 동일) | 기존 규칙 (`claude-sonnet` → `gpt-sol`) |

CLI 백엔드는 각 CLI의 자체 로그인(`HOME`)으로 인증하며 이 앱의 API 키를 받지 않는다. 크레딧·로그인·모델 없음처럼 알아볼 수 있는 실패는 `model_unavailable`, 나머지는 `runner_failed`다. 그림 검수를 생략하면 시험지는 그대로 만들어지고 `visual_review: "skipped"`와 안내 문구가 붙는다. 필요한 설정(키, 모델 이름, CLI 설치)이 비어 있으면 작업은 `not_configured`로 실패한다.

### `GET /api/settings`

```json
{"needs_setup":true,"config_error":false,
 "avatar_url":"/avatar.svg","has_custom_avatar":false,
 "sources":{"llm":"env","vault":"env","branding":"env"},
 "branding":{"app_name":"Study Agent OS","workspace_name":null},
 "llm":{"backend":"fixture",
        "direct":{"provider":"openai","base_url":null,"model":null,"has_api_key":false,"api_key_masked":null},
        "claude_cli":{"model":null},"codex_cli":{"model":null}},
 "detected":{"claude":false,"codex":false,"hermes":false},
 "vault":{"path":"/abs/vault","ready":false,"workspace_default":"/abs/project/workspace_vault"}}
```

- API 키 원문은 어떤 응답에도 없다. `api_key_masked`는 앞 3자 + `...` + 끝 4자(`sk-...1234`), 12자 미만이면 `...`과 끝 2자 이하.
- `llm.backend`는 실제로 쓰이는 백엔드다(파일에 없고 `RUNNER_MODE=live`이면 `hermes`). `needs_setup`은 볼트가 준비되지 않았거나 백엔드가 fixture일 때 `true`.
- `detected.claude`·`codex`는 서버 `PATH`와 `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`에서 실행 파일을 찾았는지, `hermes`는 `HERMES_CMD`의 첫 항목이 실행 가능한 절대 경로인지다.
- `vault.ready`는 현재 볼트의 `00_System/courses.yml`을 읽을 수 있는지다.

- 기존 저장 키 `branding.app_name`은 워크스페이스 이름, `branding.workspace_name`은 선택 사항인 프로필 이름으로 표시한다.

### `/api/settings/avatar`

`POST`는 `multipart/form-data`의 `file` 하나를 받는다. PNG, JPEG, WebP만 허용하며 MIME이 실제 이미지와 일치해야 한다. 손상된 파일, SVG, 2,500만 화소 초과는 400, 파일 2 MiB 또는 전체 요청 2 MiB + 64 KiB 초과는 413이다. 검증 실패 시 현재 사진을 유지한다.

사진은 첫 프레임을 방향 보정하고 메타데이터를 제거해 최대 512 × 512 크기로 저장한다. 파일명은 서버가 형식에 따라 `.runtime/avatar.png`, `avatar.jpg`, `avatar.webp` 중 하나로 지정한다. 사진 변경은 설정 초안이나 볼트에 쓰지 않는다.

업로드하면 `avatar_url`은 `/api/settings/avatar?v=<수정 시각(ns)>`이고 `has_custom_avatar`는 `true`다. `DELETE`는 여러 번 요청해도 되며 `AVATAR_URL` 또는 `/avatar.svg`와 `false`를 반환한다.

### `PUT /api/settings`

본문은 저장 형식의 일부 `{"branding"?, "llm"?, "vault_path"?}`이며 보낸 필드만 바뀐다. 빈 문자열은 `null`(미설정)과 같다. `llm.direct.api_key`는 생략하면 유지하되 `provider`가 바뀌면 삭제하고(다른 서비스로 키가 가지 않게), `""`이면 삭제, 문자열이면 교체한다. `llm.backend: null`이나 `vault_path: null`은 `.env` 설정으로 되돌린다.

```json
{"llm":{"backend":"direct","direct":{"provider":"openai_compatible","base_url":"https://gateway.example/v1","model":"model-name","api_key":"sk-..."}}}
```

- 검사: `backend`·`provider` 열거값, `base_url`은 https(루프백 `127.0.0.1`·`::1`·`localhost`만 http 허용)이며 계정·쿼리·조각 없음, 모델 이름은 `[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}`, 이름은 80자 이하·제어 문자 없음, 알 수 없는 필드 없음. 위반은 422 `validation_error`이고 아무것도 저장하지 않는다.
- `vault_path`는 아래 검증을 통과하고 쓰기 가능해야 한다(아니면 422 `vault_invalid`). `00_System/courses.yml`이 없으면 422 `vault_not_initialized`. 볼트를 바꾸면 작업 잠금 안에서 볼트 루트를 교체하고, 준비되지 않았던 앱은 이때 준비 상태가 된다(작업 처리기 시작). 대기·실행 중인 작업이나 끝나지 않은 위키 쓰기가 있으면 409 `settings_busy`.
- 응답은 `GET /api/settings`와 같다.

### `POST /api/settings/test-llm`

본문 `{}` 또는 `{"llm":{...}}`. 보낸 초안을 저장된 설정 위에 겹쳐 시험하며 저장하지 않는다(키를 생략하면 저장된 키). 고른 백엔드로 `connection_test` 스킬(`{"ok":true}`만 돌려받음)을 30초 제한으로 한 번 호출한다.

- 성공 `{"ok":true,"backend":"direct","latency_ms":812}`.
- 실패 `{"ok":false,"backend":"claude_cli","error":"model_unavailable","message":"모델을 쓸 수 없습니다. ..."}`. `error`는 `model_unavailable`·`runner_failed`·`runner_output_invalid`·`execution_timeout`·`not_configured`(fixture, 키·모델 누락, CLI 미설치, `HERMES_CMD` 없음) 중 하나이고 `message`는 비밀값 없는 한국어 안내다.

### `POST /api/settings/vault/validate`

본문 `{"path":"/abs/path"}`(`~`는 홈으로 펼침). 아무것도 만들지 않는다.

```json
{"path":"/abs/path","exists":true,"is_dir":true,"writable":true,"obsidian":true,"initialized":false,"error":null}
```

`obsidian`은 `.obsidian/` 폴더가 있는지, `initialized`는 `00_System/courses.yml`이 있고 형식이 맞는지다. `error`는 `null` 또는 `invalid_path`(문자열 아님·빈 값·제어 문자), `not_absolute`(상대 경로·`..`), `inside_runtime`(런타임 폴더 안이거나 그 상위, 예: 프로젝트 루트), `symlink`(경로 어딘가에 심볼릭 링크. 볼트는 링크를 따라가지 않으므로 실제 경로를 입력해야 한다).

### `POST /api/settings/vault/init`

본문 `{"path":"/abs/path"}` 또는 `{"use_workspace_default":true}`(프로젝트의 `workspace_vault/`, git 제외). 앱이 볼트 수준에서 읽는 파일 중 없는 것만 만들고 기존 파일은 절대 덮어쓰지 않는다(`O_EXCL`). 대상 폴더가 없으면 부모가 있을 때만 그 폴더 하나를 만든다.

- 만드는 것: `00_System/`, `00_System/courses.yml`(`schema_version: 1`, `courses: []`), `00_System/weakness_log.md`(빈 약점 원장). 과목 폴더(`01_Lectures`…`05_Wiki`, `COURSE.md`)는 과목을 추가할 때(`POST /api/courses`), `assets/`는 첫 그림을 저장할 때 생기므로 여기서 만들지 않는다.
- 응답 `{"path":"/abs/path","created":[".","00_System","00_System/courses.yml","00_System/weakness_log.md"],"existing":[],"validate":{...}}`. 경로는 볼트 상대이고 `.`은 볼트 폴더 자체다.
- 활성 볼트는 바꾸지 않는다. 이어서 `PUT /api/settings {"vault_path": ...}`를 보낸다. 검증 오류가 있거나 부모 폴더가 없으면 422 `vault_invalid`.

## 오류

```json
{"error":{"code":"queue_full","message":"queue full","details":{}}}
```

| HTTP | 주요 코드 |
|---|---|
| 400 | `invalid_request`, `invalid_path`, `unknown_model` |
| 403 | `forbidden_origin` |
| 404 | `course_not_found`, `file_not_found`, `job_not_found`, `chat_not_found`, `issue_not_found`, `planner_week_not_found` |
| 409 | `course_exists`, `wiki_schema_conflict`, `curation_conflict`, `settings_busy` |
| 413 | `upload_too_large` |
| 415 | `unsupported_media`, `content_mismatch` |
| 422 | `validation_error`, `vault_invalid`, `vault_not_initialized`, `exam_guide_invalid`, `pdf_glyph_unsupported`, `pdf_render_failed`, `pdf_page_limit` (PDF 100쪽 초과) |
| 429 | `queue_full` |
| 503 | `service_unavailable`, `wiki_recovery_conflict`, `pdf_font_unavailable` |

작업 예외: `queue_timeout`, `execution_timeout`, `worker_interrupted`, `runner_failed`, `runner_output_invalid`, `runner_output_limit`, `input_too_large`, `lecture_unreadable`, `attachment_unreadable`, `exam_guide_invalid`, `feedback_not_final`, `model_unavailable`(고른 모델 또는 대체까지 크레딧·할당량 소진), `not_configured`(설정 화면에서 고른 백엔드의 키·모델·CLI가 비어 있음) 등. 오류 상세에 원시 모델 출력을 담지 않는다.

실행과 미검증 항목은 [README](README.md), 문서/runner 스키마 원 계약은 [ARCHITECTURE](ARCHITECTURE.md) 참조.

## Interview

아래 경로 앞에 `/api/courses/{course}`를 붙인다. 과목 내 강의만 대상으로 하며 일반 작업 생성 API와 분리한다.

| 요청 | 응답 및 용도 |
|---|---|
| `POST /interviews` | 강의 ID 배열 `lecture_ids` 1~10개. 선택 필드 `record_type` 기본 live, `message` 기본 빈 문자열, `model` 미지정 시 자동 라우팅 |
| `GET /interviews` | `sessions`에 진행 중 세션을 최근 수정순으로 반환. 화면에서 live만 표시 |
| `GET /interviews/{id}` | 파일 버전, 대화 턴, 현재 상태, 종료 시 요약과 다음 질문 |
| `POST /interviews/{id}/turns` | `action`은 answer(기본), hint, explain, back, skip, end 중 하나. answer에는 공백이 아닌 `message` 필요. 선택 필드 `model`, `revision`(마지막으로 읽은 turns 길이) |
| `GET /interview-weaknesses` | `issues`에 목표, 기록 유형, 복습 우선순위와 근거별 이력 반환 |

두 POST는 202와 `{session_id, job}`을 반환한다. Location 경로에서 작업 상태를 조회하고 성공 후 세션을 다시 읽는다. 실패하면 마지막 성공 턴까지 보존된다. 다른 턴 처리 중이면 409 interview_busy, 오래된 revision은 409 interview_changed, 종료 후 전송은 409 interview_ended다. 모델을 직접 고른 경우 해당 요청에만 적용한다.

저장하고 나가기는 새 턴을 보내지 않는다. 종료는 end 작업 성공 시 확정된다. summary의 independent, fixed_with_help, still_stuck, not_asked는 문자열 배열이며 next_question은 별도 문자열이다. 약점은 세션 종료 시에만 저장한다.

`05_Wiki/interview_weaknesses.md`를 손으로 고쳐 형식이 맞지 않으면 인터뷰는 그대로 진행한다. 그 세션은 이 위키를 읽지도 쓰지도 않으며, 작업 결과의 `wiki_warning`에 안내 문구가 담긴다(평소에는 `null`). `GET /interview-weaknesses`는 이 경우 계속 409 `wiki_schema_conflict`다.

강의 추출이 일시적으로 실패해도 그 강의의 이전 판정과 돌아갈 질문은 지우지 않는다. 판정을 무효로 하는 것은 강의 내용(버전)이 바뀐 경우뿐이다. 읽지 못한 강의는 그 턴의 근거에서 빠지고, 그 강의의 질문으로 back·up 하면 `lecture_unreadable`로 실패하며 세션은 바뀌지 않는다. 그 상태로 종료하면 해당 판정은 세션에 남고 위키에는 올리지 않는다.

## 공학 시각화 (2026-12-19)

기존 요청 형식과 모델 선택 정책은 그대로다. 모델 출력에 다음 선택 필드를 지원한다.

- examiner: 각 `questions[]`에 `visualization: {language: "python" | "svg", code: string, alt: string} | null`.
- tutor 및 Interview 일반 턴: `visualizations: []` (최대 4개). Interview 종료 형식은 변경 없음.
- 시각화가 없으면 추가 렌더링·검수 모델 호출을 하지 않는다.

생성 이미지는 과목별 `assets/vis-{uuid}.png`에 저장한다. `GET /api/courses/{course}/files/assets/vis-{uuid}.png`는 PNG와 `nosniff`를 반환한다. 임의 경로, 심볼릭 링크 및 PNG의 `format=pdf` 요청은 허용하지 않는다. 시험지에는 `![설명](../../assets/vis-{uuid}.png)`를, 채팅 응답에는 같은 파일의 API 경로를 삽입한다. 프론트엔드는 이 이미지 경로만 표시하고 외부 이미지 URL을 차단한다. 기존 채팅 일반 텍스트·줄바꿈은 보존한다.

PDF 내보내기는 같은 과목의 허용된 이미지 경로만 Vault로 읽어 base64 PNG와 마크다운을 미디어 자식 프로세스에 전달한다. 미디어 프로세스는 이미지 경로를 직접 열거나 URL을 가져오지 않는다. 최대 폭 460pt·높이 620pt에 원래 종횡비를 유지하여 배치한다. 렌더러와 PDF는 같은 한도(`visual_child.PNG_LIMIT` 4MiB, `MAX_PIXELS` 1천만 화소)를 쓴다. SVG는 기본 2배로 그리되 이 화소 한도 안으로 배율을 줄인다(1600×1600 → 3161×3161). 그림 파일이 없거나 PNG가 아니거나 손상되었으면(심볼릭 링크 포함) PDF 전체를 실패시키지 않고 그 자리에 `[그림을 불러오지 못했습니다: 파일명]`을 넣는다.

시각화가 있는 시험은 내부 `visual_review` 호출로 본문·루브릭·PNG를 함께 검수한다. 이 내부 작업은 `/api/jobs`로 직접 제출하는 스킬이 아니다. `claude-sonnet` 선택지를 medium effort로 호출하고, 크레딧 소진(402) 또는 모델 사용 불가이면 `gpt-sol`로 최대 한 번 대체한다. 다른 장애, 모델 미설정, fixture 모드, 직접 HTTP 러너의 모델 라우팅 미지원 환경은 검수 생략 안내를 시험지에 남긴다. 설정 화면에서 고른 백엔드가 `direct`이면 그 모델로 한 번만 검수하고, `claude_cli`·`codex_cli`는 이미지를 받지 않으므로 검수를 생략한다(아래 설정과 온보딩). 사용자가 고른 **출제 모델**과 기존 수동 선택 폴백 규칙은 바꾸지 않는다.

검수 의견에 따른 전체 시험 재생성은 최대 1회다. 수정 질문의 출처·루브릭 검증을 다시 수행한다. 수정본의 렌더링/검증 실패 시 원본을 유지한다. 수정본은 추가 자동 검수 없이 제공됨을 명시한다. 작업 결과에는 선택 필드 `visual_review` (`not_requested`, `skipped`, `reviewed`, `reviewed_fallback`, `revised_once`, `revision_failed`)와 `visualization_warnings`가 추가된다. `answered_by`는 기존처럼 출제·응답 모델을 가리킨다.

### 실행 경계

`visual_child.py`는 임의 Python을 exec/eval하지 않는 **제한 그래픽 언어 인터프리터**다. `np` 수치 함수, `ax` 그림 함수, 단순 할당·산술만 허용하며 import, 루프, 파일, 네트워크, 일반 객체 접근은 거부한다. SVG도 정적 도형·텍스트 허용 목록으로 새 트리를 만든다. CSS, 외부 참조, image, script, entity, use, foreignObject 등은 거부한다. `inference_runner.py`의 `VISUAL_INSTRUCTIONS`에 지원 문법이 있다.

별도 Python `-I` 프로세스, 환경변수 제한, 15초 벽시계 제한, CPU 12초 제한, 출력 4MiB 제한, 도형/배열/AST 크기 제한을 적용한다. 신뢰 라이브러리 로드 후 audit hook으로 파일·네트워크·프로세스 API를 차단한다(검증된 시스템/Matplotlib 폰트의 읽기만 허용). Linux는 주소 공간도 1GiB로 제한한다. 이것은 OS 컨테이너나 임의 Python/native 코드를 실행하는 범용 샌드박스가 아니다. 허용 문법을 늘릴 때는 객체·호출 접근을 확대하지 말고 이 경계를 유지해야 한다.

Python은 AppleGothic/Arial Unicode MS/NanumGothic/Noto Sans CJK KR과 Matplotlib 내장 mathtext를 사용한다(`usetex=False`). SVG 한글은 메모리 기반 PyMuPDF 한국어 폰트를 사용하며 수학 표기는 Unicode를 사용한다. PNG는 기본 1600×1000, Python 200dpi다. 렌더링 실패는 안내 문구와 함께 기존 답변·시험을 유지한다.
