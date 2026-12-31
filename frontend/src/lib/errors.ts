import { ApiError } from '../api';

export interface ErrorInfo {
  status: number | null;
  code: string;
  message: string;
}

// Korean guidance per error code (API_SPEC.md 오류 / 작업 예외).
const MESSAGES: Record<string, string> = {
  interview_busy: '이전 질문을 처리 중입니다. 잠시 후 이어 하기로 다시 열어 주세요.',
  interview_changed: '다른 화면에서 대화나 자료가 바뀌었습니다. 이어 하기로 다시 열어 주세요.',
  interview_ended: '이미 끝난 인터뷰입니다.',
  interview_not_found: '저장된 인터뷰를 찾지 못했습니다.',
  invalid_request: '요청 형식이 올바르지 않습니다.',
  invalid_path: '파일 경로가 올바르지 않습니다.',
  course_not_found: '과목을 찾을 수 없습니다.',
  course_exists: '같은 ID의 과목이 이미 있습니다. 다른 과목 ID를 입력해 주세요.',
  exam_guide_invalid: '서버에 저장된 출제·채점 가이드(exam_guide.md)를 읽을 수 없습니다. 파일 인코딩(UTF-8)과 크기를 확인해 주세요.',
  file_not_found: '파일을 찾을 수 없습니다.',
  chat_not_found: '대화를 찾을 수 없습니다. 이미 삭제됐을 수 있습니다.',
  planner_schema_conflict: '플래너 파일(planner.md) 맨 위의 형식이 예상과 달라 열 수 없습니다. 옵시디언에서 고친 내용을 확인해 주세요.',
  planner_week_not_found: '플래너에 없는 주차입니다. 화면을 새로 고쳐 주세요.',
  issue_not_found: '약점 항목을 찾을 수 없습니다. 화면을 새로 고쳐 주세요.',
  job_not_found: '작업을 찾을 수 없습니다. 보존 기간(7일)이 지났을 수 있습니다.',
  wiki_schema_conflict:
    '위키 파일 형식이 예상과 달라 갱신을 중단했습니다. 수기로 작성된 내용과 위키 파일을 확인해 주세요.',
  curation_conflict: '위키가 다른 작업과 충돌했습니다. 잠시 후 다시 시도해 주세요.',
  invalid_avatar: '사진을 읽을 수 없습니다. PNG, JPEG, WebP 형식의 정상적인 이미지(2,500만 화소 이하)를 선택해 주세요.',
  avatar_too_large: '프로필 사진은 2 MB 이하로 선택해 주세요.',
  upload_too_large: '파일이 너무 큽니다. 한 파일은 최대 20 MiB까지 업로드할 수 있습니다.',
  unsupported_media: '지원하지 않는 파일 형식입니다. PDF, JPG, PNG, TXT, MD만 가능합니다.',
  content_mismatch: '파일 내용이 확장자와 일치하지 않습니다.',
  validation_error: '입력값이 유효하지 않습니다.',
  pdf_glyph_unsupported: 'PDF로 변환할 수 없는 글자가 포함되어 있습니다.',
  pdf_render_failed: 'PDF 변환에 실패했습니다.',
  pdf_page_limit: 'PDF는 100쪽을 넘을 수 없습니다.',
  queue_full: '작업 대기열이 가득 찼습니다. 잠시 후 다시 시도해 주세요.',
  service_unavailable: '서비스를 일시적으로 사용할 수 없습니다.',
  wiki_recovery_conflict: '위키 복구 중 충돌이 발생했습니다. 운영자 확인이 필요합니다.',
  pdf_font_unavailable: 'PDF 글꼴을 찾을 수 없습니다. 서버 설정을 확인해 주세요.',
  network_error: '백엔드에 연결할 수 없습니다. 서버 실행 여부와 CORS 설정(CORS_ORIGINS)을 확인해 주세요.',
  queue_timeout: '대기 시간이 초과되어 작업이 시작되지 않았습니다.',
  execution_timeout: '작업 실행 시간이 초과되었습니다.',
  worker_interrupted: '작업이 중단되었습니다.',
  runner_failed: '출제·채점 실행기가 실패했습니다.',
  runner_output_invalid: '실행기 결과가 형식에 맞지 않아 저장하지 않았습니다.',
  runner_output_limit: '실행기 결과가 허용 크기를 넘었습니다.',
  input_too_large: '입력 자료가 너무 큽니다.',
  lecture_unreadable: '강의 자료를 읽을 수 없습니다.',
  attachment_unreadable: '첨부 자료를 읽을 수 없습니다.',
  unknown_model: '알 수 없는 모델입니다.',
  model_unavailable: '선택한 모델을 지금 쓸 수 없습니다 (크레딧/할당량 부족).',
  vault_invalid: '볼트 경로를 쓸 수 없습니다. 존재하는 폴더의 절대 경로인지, 쓰기 권한이 있는지 확인해 주세요.',
  vault_not_initialized: '볼트가 아직 초기화되지 않았습니다. 먼저 Wiki 구조 초기화를 눌러 주세요.',
  settings_busy: '실행 중인 작업이 있어 지금은 설정을 바꿀 수 없습니다. 작업이 끝난 뒤 다시 저장해 주세요.',
  not_configured: 'AI 연결 설정이 비어 있습니다. API 키나 모델 이름 등 필요한 값을 입력해 주세요.',
  feedback_not_final: '검토가 끝나지 않은 피드백은 위키에 반영되지 않습니다.',
};

export function messageFor(code: string, fallback?: string): string {
  return MESSAGES[code] ?? fallback ?? '알 수 없는 오류가 발생했습니다.';
}

export function toErrorInfo(e: unknown): ErrorInfo {
  if (e instanceof ApiError) {
    return { status: e.status || null, code: e.code, message: messageFor(e.code, e.message) };
  }
  if (e instanceof Error) {
    return { status: null, code: 'client_error', message: e.message };
  }
  return { status: null, code: 'unknown', message: '알 수 없는 오류가 발생했습니다.' };
}

export function jobErrorInfo(err: { code: string; message?: string }): ErrorInfo {
  return { status: null, code: err.code, message: messageFor(err.code, err.message) };
}
