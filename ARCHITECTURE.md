# Study Agent OS 아키텍처

## 1. 저장 경계

프로젝트 루트에는 코드와 로컬 런타임만 둔다. `VAULT_PATH`는 전용 학습 볼트의 절대 경로이며 Docker에서는 `/data/vault`에 연결한다. 런타임 폴더와 볼트는 서로 포함하지 않아야 한다. 테스트는 샘플 복사본에서 실행한다.

## 2. 볼트 경로 및 문서 계약

아래 `{course}`는 `courses.yml`에서 `id`가 검증된 항목만 허용한다. 모든 식별자는 대소문자를 구분한다. 루트 상대 경로에는 `/`를 쓰며 별칭·자동 탐색은 없다.

| 루트 상대 경로 | 소유 및 용도 |
|---|---|
| `00_System/courses.yml` | 읽기 전용 과목 레지스트리. `schema_version: 1`, `courses: [{id: string, title: string}]`; `id`는 `[A-Za-z0-9][A-Za-z0-9_-]{0,47}`, 중복 금지 |
| `00_System/weakness_log.md` | wiki_curator의 과목 간 누적 뷰 |
| `<과목>/planner.md` | 주차별 진도·난이도·공부한 날짜·상태(`Planner`). 액티브 리콜 일정은 여기서 계산하고, 만든 기록과 읽음 여부는 런타임 DB의 `recalls` 표에 둔다. 표 바깥의 글은 앱이 바꾸지 않는다 |
| `00_System/learning_profile.md`, `<과목>/learning_profile.md` | 실기록 대화에서 배운 학습 프로필(공통 설명 방식, 과목별 이해). 학생이 직접 고치는 노트다. 앱은 자신이 쓴 그대로인 줄만 바꾸고, 지워진 줄은 다시 쓰지 않는다 |
| `<과목>/08_Chats/live/chat-<uuid>.md` | 대화 정리 노트. 학생이 고친 노트는 덮어쓰지 않는다 |
| `{course}/01_Lectures/{record_type}/lec-{uuid}.{ext}` | 업로드가 생성한 원본 강의 자료 |
| `{course}/02_Exams/{record_type}/exam-{uuid}.md` | examiner의 출제 결과 |
| `{course}/03_Submissions/{record_type}/sub-{uuid}.{ext}` | 업로드가 생성한 원본 답안 |
| `{course}/04_Feedback/{record_type}/fb-{uuid}.md` | grader의 피드백 |
| `{course}/07_Notes/{record_type}/note-{uuid}.md` | notes(자료 만들기)의 요점 정리 노트 |
| `{course}/05_Wiki/unknowns.md` | 미이해·무응답 항목 |
| `{course}/05_Wiki/misconceptions.md` | 틀린 개념·규칙 항목 |
| `{course}/05_Wiki/recurring_mistakes.md` | 실수 후보 및 반복 실수 항목 |

`record_type`은 `sample` 또는 `live`다. 업로드의 `kind`가 `lecture`/`submission` 경로를 자동 선택한다. 확장자 `ext`는 `pdf`, `jpg`, `png`, `txt`, `md`; `.jpeg`는 `.jpg`로 정규화한다. `uuid`는 하이픈 포함 소문자 UUIDv4, 생성물 ID·타입·경로의 접두사가 일치해야 한다. MD 문서는 UTF-8/LF이며 상단 YAML frontmatter에 `schema_version: 1`과 아래 타입별 데이터를 둔다. 사람이 보는 Markdown 본문은 구조화 데이터와 별개이며, 생성 문서는 본문에 루트 상대 wikilink(`[[경로|표시명]]`, MD는 `.md` 생략, 첨부는 확장자 유지)를 포함한다. 원본 MD/TXT에는 API가 frontmatter를 주입하지 않는다.

### 2.1 샘플 시드 (구현 간 고정값)

레지스트리에 `id: 01_Sample_Course`, `title: 샘플 — 데이터베이스 기초`를 둔다. 이 자료 및 답안은 가상 기록이다. 아래 ID는 `01_Sample_Course` 과목에서만 예약하며 경로의 디렉터리는 전부 `sample`로 한다.

| 역할 | ID 및 확장자 | 들어갈 내용 |
|---|---|---|
| 강의 | `lec-10000000-0000-4000-8000-000000000001.md` | 기본키는 행을 고유하게 식별하며 NULL을 허용하지 않는다. 외래키는 참조 무결성에 쓰인다. |
| 출제 | `exam-10000000-0000-4000-8000-000000000002.md` | `q01` 기본키의 역할과 NULL 허용 여부(각 1점); 강의 wikilink/근거, 대상 오개념 `pk-allows-null` |
| 답안 | `sub-10000000-0000-4000-8000-000000000003.txt` | `q01: 행을 고유하게 식별하며 NULL을 허용한다.` |
| 피드백 | `fb-10000000-0000-4000-8000-000000000004.md` | `q01` 부분점수 1/2, 원문 인용, 오개념 `pk-allows-null`, 강의/시험/답안 링크 |

