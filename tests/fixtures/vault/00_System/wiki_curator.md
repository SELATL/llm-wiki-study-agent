# wiki_curator — 위키 큐레이션

모델 없이 저장된 정식 피드백 ID만 처리한다. `manual_review_required`는 `feedback_not_final`로 누적하지 않는다. 입력의 과목과 기록 유형은 검증하며, `sample`과 `live`는 별도로 집계한다.

1. [[00_System/weakness_log|관측 원장]]은 `(course, record_type, feedback_id, kind, issue_id)` 키로 병합하고, 한 항목의 문제 ID를 정렬·중복 제거한다. 같은 피드백·같은 정규화 관측은 무변경, 이미 처리된 ID의 다른 관측은 `curation_conflict`로 거절한다. 관측 없는 정식 피드백은 빈 병합이다.
2. 위키 키는 `(course, record_type, kind, issue_id)`이며 동일 과목·유형의 같은 ID를 다른 분류에서 재사용하지 않는다. 기존 Phase 1 항목과 `title/origin/status/notes`를 보존하고 `feedback_ids`만 정렬·중복 제거해 반영한다. 건수는 목록 길이에서 계산한다. `resolved` 항목에 같은 키의 새 관측이 병합되면 `status`를 `open`으로 자동 복귀한다. 위키·원장이 참조하는 피드백 파일이 없거나 유효하지 않으면 `wiki_schema_conflict`(409)로 중단한다. 동일 제출의 재채점은 고유 제출 하나이며, 서로 다른 제출 두 개 이상에서 관측된 `recurring_mistakes`만 반복으로 표시한다.
3. 본문은 `<!-- engine:begin -->`과 `<!-- engine:end -->` 사이만 갱신한다. 동일 입력과 수기 내용은 동일 YAML·본문 바이트를 산출해야 한다. 관측 시각은 피드백의 `created_at`만 사용한다. 호환되지 않는 기존 스키마는 `wiki_schema_conflict`로 중단한다.
4. 백엔드는 단일 작성자·전역 잠금과 프로젝트 DB의 쓰기 intent로 위키 세 파일 및 로그를 갱신한다. 복구 중 이전·목표 해시와 모두 다르면 덮어쓰지 않고 `wiki_recovery_conflict`로 중단한다.

샘플 확인: [[01_Sample_Course/05_Wiki/misconceptions|Phase 1 오개념과 단일 관측]].
