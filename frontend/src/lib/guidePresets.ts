// Starter templates for a course's exam_guide.md. The examiner and grader follow this text.

export type GuidePresetKey = 'mechanics' | 'concept' | 'custom';

export interface GuidePreset {
  key: GuidePresetKey;
  label: string;
  template: string;
}

const MECHANICS = `## 출제 방향
- 문제마다 물리적 가정(질점·강체, 마찰 유무, 정상상태 등)과 경계조건·초기조건을 학생이 직접 명시하게 한다.
- 좌표계와 부호 규약(양의 방향, 모멘트 회전 방향)을 먼저 정의하게 하고, 필요한 경우 자유물체도(FBD)를 그리게 한다.
- 지배방정식(평형식, 운동방정식, 에너지·운동량 보존 등)을 고른 근거를 한 줄로 쓰게 하고, 숫자 대입 전 문자식으로 단계별 유도하게 한다.

## 함정 포인트
- 단위 환산(mm↔m, kN↔N, rpm↔rad/s)과 단위 누락을 점검하는 문항을 1개 이상 넣는다.
- 힘·모멘트·가속도의 방향(부호)을 잘못 잡으면 결과가 달라지는 상황을 포함한다.
- 가정이 깨지는 조건(미끄러짐 발생, 소변형 가정 위배 등)을 판별하게 하는 문항을 둔다.

## 부분점수 기준
- 배점 비율: 가정·FBD·좌표계 20% / 지배방정식 수립 30% / 풀이 과정 30% / 최종 답·단위 20%.
- 앞 단계의 계산 실수를 이후 단계에서 일관되게 이어 풀었으면 이후 단계 점수는 인정한다(같은 오류는 한 번만 감점).
- 단위 누락·오기는 최종 답 배점에서 감점하고, 부호(방향) 오류는 그 오류가 생긴 단계에서 감점한다.
- 최종 답만 있고 유도 과정이 없으면 최종 답 배점만 인정하고 과정 점수는 주지 않는다.`;

const CONCEPT = `## 출제 방향
- 자주 짝지어 나오는 핵심 개념 쌍을 비교·대조하게 하고, 공통점과 차이점을 각각 1가지 이상 쓰게 한다.
- 정의를 그대로 옮겨 쓰는 문항보다 원리와 인과관계(왜 그런가, 그 결과 무엇이 달라지는가)를 서술하게 한다.
- 조건이 주어진 사례를 제시하고 어떤 개념·법칙이 적용되는지, 적용되지 않는다면 그 이유를 판별하게 한다.

## 함정 포인트
- 이름이나 정의가 비슷해 흔히 혼동하는 개념을 사례에 섞어 구분할 수 있는지 확인한다.
- 원인과 결과를 뒤바꾸거나 적용 조건을 빠뜨린 서술을 판별 대상으로 활용한다.

## 채점 기준
- 문항마다 핵심 키워드 2~4개를 미리 정하고 키워드별로 배점한다.
- 키워드가 들어 있어도 의미가 틀리게 쓰였으면 점수를 주지 않는다.
- 분량보다 정확성을 본다. 길게 썼어도 틀린 내용이 섞이면 감점하고, 짧아도 핵심이 정확하면 만점을 준다.
- 비교 문항에서 한쪽 개념만 설명했으면 배점의 절반까지만 인정한다.`;

export const GUIDE_PRESETS: GuidePreset[] = [
  { key: 'mechanics', label: '역학·계산형', template: MECHANICS },
  { key: 'concept', label: '암기·개념형', template: CONCEPT },
  { key: 'custom', label: '직접 입력', template: '' },
];

/** The preset the text came from: an untouched template, otherwise 'custom'. */
export function presetOf(text: string): GuidePresetKey {
  return GUIDE_PRESETS.find((p) => p.template !== '' && p.template === text)?.key ?? 'custom';
}

/** True when replacing the text loses nothing the user wrote. */
export function isReplaceable(text: string): boolean {
  return text.trim() === '' || presetOf(text) !== 'custom';
}