세 위키 파일과 로그는 비어 있는 분류도 생성한다. `misconceptions.md`에는 Phase 1 시드 항목 `pk-allows-null`(제목 `기본키는 NULL을 허용한다`, `record_type: sample`, `origin: phase1`, `status: open`, `notes: ''`)을 먼저 둔다. 샘플 피드백 큐레이션 후 해당 항목과 로그에는 위 피드백 한 건만 집계한다. 전체 샘플을 다시 큐레이션해도 같은 내용과 개수를 유지해야 한다. 샘플은 눈에 띄는 본문 라벨과 `record_type`으로 표시하고, `live`에서 우선순위나 통계에 사용하지 않는다.

### 2.2 구조화 데이터 (YAML 및 JSON의 공통 타입)

`string`은 문자열, `int`는 불리언이 아닌 정수다. 모든 나열 필드는 필수(빈 컬렉션은 아래 허용 범위 참조), 미지 필드와 중복 키는 거절한다. 문서 내 ID는 고유, 모든 교차 참조는 같은 과목·`record_type`의 인가된 자료에 한정한다. `issue_id`는 `[a-z0-9][a-z0-9_-]{0,63}`, `question_id`는 `q[0-9]{2}` (`q01`–`q99`), `criterion_id`는 `c[0-9]{2}` (`c01`–`c99`). 날짜·시각은 YAML에서도 문자열로 직렬화한다. 생성 메타데이터 `id/course/record_type/created_at`은 백엔드가 붙이며 모델이 결정하지 않는다. `created_at`은 RFC 3339 UTC 초 단위(`Z`), 시드는 고정값 `2026-01-01T00:00:00Z`.

| 문서/객체 | 필드 및 제약 |
|---|---|
| `Exam` | `schema_version: 1`, `id`, `course`, `record_type`, `created_at`, `lecture_ids: string[]`(1–10), `questions: Question[]`(1–20) |
| `Question` | `id: question_id`, `prompt: string`, `criteria: Criterion[]`(1–10, 문제 안에서 ID 고유), `source_refs: LectureRef[]`(1–10), `target_issue_ids: issue_id[]`(0–5, 입력에 포함된 우선순위 항목만) |
| `Criterion` | `id: criterion_id`, `answer: string`, `points: int`(1–10) |
| `LectureRef` | `lecture_id: string`, `locator: string`, `quote: string`; `locator`는 `line:N` 또는 `page:N`(1부터), 자료별 백엔드 추출기와 일치. 해당 단위에 정규화 공백 기준 `quote`가 존재해야 함 |
| `Feedback` | `schema_version: 1`, `id`, `course`, `record_type`, `created_at`, `exam_id`, `submission_id`, `status: graded \| manual_review_required`, `items: FeedbackItem[]`(시험 문제별 정확히 하나), `total_awarded: int \| null`, `total_possible: int`, `misconception_tags: issue_id[]`, `review_reasons: string[]` |
| `FeedbackItem` | `question_id`, `answer_refs: AnswerRef[]`(무응답·확인 불가면 빈 배열), `awards: Award[]`(각 루브릭 항목에 정확히 하나), `comment: string`, `issues: IssueObservation[]` |
| `AnswerRef` | `locator`, `quote`. 위치 형식과 인용 확인은 `LectureRef`와 같으며 대상은 지정 `submission_id` 하나. 이미지 OCR은 `page:1` |
| `Award` | `criterion_id`, `awarded: int \| null`, 0 이상 루브릭 배점 이하. 판독 불확실 시 `null` |
| `IssueObservation` | `kind: unknowns \| misconceptions \| recurring_mistakes`, `issue_id`, `title: string`; `issue_id`를 재사용할 경우 기존 `kind`와 일치(불일치 관측은 제외하고 `manual_review_required`로 강등) |

일반 문자열은 공백뿐일 수 없고, `prompt`, `comment`, `answer`, `quote`, 검토 사유는 각각 최대 2,000자, `title`은 120자, `locator`는 24자다. `notes`만 빈 문자열을 허용한다. 항목별 사유·관측·답안 인용은 각각 최대 10개다. `graded`에서는 알 수 없는 배점이 없고 `review_reasons: []`; `manual_review_required`에서는 사유가 비어 있지 않고 `total_awarded: null`이다. 합계와 `misconception_tags`(오개념 ID만 중복 제거해 정렬)는 모델 반환값을 사용하지 않고 서버가 계산한다. 루브릭은 판정 근거이며 답안의 주장을 사실로 승격하지 않는다.

