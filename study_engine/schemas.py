from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .core import COURSE, UUID


def text(n):
    return Annotated[str, StringConstraints(min_length=1, max_length=n, pattern=r'\S')]

Issue = Annotated[str, StringConstraints(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')]
QuestionID = Annotated[str, StringConstraints(pattern=r'^q(?:0[1-9]|[1-9][0-9])$')]
CriterionID = Annotated[str, StringConstraints(pattern=r'^c(?:0[1-9]|[1-9][0-9])$')]
Locator = Annotated[str, StringConstraints(max_length=24, pattern=r'^(line|page):[1-9][0-9]*$')]
Stamp = Annotated[str, StringConstraints(pattern=r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')]
Record = Literal['sample', 'live']
Priority = Literal['high', 'medium', 'low']
Kind = Literal['unknowns', 'misconceptions', 'recurring_mistakes']
Course = Annotated[str, StringConstraints(pattern=rf'^{COURSE}$')]


def id_type(prefix):
    return Annotated[str, StringConstraints(pattern=rf'^{prefix}-{UUID}$')]


def day(value):
    if not 2000 <= date.fromisoformat(value).year <= 2100:
        raise ValueError('year out of range')
    return value


Day = Annotated[str, StringConstraints(pattern=r'^\d{4}-\d{2}-\d{2}$'), AfterValidator(day)]
Week = Annotated[int, Field(ge=1, le=99)]


def series(t, lo, hi):
    return Annotated[list[t], Field(min_length=lo, max_length=hi)]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Ref(Strict):
    locator: Locator
    quote: text(2000)


class LectureRef(Ref):
    lecture_id: id_type('lec')


class Criterion(Strict):
    id: CriterionID
    answer: text(2000)
    points: Annotated[int, Field(ge=1, le=10)]


class Visualization(Strict):
    language: Literal['python', 'svg']
    code: text(24000)
    alt: text(200)


class Question(Strict):
    id: QuestionID
    prompt: text(2000)
    visualization: Visualization | None = None
    criteria: series(Criterion, 1, 10)
    source_refs: series(LectureRef, 1, 10)
    target_issue_ids: series(Issue, 0, 5)

    @model_validator(mode='before')
    @classmethod
    def one_figure(cls, data):
        # Models at times use the chat answer's list key for a question's single figure.
        if isinstance(data, dict) and 'visualization' not in data and isinstance(figures := data.get('visualizations'), list) and len(figures) < 2:
            data = {k: v for k, v in data.items() if k != 'visualizations'} | dict(visualization=figures[0] if figures else None)
        return data


class ExamOut(Strict):
    questions: series(Question, 1, 20)


class NotesOut(Strict):
    title: text(120)
    markdown: text(30000)
    source_refs: series(LectureRef, 1, 20)


class Recall(Strict):
    """Which planner week a spaced-repetition exam reviews, and how many days after it was studied."""
    week: Week
    stage: Literal[3, 7, 30]
    studied_on: Day


class PlannerWeek(Strict):
    week: Week
    progress: Annotated[str, StringConstraints(max_length=500, pattern=r'^[^\x00-\x1f\x7f]*$')] = ''
    difficulty: Priority | None = None
    studied_on: Day | None = None
    status: Literal['planned', 'in_progress', 'done'] = 'planned'
    # The day the week was marked done or its study date changed. Recalls due before it are not made.
    scheduled_on: Day | None = None

    @model_validator(mode='after')
    def scheduled(self):
        if self.status == 'done' and not (self.studied_on and self.scheduled_on):
            raise ValueError('a finished week needs its dates')
        return self


class Planner(Strict):
    schema_version: Literal[1]
    course: Course
    weeks: Week
    # Only weeks with something in them.
    rows: list[PlannerWeek]

    @model_validator(mode='after')
    def one_row_a_week(self):
        if len({r.week for r in self.rows}) != len(self.rows):
            raise ValueError('duplicate week')
        return self


class Exam(ExamOut):
    schema_version: Literal[1]
    id: id_type('exam')
    course: Course
    record_type: Record
    created_at: Stamp
    lecture_ids: series(id_type('lec'), 1, 10)
    recall: Recall | None = None


class Award(Strict):
    criterion_id: CriterionID
    awarded: Annotated[int, Field(ge=0, le=10)] | None


class Observation(Strict):
    kind: Kind
    issue_id: Issue
    title: text(120)


class FeedbackItem(Strict):
    question_id: QuestionID
    answer_refs: series(Ref, 0, 10)
    awards: series(Award, 1, 10)
    comment: text(2000)
    issues: series(Observation, 0, 10)


class GradeOut(Strict):
    items: series(FeedbackItem, 1, 20)
    review_reasons: series(text(2000), 0, 10)


class Feedback(GradeOut):
    schema_version: Literal[1]
    id: id_type('fb')
    course: Course
    record_type: Record
    created_at: Stamp
    exam_id: id_type('exam')
    submission_id: id_type('sub')
    status: Literal['graded', 'manual_review_required']
    total_awarded: int | None
    total_possible: int
    misconception_tags: list[Issue]


class ChatSighting(Strict):
    """One chat that showed a weakness, in the student's own words. study_engine/memory.py decides what counts."""
    chat_id: id_type('chat')
    signal: Literal['wrong_claim', 'said_confused', 'asked_again']
    quote: text(300)
    observed_at: Stamp


class WikiIssue(Strict):
    issue_id: Issue
    title: text(120)
    record_type: Record
    origin: Literal['phase1', 'curator', 'chat']
    status: Literal['open', 'resolved']
    notes: Annotated[str, StringConstraints(max_length=4000)]
    feedback_ids: list[id_type('fb')]
    chats: list[ChatSighting] = []
    # How much the student wants it reviewed. Only the student changes it.
    priority: Priority = 'medium'


class Wiki(Strict):
    schema_version: Literal[1]
    course: Course
    kind: Kind
    issues: list[WikiIssue]


class Entry(Strict):
    course: Course
    record_type: Record
    kind: Kind
    issue_id: Issue
    feedback_id: id_type('fb')
    question_ids: series(QuestionID, 1, 20)
    observed_at: Stamp


class Log(Strict):
    schema_version: Literal[1]
    entries: list[Entry]


class TutorOut(Strict):
    answer: text(12000)
    visualizations: series(Visualization, 0, 4) = []


class Learned(Strict):
    area: Literal['style', 'known']
    text: text(200)
    quote: text(500)


class Weakness(Strict):
    issue_id: Issue
    title: text(120)
    signal: Literal['wrong_claim', 'said_confused', 'asked_again']
    quotes: series(text(500), 1, 4)
    resolved_quote: text(500) | None = None


class MemoryOut(Strict):
    title: text(80)
    asked: series(text(300), 0, 8)
    understood: series(text(300), 0, 8)
    stuck: series(text(300), 0, 8)
    next_steps: series(text(300), 0, 4)
    add: series(Learned, 0, 6)
    remove: series(int, 0, 20)
    weaknesses: series(Weakness, 0, 6) = []
