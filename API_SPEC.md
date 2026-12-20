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
| GET | `/api/courses/{course}/exams` | 200 | `{"exams":[...]}` (아래 시험 목록, 회차 순) |
| GET | `/api/courses/{course}/sources` | 200 | `{"sources":[...]}` (아래 자료 목록, 오래된 순) |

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
{"skill":"wiki_curator","course":"01_Sample_Course","record_type":"sample","feedback_id":"fb-10000000-0000-4000-8000-000000000004"}
```
```json
{"mode":"tutor","course":"01_Sample_Course","record_type":"sample","prompt":"기본키를 설명해 주세요","attachment_paths":["01_Lectures/sample/lec-10000000-0000-4000-8000-000000000001.md"]}
```

- examiner: 강의 ID 1–10개 또는 강의 경로. 둘 다 주면 순서까지 일치. `prompt` 선택.
- grader: 시험·답안 각각 ID 또는 경로. 동시에 지정한 자원은 같은 ID를 가리켜야 한다. `prompt` 선택.
- wiki_curator: `feedback_id`만 추가 가능. 수동 검토 피드백은 누적하지 않는다.
- tutor: `prompt` 필수. 선택된 강의·시험·제출·피드백 읽기만 허용. 세 위키의 열린 항목은 서버가 기록 유형을 필터링해 전달한다. 위키 원본은 혼합 기록이므로 직접 첨부할 수 없다. 선택하지 않은 강의를 자동 탐색하지 않는다.
- examiner·grader·tutor는 선택 필드 `model`(아래 `choices`의 `id`)로 이번 작업의 모델을 고를 수 있다. 등록되지 않은 값은 400 `unknown_model`, wiki_curator에 보내면 422 `validation_error`. 생략하면 작업 종류의 기본 모델(자동)을 쓴다.

### 모델 선택

`GET /api/models`는 고를 수 있는 모델과 작업 종류별 기본 모델을 돌려준다. 키 이름은 skill 이름(`examiner`, `grader`, `tutor`, `interviewer`)이며 설정에 없는 skill은 `defaults`에서 빠진다. 라우팅을 설정하지 않으면 `{"choices":[],"defaults":{}}`.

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

## 파일과 위키

다운로드 예: `/api/courses/01_Sample_Course/files/02_Exams/sample/exam-10000000-0000-4000-8000-000000000002.md?format=pdf`. `format=pdf`는 MD를 메모리에서 변환; PDF에 붙이면 원본 반환. 그 외 쿼리/포맷 불가. `01_Lectures`, `02_Exams`, `03_Submissions`, `04_Feedback` 아래 정해진 `sample|live`·UUIDv4 파일명과 `05_Wiki/{unknowns,misconceptions,recurring_mistakes}.md`만 허용하며 TXT/이미지·설정·전역 로그는 다운로드 라우트에서 제외한다. MD를 브라우저에서 렌더링하는 클라이언트는 비신뢰 콘텐츠로 처리한다.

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

## 오류

```json
{"error":{"code":"queue_full","message":"queue full","details":{}}}
```

| HTTP | 주요 코드 |
|---|---|
| 400 | `invalid_request`, `invalid_path`, `unknown_model` |
| 403 | `forbidden_origin` |
| 404 | `course_not_found`, `file_not_found`, `job_not_found` |
| 409 | `course_exists`, `wiki_schema_conflict`, `curation_conflict` |
| 413 | `upload_too_large` |
| 415 | `unsupported_media`, `content_mismatch` |
| 422 | `validation_error`, `exam_guide_invalid`, `pdf_glyph_unsupported`, `pdf_render_failed`, `pdf_page_limit` (PDF 100쪽 초과) |
| 429 | `queue_full` |
| 503 | `service_unavailable`, `wiki_recovery_conflict`, `pdf_font_unavailable` |

작업 예외: `queue_timeout`, `execution_timeout`, `worker_interrupted`, `runner_failed`, `runner_output_invalid`, `runner_output_limit`, `input_too_large`, `lecture_unreadable`, `attachment_unreadable`, `exam_guide_invalid`, `feedback_not_final`, `model_unavailable`(고른 모델 또는 대체까지 크레딧·할당량 소진) 등. 오류 상세에 원시 모델 출력을 담지 않는다.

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

시각화가 있는 시험은 내부 `visual_review` 호출로 본문·루브릭·PNG를 함께 검수한다. 이 내부 작업은 `/api/jobs`로 직접 제출하는 스킬이 아니다. `claude-sonnet` 선택지를 medium effort로 호출하고, 크레딧 소진(402) 또는 모델 사용 불가이면 `gpt-sol`로 최대 한 번 대체한다. 다른 장애, 모델 미설정, fixture 모드, 직접 HTTP 러너의 모델 라우팅 미지원 환경은 검수 생략 안내를 시험지에 남긴다. 사용자가 고른 **출제 모델**과 기존 수동 선택 폴백 규칙은 바꾸지 않는다.

검수 의견에 따른 전체 시험 재생성은 최대 1회다. 수정 질문의 출처·루브릭 검증을 다시 수행한다. 수정본의 렌더링/검증 실패 시 원본을 유지한다. 수정본은 추가 자동 검수 없이 제공됨을 명시한다. 작업 결과에는 선택 필드 `visual_review` (`not_requested`, `skipped`, `reviewed`, `reviewed_fallback`, `revised_once`, `revision_failed`)와 `visualization_warnings`가 추가된다. `answered_by`는 기존처럼 출제·응답 모델을 가리킨다.

### 실행 경계

`visual_child.py`는 임의 Python을 exec/eval하지 않는 **제한 그래픽 언어 인터프리터**다. `np` 수치 함수, `ax` 그림 함수, 단순 할당·산술만 허용하며 import, 루프, 파일, 네트워크, 일반 객체 접근은 거부한다. SVG도 정적 도형·텍스트 허용 목록으로 새 트리를 만든다. CSS, 외부 참조, image, script, entity, use, foreignObject 등은 거부한다. `inference_runner.py`의 `VISUAL_INSTRUCTIONS`에 지원 문법이 있다.

별도 Python `-I` 프로세스, 환경변수 제한, 15초 벽시계 제한, CPU 12초 제한, 출력 4MiB 제한, 도형/배열/AST 크기 제한을 적용한다. 신뢰 라이브러리 로드 후 audit hook으로 파일·네트워크·프로세스 API를 차단한다(검증된 시스템/Matplotlib 폰트의 읽기만 허용). Linux는 주소 공간도 1GiB로 제한한다. 이것은 OS 컨테이너나 임의 Python/native 코드를 실행하는 범용 샌드박스가 아니다. 허용 문법을 늘릴 때는 객체·호출 접근을 확대하지 말고 이 경계를 유지해야 한다.

Python은 AppleGothic/Arial Unicode MS/NanumGothic/Noto Sans CJK KR과 Matplotlib 내장 mathtext를 사용한다(`usetex=False`). SVG 한글은 메모리 기반 PyMuPDF 한국어 폰트를 사용하며 수학 표기는 Unicode를 사용한다. PNG는 기본 1600×1000, Python 200dpi다. 렌더링 실패는 안내 문구와 함께 기존 답변·시험을 유지한다.