예: 시드의 `q01` 루브릭은 `{id: c01, answer: '행을 고유하게 식별한다.', points: 1}`, `{id: c02, answer: 'NULL을 허용하지 않는다.', points: 1}`. 피드백은 `awards: [{criterion_id: c01, awarded: 1}, {criterion_id: c02, awarded: 0}]`, `issues: [{kind: misconceptions, issue_id: pk-allows-null, title: 기본키는 NULL을 허용한다}]`, `misconception_tags: [pk-allows-null]`을 가진다. 인용은 줄 번호와 함께 저장한다.

### 2.3 위키 원장·멱등성·Phase 1 보존

**권위 데이터는 피드백 MD, 약점 로그 내 관측 원장, 위키의 사람이 관리하는 필드다.** 중복 방지나 초기 항목 보존을 프로젝트 로컬 DB에만 의존하지 않는다.

- 위키 frontmatter: `schema_version: 1`, `course`, `kind`, `issues: WikiIssue[]`. `WikiIssue`: `issue_id`, `title: string`, `record_type`, `origin: phase1 | curator | chat`, `status: open | resolved`, `notes: string`(최대 4,000자), `feedback_ids: string[]`(정렬된 고유 목록), `chats: ChatSighting[]`(없으면 빈 목록; `chat_id`, `signal: wrong_claim | said_confused | asked_again`, 학생 원문 `quote`, `observed_at`; 한 대화는 항목당 한 번), `priority: high | medium | low`(학생이 정하는 복습 필요도, 없으면 `medium`; 앱이 스스로 바꾸지 않는다). `count`는 저장하지 않고 목록 길이로 산출한다. 키는 `(course, record_type, kind, issue_id)`다. 동일 `(course, record_type, issue_id)`의 분류 재사용은 금지한다.
- 전역 로그 frontmatter: `schema_version: 1`, `entries: LogEntry[]`; `LogEntry`는 `course`, `record_type`, `kind`, `issue_id`, `feedback_id`, `question_ids: string[]`, `observed_at: string`(피드백 생성 시각). 키는 `(course, record_type, feedback_id, kind, issue_id)`다. 동일 피드백이 같은 항목을 여러 문제에서 관측하면 한 행에 정렬·중복 제거한 문제 ID를 넣는다. `manual_review_required`는 누적 거절(`feedback_not_final`); 자동 채점 여부와 Job 성공 여부는 별개다.
- curator는 저장된 정식 피드백의 관측을 코드로 검증하고 병합한다(모델 불필요). 같은 ID·같은 정규화 관측은 변경 없음, 같은 ID의 관측 변경은 `curation_conflict`로 거절(기존 기여분 유지). `resolved` 항목에 같은 키의 새 관측이 병합되면 `status`를 `open`으로 자동 복귀한다. 참조 피드백 파일이 없거나 유효하지 않으면 `wiki_schema_conflict`(409)로 중단한다. 관측이 없는 피드백은 빈 병합으로 처리한다. 저장된 피드백은 불변이며 리뷰 후 재평가가 필요하면 별도 새 피드백을 생성한다. 하나의 업로드로 재채점된 서로 다른 피드백이 있다면 반복 판정에 같은 `submission_id`를 한 번만 사용한다.
- Phase 1 항목은 관측이 없어도 남긴다. 같은 키는 기존 `title/origin/status/notes`를 우선하고 `feedback_ids`에만 관측을 반영한다. 미리 존재하는 미지원 스키마 또는 지정 영역 밖 내용이 있으면 암묵 마이그레이션/삭제 없이 `wiki_schema_conflict`로 중단한다. 본문은 한 쌍의 `<!-- engine:begin -->` / `<!-- engine:end -->` 안만 치환하며 외부 수기 내용은 그대로 둔다. frontmatter의 수기 필드는 관리 블록 재렌더링에도 유지한다.
- 정렬은 UTF-8 로케일과 무관하게 문자열 오름차순: 위키 `(record_type, issue_id)`, 로그는 원장 키 순서, 각 ID는 사전순. 동일 입력과 수기 내용에 대해 LF/YAML 필드 순서/Markdown 표·링크가 동일해야 한다. 시각은 피드백 원본만 사용하고 렌더 시각이나 무작위 값은 쓰지 않는다. 관측 0건은 미관측, 1개 제출에서 관측은 단일 관측, 서로 다른 2개 이상 제출에서 관측된 `recurring_mistakes`, 또는 대화가 포함된 서로 다른 근거(제출·대화)가 2개 이상인 항목을 반복으로 표시한다. `sample`과 `live`는 별도로 렌더링·집계한다.
- 위키 세 파일과 전역 로그는 단일 작성자와 전역 잠금 아래 갱신한다. 프로젝트 런타임 DB에 파일별 이전/목표 해시와 새 본문을 intent로 먼저 저장, 각 파일을 같은 디렉터리의 예약 임시 파일로 원자 교체한 후 intent 완료를 기록한다. 장애 후 잠금 안에서 이전 해시인 파일만 전진 복구하고, 목표 해시인 파일은 건너뛴다. 제3의 해시(동시 수기 수정)는 덮지 않고 `wiki_recovery_conflict`로 차단한다. 파일/위키 읽기는 해당 잠금과 복구 상태를 확인한다. 임시 파일은 해당 트랜잭션만 생성·정리하고 볼트에 장기 런타임 상태를 두지 않는다. 외부 Obsidian에서 파일 여러 개를 읽을 때의 원자성은 보장하지 않는다.

