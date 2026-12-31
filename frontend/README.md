# Study Agent OS · LLM Wiki · 학습 대시보드 (frontend)

React + Vite + Tailwind 대시보드. 백엔드 HTTP 계약은 [../API_SPEC.md](../API_SPEC.md)를 따른다.

## 실행

평소에는 앱(`APP_NAME`) 또는 `scripts/launcher.sh start|stop|restart|status|url`로 백엔드와 함께 띄운다.

- 백엔드는 `127.0.0.1:8000`에만 열린다(`.env`의 `HOST`).
- Vite는 이 Mac의 Tailscale 주소(예: `http://<tailscale-ip>:5173`)에만 열린다. Tailscale이 꺼져 있으면 `127.0.0.1:5173`에 연다. 공용 와이파이의 다른 기기는 접속할 수 없다. 주소는 `scripts/launcher.sh url`로 확인한다.
- Tailscale을 나중에 켜거나 주소가 바뀌면 `launcher.sh start`가 이를 알아채고 새 주소로 다시 띄운다.

직접 실행할 때:

```sh
cd frontend
npm install
npm run dev -- --host 127.0.0.1   # http://127.0.0.1:5173
npm run build                     # 타입 검사 + 프로덕션 빌드
```

## API 호출과 보안

브라우저는 자기 주소(`/api`, `/health`)로 호출하고, Vite 프록시가 `127.0.0.1:8000`으로 넘긴다. 그래서 아이패드에서도 CORS 설정 없이 동작한다. `VITE_API_BASE_URL`을 지정하면 그 주소를 대신 쓴다(보통은 비워 둔다).

프록시는 브라우저의 Host를 그대로 넘긴다. 백엔드는 IP·`localhost`·`*.ts.net`이 아닌 Host를 거부하고, 쓰기 요청의 `Origin`이 Host 또는 `CORS_ORIGINS`와 다르면 403 `forbidden_origin`으로 막는다. 그래서 프록시 설정을 문자열 형식(`changeOrigin: true`)으로 되돌리면 아이패드의 쓰기가 막힌다. 자세한 내용은 [API_SPEC](../API_SPEC.md) 첫 부분.

PDF 다운로드(`?format=pdf`)는 서버에 한국어 글꼴이 설정되어 있어야 한다(`PDF_FONT_PATH`). 없으면 `503 pdf_font_unavailable`이 화면에 표시된다.

## 화면

- **약점 위키**: `open`/`resolved` 전환, 오개념·반복 오답·미이해 요약, 목록의 `count`, `distinct_submission_count`, `is_recurring` 배지. `record_type`별로 필터한다.
- **학습**: 오른쪽 대화 목록에서 새 대화를 열거나 이전 대화를 이어 간다. 대화는 서버에 저장되고, 열어 둔 대화만 `localStorage`에 기억한다. 대화를 열면 마지막 요청에 쓴 자료가 다시 선택된다.
- **자료 추가**: 팝업에서 강의/제출을 구분해 파일을 올리고(드래그 앤 드롭 또는 선택) 요청에 쓸 자료를 고른다. 확장자에 맞는 MIME(`application/pdf`, `image/jpeg`, `image/png`, `text/plain`, `text/markdown`)으로 전송한다.
- **진행 중인 작업**: 열린 대화를 0.9초 간격으로 다시 읽는다. 시험지 화면용 작업은 `Location` 헤더로 폴링하며 `localStorage`에 남는다.
- **시험 출제**: 시험지 Markdown 미리보기, `?format=pdf` 다운로드. 채점 결과는 피드백 파일의 frontmatter를 파싱해 문항별 배점, 답안 인용, 강의 근거, 오개념 태그, `manual_review_required` 배지와 검토 사유를 표시한다.

## 오류 표시

응답의 `error.code`를 한국어 안내와 함께 보여준다. 예: `409 wiki_schema_conflict`, `422 pdf_page_limit`, `429 queue_full`, 작업 실패 코드(`queue_timeout`, `lecture_unreadable` 등). 백엔드에 연결할 수 없으면 `network_error`로 표시한다.

## 주의

- 튜터 답변은 평문으로 표시한다. 시험지·피드백 Markdown은 원시 HTML을 렌더링하지 않는다(`react-markdown` 기본 동작).
- `[[위키링크]]`는 볼트 경로라 열 수 없으므로 표시 텍스트만 보여준다.
- 이 대시보드는 인증이 없다. Tailscale 밖으로 공개하지 않는다.
