export type Section = 'planner' | 'wiki' | 'upload' | 'exam';

export const SECTIONS: { key: Section; label: string }[] = [
  { key: 'planner', label: '플래너' },
  { key: 'wiki', label: '약점 위키' },
  { key: 'upload', label: '학습' },
  { key: 'exam', label: '시험지 & 분석' },
];

/** Where the dashboard is: every section belongs to one course. */
export interface Place {
  course: string;
  section: Section;
}