## 3. 서비스 구조와 단계 책임

`Routes → upload/job/course services → 검증된 볼트 I/O + 프로젝트 SQLite + runner/PDF adapters`. FastAPI 라우트는 경로/JSON 스키마, 자원 코드, 상태를 처리한다. 추출기와 runner는 입력을 받아 결과를 반환할 뿐 볼트 주소나 쓰기 권한을 받지 않는다. 역할별 프롬프트는 프로젝트에 고정하며 API에서 시스템 지시나 스킬을 선택할 수 없다.

- **examiner:** 같은 `record_type`의 `open` 오개념/반복 실수 항목을 먼저 선별한다. 오개념 → 반복 인정 실수 → 실수 후보 순, 각 그룹은 고유 제출 관측 수 내림차순·`issue_id` 오름차순으로 상위 10개를 제공한다. 목록은 출제 순서의 신호이지 사실 출처가 아니다. 문제와 루브릭은 선택된 강의만 근거로 삼고, 항목이 강의로 뒷받침되지 않으면 건너뛴다. 비어 있으면 강의의 핵심 개념으로 출제한다. 모든 문항에 강의 근거가 필요하다.
- **grader:** 시험 루브릭과 원 강의, 선택한 답안만 읽는다. TXT/MD는 UTF-8 줄 단위, PDF는 텍스트 추출 우선·텍스트가 없는 페이지는 페이지별 OCR, JPG/JPEG/PNG는 OCR로 처리한다. 권장 어댑터: PyMuPDF(텍스트/래스터), Pillow(이미지 검증), macOS Vision(OCR), 그 밖의 환경은 Tesseract `kor+eng`. 강의는 읽지 못한 쪽만 빼고 쓰며 신뢰도 기준은 30/100이다. 답안은 빈 추출, 실패, 유효 토큰 신뢰도 80/100 미만 또는 인용 불일치가 채점에 영향을 줄 수 있으면 `manual_review_required`로 남기고 추측하지 않는다. OCR 기능 부재 시 답안은 검토 사유를 기록하고, 강의에서 읽을 수 있는 쪽이 하나도 없으면 `lecture_unreadable`로 실패한다. 신뢰도는 판독 보증이 아니며 사람이 원본을 확인할 수 있게 위치와 참조를 표시한다.
- **wiki_curator:** 저장된 피드백 ID만 입력으로 받아 정규화된 관측을 §2.3대로 반영한다. 약점 ID/분류·위키 경로는 검증된 구조로만 처리한다. 모델 명령 실행이나 자유 경로 편집은 없다.
- 파서/OCR/PDF와 runner의 CPU·메모리·입출력은 제한된 실행 단위에 격리한다. Unicode·수식·표 등 자동 판독이 불충분한 케이스를 정답으로 보정하지 않는다. 업로드 및 출력 처리에 사용자 문자열을 셸, 경로, HTML, PDF 마크업으로 직접 보간하지 않는다.

## 4. HTTP 계약 (`API_SPEC.md`로 인계)

모든 `/api/` JSON은 UTF-8. 요청 오브젝트에 정의 외 필드는 허용하지 않는다. JSON 오류 공통형은 `{"error":{"code":"invalid_request","message":"사람용 메시지","details":{}}}`이며 `details`에는 공개 가능한 필드·이유만 포함한다. 서버 경로, 원시 모델 응답, 인증 정보는 제외한다. 오류 상태: `400 invalid_request/invalid_path`, `404 course_not_found/file_not_found/job_not_found`, `409 curation_conflict/wiki_schema_conflict`, `413 upload_too_large`, `415 unsupported_media/content_mismatch`, `422 validation_error`, `429 queue_full`, `503 service_unavailable/wiki_recovery_conflict`. 잡 실행 이후 오류는 상태 조회 본문에 기록한다.

| 요청 | 계약 |
|---|---|
| `GET /health` | 200 `{"status":"ok","runner_mode":"fixture"}` 또는 `runner_mode: "live"`; 필수 로컬 디렉터리·레지스트리·DB·작업자 준비 실패는 503. 건강 확인은 실모델 인증/vision 검증을 의미하지 않는다. |
| `GET /api/courses` | 200 `{"courses":[{"id":"01_Sample_Course","title":"샘플 — 데이터베이스 기초"}]}`; `id` 순 정렬 |
| `POST /api/uploads` | `multipart/form-data`: `course`, `record_type`, `kind`(`lecture`/`submission`), `file` 단일. 201 `{"id":"lec-…","course":"01_Sample_Course","record_type":"sample","kind":"lecture","original_name":"lecture.md","path":"01_Lectures/sample/lec-….md","media_type":"text/markdown","size_bytes":128}`. `original_name`은 표시용 안전한 basename이며 저장 경로에 쓰지 않는다. |
| `POST /api/jobs` | 202, `Location: /api/jobs/{job_id}`와 생성된 Job JSON. 모든 요청에 `skill`, `course`, `record_type`; 선택 `prompt: string`(최대 2,000자, examiner/grader만; 데이터). examiner 필수 `lecture_ids: string[]`(1–10), grader 필수 `exam_id`, `submission_id`, wiki_curator 필수 `feedback_id`. tutor는 `prompt` 필수, 안전하게 읽을 수 있는 과목 상대 `attachment_paths`(최대 10개) 선택이며 읽기 전용 답변을 반환한다. examiner/grader도 ID 대신(또는 정확히 일치 확인과 함께) 과목 상대 `attachment_paths`로 같은 자료를 가리킬 수 있다. 경로는 해당 모드에서 허용된 디렉터리 및 파일명 문법만 수용하고 같은 과목·기록 유형·자료 ID로 재검증한다. `mode`는 `skill`의 요청 별칭으로 수용한다(동시 제공 시 같은 값). 서로 다른 단계의 필드와 모델 옵션은 거절한다. |
| `GET /api/jobs/{job_id}` | 200 Job JSON, 실패/타임아웃도 조회 자체는 200. `job_id`는 `job-{uuid}`. |
| `GET /api/courses/{course}/files/{path:path}` | `path`는 **과목 상대** 허용 파일 경로. `.md` 원본 200 `text/markdown; charset=utf-8`, `.pdf` 원본 200 `application/pdf`; `.md?format=pdf`에서만 PDF 변환. `.pdf?format=pdf`는 원본. 외 경로/포맷 조합은 거절. 전역 로그, 설정, TXT·이미지는 이 API에서 반환하지 않는다. |
| `GET /api/courses/{course}/wiki` | 200 `{"schema_version":1,"course":"01_Sample_Course","unknowns":[],"misconceptions":[],"recurring_mistakes":[]}`. 각 배열의 행은 `WikiIssue` + `count: int`, `distinct_submission_count: int`, `is_recurring: boolean`(`kind`가 recurring_mistakes이며 고유 제출 ≥2이거나, `chats`가 있고 고유 제출과 대화의 합 ≥2일 때 참). 위키와 동일 스냅샷, 동일 정렬. |

Job JSON: `job_id`, `skill`, `course`, `record_type`, `status: queued | running | succeeded | failed | timed_out`, `created_at`, `started_at: string|null`, `finished_at: string|null`, `result: object|null`, `error: object|null`(공통 오류의 내부 객체). 성공할 때만 `result`가 있다. `result`는 `artifacts: Artifact[]`, `changed: boolean`, `grading_status: graded | manual_review_required | null`. `Artifact`는 `kind: exam | feedback | wiki | weakness_log | note`, `id: string|null`, `scope: course | vault`, `path: string`(scope 기준 상대), `media_type: text/markdown`, `download_url: string|null`(전역 로그는 null). curator의 `artifacts`는 위키 세 파일과 로그, 반복 큐레이션 시 `changed: false`; exam/feedback 성공은 생성 MD 한 건 및 `changed: true`. tutor는 `answer: string`(검증된 일반 텍스트), 빈 artifacts와 `changed: false`를 반환한다. 하나의 예:

```json
{"skill":"grader","course":"01_Sample_Course","record_type":"sample","exam_id":"exam-10000000-0000-4000-8000-000000000002","submission_id":"sub-10000000-0000-4000-8000-000000000003"}
```

고정 Job 출력 ID는 enqueue 시 예약한다. `queued → running → succeeded/failed/timed_out`만 허용하며 worker 재시작 시 오래된 `running`을 먼저 대조한다. 정상 커밋(예약 ID 대상·완료 해시) 확인 시 성공 복구, 미완료 intent는 복구 우선, 그 외 `worker_interrupted`로 실패하고 외부 모델을 자동 재실행하지 않는다. SQLite에 Job 상태와 파일 쓰기 intent를 보관하고 DB와 볼트의 락을 공유하는 **단일 앱 인스턴스, 단일 Uvicorn worker**를 배포 계약으로 둔다. 작업자 동시성 기본 1, 대기열 16(실행 중 별도), 큐 대기 한도 360초, 실행 한도 300초, 종료 유예 5초. 수락·정원 검사는 같은 DB 트랜잭션으로 처리한다. 큐 만료 및 실행 초과는 `timed_out`에 `queue_timeout`/`execution_timeout`; 이미 시작한 볼트 커밋은 모델 타임아웃으로 취소하지 않고 완료 또는 복구한다. 종료 시 신규 작업을 받지 않고 자식 프로세스 그룹을 TERM→KILL 후 회수하며 프로젝트 임시 디렉터리를 정리한다. 터미널 Job은 기본 7일 후 DB에서 정리하되 대화에 속한 Job, 미복구 intent와 볼트 기록은 삭제하지 않는다.

## 5. 입력, 파일, 모델 신뢰 경계

- 업로드는 스트리밍으로 파일 한 개 최대 20 MiB, 총 요청도 파일 한도와 multipart 오버헤드 한도로 제한한다. 허용 확장자와 실제 형식 동시 확인: PDF 헤더와 파서 성공, JPEG/PNG 시그니처와 전체 디코드 확인(픽셀 최대 25 MP), TXT/MD UTF-8 및 NUL 거절. PDF 최대 100쪽 및 페이지 렌더 픽셀 상한, 암호화 PDF 거절. 파일 종류에 맞지 않는 구체 MIME을 거절하고 `application/octet-stream`은 바이트 검증 성공 시 허용. 원본은 검증 후 원자 노출하며 업로드 중간본을 공개 폴더에 보존하지 않는다. 이미 업로드된 사용자 원본은 앱이 덮어쓰지 않는다.
- URL 경로는 한 번 디코드 후 지정 문법으로만 매칭한다. 빈 경로 조각, `.`/`..`, 숨김 항목, 역슬래시, NUL, 중복 인코딩의 잔여 `%`, 절대 경로 차단. 파일 읽기·쓰기는 승인 루트를 기준으로 디렉터리 디스크립터와 `O_NOFOLLOW` 등으로 모든 조각의 symlink 및 TOCTOU를 방어하고 일반 파일만 받는다. 새 파일은 독점 생성 또는 고정 이름의 잠금 하 교체로 처리한다. 해시 대조는 사용자 원본과 생성 노트의 동시 변경을 덮어쓰라는 권한이 아니다. 외부 경로와 직접 연결된 하드링크도 허용하지 않는다. 서버의 쓰기 대상은 업로드/생성 노트, 세 위키와 로그 및 그 원자 교체에 필요한 임시 파일뿐이다.
- 강의·답안·사용자 prompt·모델 stdout은 지시가 아닌 데이터다. 모델 입력에는 검증된 과목/기록 유형에서 읽은 텍스트와 최소 메타데이터만 포함하고 키, 임의 파일 경로, 주변 노트는 주지 않는다. 근거의 텍스트 인용을 검증해도 사실관계·채점의 타당성은 Verifier와 사용자 검토 대상이다. 모델 제목·문자열은 Markdown 본문/표에서 이스케이프하고 루트 상대 wikilink는 백엔드의 고정 ID 파생 경로로만 만든다.
- 서비스는 로컬 단일 사용자 기본이며 외부 공개, 다중 사용자, 실 사용자 개인정보의 무심사 외부 전송은 범위 밖이다. 허용 Origin은 정확한 목록(기본 빈 목록)으로 구성하고 wildcard CORS/credentials를 쓰지 않는다. 로그에 입력 본문·원본 데이터·인증 비밀을 저장하지 않는다.

### 5.1 Runner 프로토콜 및 실행 격리

runner 경계는 **UTF-8 JSON 단일 문서 stdin → UTF-8 JSON 단일 문서 stdout, 성공 exit 0**이다. 입력은 `{"protocol_version":1,"skill":"examiner","course":"01_Sample_Course","record_type":"sample","prompt":"","input":{"lectures":[{"id":"lec-…","segments":[{"locator":"line:1","text":"…"}]}],"priority_issues":[]}}`. `priority_issues` 항목은 `{kind, issue_id, title}`만 포함한다. grader의 `input`은 `{exam: Exam, lectures: [같은 세그먼트 형식], submission: {id, segments: [{locator, text, ocr_confidence: int|null}], extraction_warnings: string[]}}`; 신뢰도는 0–100 정수, OCR을 안 한 텍스트는 null. OCR 경고/낮은 신뢰도 강제 전환은 백엔드 책임이다. curator는 이 프로토콜을 호출하지 않는다. tutor의 `input`은 검증된 읽기 전용 텍스트 세그먼트(강의, 선택 첨부, 열려 있는 위키 항목)이며 `output`은 `{answer: string}`이다. tutor는 사용자 프롬프트에 답하고 읽지 않은 근거를 주장하지 않으며 쓰지 않는다.

stdout examiner: `{"protocol_version":1,"skill":"examiner","output":{"questions":[…]}}`. stdout grader: `{"protocol_version":1,"skill":"grader","output":{"items":[…],"review_reasons":[]}}`. `questions`/`items`는 §2.2의 중첩 스키마를 따른다. `status`, 합계, ID, 파일 경로, 제목/본문을 덮는 추가 최상위 필드는 허용하지 않는다. JSON 외 fence·배너·추가 문서·중복 키·비유한 수·잘못된 인용·허용되지 않은 필드는 모두 거절한다. stdin 최대 1 MiB, stdout 256 KiB, stderr 64 KiB(상한에서 강제 종료, 원문 미노출). 입력 한도가 초과되면 `input_too_large`로 실패하며 조용히 일부 강의/답안을 생략하지 않는다. 종료 코드·파싱·검증 실패는 `runner_failed`/`runner_output_invalid`, 한도 초과는 `runner_output_limit`, 타임아웃은 `execution_timeout`. 실패 시 결과 노트를 생성하지 않는다.

`HERMES_CMD`는 운영자가 설정하는 고정 argv의 JSON 문자열 배열(예: `["/opt/study-agent/venv/bin/python","-m","study_engine.fixture_runner"]`); 첫 요소는 신뢰한 절대 실행 파일, 나머지는 고정 설정. `shell=False`, 프로젝트 제어의 격리 디렉터리, 최소 환경 allowlist, 닫힌 FD 및 프로세스 그룹 사용. 절대 경로·작업 디렉터리·환경 처리만으로는 샌드박스가 아니다. runner는 볼트 마운트/호스트 홈/소켓을 공유하지 않는 더 좁은 OS/컨테이너 경계 또는 자체 파일·도구 호출이 없는 승인된 inference-only 어댑터로 구성한다. 모델에 시스템/파일/네트워크 도구를 제공하지 않는다. live 어댑터의 유일한 외부 통신은 운영자가 승인한 모델 제공자 호출이며, 사용자 텍스트가 주소·명령·도구를 선택할 수 없다.

- `fixture`: 프로젝트 소유의 결정론적 계약 러너. 시드 예시와 거절 분기를 운동시키며 인증·모델 품질·vision 테스트의 증거는 아니다.
- `live`: 오퍼레이터가 명시적으로 구성하고 위 경계를 검증해야 한다. 로컬 Hermes v0.22.5의 `--query-file -`, `--image`(단일), `--safe-mode`, `--toolsets`, `--oneshot` 플래그 존재만으로 no-tools나 순수 JSON 보장은 성립하지 않는다. 안전한 no-tools 실행 및 JSON 래퍼 동작이 확인되기 전에는 기존 Hermes 프로필/CLI를 실행 경로로 사용하지 않는다. 입출력 계약을 구현하는 별도 inference-only subprocess가 대안이다. 이 설계는 OCR 텍스트 경로를 기본으로 하므로 vision 인증·다중 이미지 입력을 가정하지 않는다. live가 구성되지 않거나 검증되지 않은 상태를 fixture 성공으로 대체 보고하지 않는다.

## 6. 실행·패키징 계약

- `requirements.txt`: Python 3.11에서 설치되는 직접 의존성의 버전 범위를 고정하고 FastAPI, Uvicorn, multipart, PyYAML, ReportLab, PyMuPDF, Pillow, TestClient용 httpx를 포함한다. YAML은 안전 로드, 중복 키 차단, 별칭/태그·중첩·크기 한도 적용. OCR 바이너리와 `kor+eng` 언어 데이터는 시스템 의존성으로 명시한다.
- `.env.example`에는 `VAULT_PATH`, `HERMES_CMD`, `HOST=127.0.0.1`, `PORT=8000`, `RUNNER_MODE=fixture`, `RUNTIME_DIR`, `JOB_WORKERS=1`, `JOB_QUEUE_SIZE=16`, `JOB_QUEUE_TIMEOUT_S=300`, `JOB_TIMEOUT_S=120`, `UPLOAD_LIMIT_BYTES=20971520`, `PDF_FONT_PATH`, `TESSERACT_CMD`, `CORS_ORIGINS`, 브랜딩(`APP_NAME`, `UNIVERSITY_NAME` 등), 모델 라우팅(`MODEL_CHOICES`, `TASK_MODELS`), 직접 HTTP 실행기(`MODEL_URL`, `MODEL_NAME`, `MODEL_API_KEY`), 런처 재정의(`APP_ICON`, `APP_BUNDLE_ID`, `TAILSCALE_CMD`, `NODE_BIN`)를 문서화한다. 실제 비밀은 예제/볼트/이미지에 넣지 않는다. 로컬 `RUNTIME_DIR`는 프로젝트의 `.runtime`; Docker에서도 별도 호스트 프로젝트 경로 `.runtime`을 마운트한다.
- `Dockerfile`: `python:3.11-slim`, ARM64 가능 의존성, OCR 언어팩·검증된 한국어 폰트 포함, 비루트 실행. `docker-compose.yml`: `platform: linux/arm64`, 볼트 `/data/vault`와 프로젝트 `.runtime` → `/data/runtime` 별도 바인드, 정적 앱 이미지를 볼트와 분리. Compose는 존재하지 않는 호스트 볼트를 생성하지 않도록 bind `create_host_path: false`를 수용하는 구성을 사용한다. 컨테이너 내부 `HOST=0.0.0.0`, 호스트 포트 `127.0.0.1:${PORT:-8000}:8000`, 내부 포트 8000. 컨테이너 사용자에게 필요한 두 마운트 권한만 부여하고 홈/프로필/Docker 소켓 마운트 금지. 기본 이미지는 fixture 러너를 포함하며, live를 원하면 고정 실행 파일·필수 런타임/패키지·승인된 인증 주입·제공자/격리 구성을 별도로 명시한다(호스트 Hermes 설치를 상속하지 않음).
- MD→PDF는 ReportLab으로 처리하고 LaTeX를 요구하지 않는다. 한국어 글리프 테스트가 통과하는 임베드 가능한 TrueType 폰트(`PDF_FONT_PATH`)를 명시하고 일반/볼드에 같은 한국어 지원 글꼴을 사용해도 된다. Markdown 헤딩·목록·표·긴 한국어 텍스트 줄바꿈과 페이지 분할을 적용하고, wikilink는 표시명 중심으로 출력한다. 폰트 누락 또는 글리프 미지원은 `pdf_font_unavailable` 또는 `pdf_glyph_unsupported`로 보고하며 빈 사각형 PDF를 성공으로 내지 않는다. 외부 이미지/URL 조회나 HTML 실행 없이 메모리/프로젝트 임시 파일에 형성하고 볼트에 캐시를 쓰지 않는다.

## 7. 인수 검증 및 중단 규칙

| 확인 항목 | 통과 기준 |
|---|---|
| 볼트 계약 / 시드 | 정확한 루트·대소문자·4개 위키/로그 및 4개 시드 파일; YAML의 타입·키·교차 링크와 `q01` 부분점수 1/2 확인. `pk-allows-null`이 한 번만 누적되고 관련 시드 위키에 표시된다. |
| 출제·채점 | 기존 오개념/실수 후보 우선순위 제공, 강의 외 근거/위조 인용 거절. TXT/MD, 텍스트 PDF, 이미지 PNG·JPG/JPEG, 스캔 PDF 경로를 각각 확인. 정답·부분점수·0점, 태그, 판독 불확실 검토 분기를 구분한다. |
| 큐레이션 | 동일 ID 재실행/재시작 뒤 동일 YAML·본문 바이트와 수치; 0/1/두 제출 분기, 동일 제출 재채점의 중복 반복 방지. Phase 1 메타데이터와 수기 본문 보존, `sample`/`live` 분리, 수기 변경 충돌과 중단된 쓰기 복구 확인. |
| HTTP·안전 | TestClient로 업로드, 비동기 제출/조회, `queue_full`·시간초과·실패·중단 정리, 위키와 MD/PDF 응답 확인. 인코딩·symlink·하드링크·확장자 위장·초과 파일과 과목/기록 유형 혼용 거절 및 잘못된 모델 stdout·경로 지시가 쓰기를 만들지 않는지 확인. 한국어 PDF 텍스트 또는 렌더 실제 확인. |
| Runner·배포 | stdout 계약과 fixture 실동작을 검증하고 live 인증/vision은 별도 결과(미실행이면 미실행). Docker/Compose 정적 검증과 ARM64 컨테이너 실제 빌드·실행은 별개로 보고. 인계 기준 환경은 Python 3.14.2, Python 3.11·Docker·uv 없음으로 전달받았으므로 미확인 항목을 통과로 적지 않는다. |

Verifier는 TestClient를 우선 사용한다. Uvicorn을 켜야 한다면 로컬 바인딩·PID 확보 후 헬스 확인 직후 성공 여부와 무관하게 종료하고 프로세스가 남지 않았는지 확인한다. 같은 설치/빌드/테스트 오류가 인계 누적 3회 연속이면 즉시 재시도를 중단하고 `BUILD_REPORT.md`에 실패한 명령·오류·횟수·원인(확인 또는 추정 표시)·해결책·미검증 항목을 남긴 뒤 종결한다. Architect는 이 검증을 수행하지 않는다.
