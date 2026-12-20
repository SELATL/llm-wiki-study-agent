from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .core import COURSE, UUID


def text(n):
    return Annotated[str, StringConstraints(min_length=1, max_length=n, pattern=r'\S')]

Issue = Annotated[str, StringConstraints(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')]
QuestionID = Annotated[str, StringConstraints(pattern=r'^q(?:0[1-9]|[1-9][0-9])$')]
CriterionID = Annotated[str, StringConstraints(pattern=r'^c(?:0[1-9]|[1-9][0-9])$')]
Locator = Annotated[str, StringConstraints(max_length=24, pattern=r'^(line|page):[1-9][0-9]*$')]
Stamp = Annotated[str, StringConstraints(pattern=r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')]
Record = Literal['sample', 'live']
Kind = Literal['unknowns', 'misconceptions', 'recurring_mistakes']
Course = Annotated[str, StringConstraints(pattern=rf'^{COURSE}$')]


def id_type(prefix):
    return Annotated[str, StringConstraints(pattern=rf'^{prefix}-{UUID}$')]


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


class ExamOut(Strict):
    questions: series(Question, 1, 20)


class NotesOut(Strict):
    title: text(120)
    markdown: text(30000)
    source_refs: series(LectureRef, 1, 20)


class Exam(ExamOut):
    schema_version: Literal[1]
    id: id_type('exam')
    course: Course
    record_type: Record
    created_at: Stamp
    lecture_ids: series(id_type('lec'), 1, 10)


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


class WikiIssue(Strict):
    issue_id: Issue
    title: text(120)
    record_type: Record
    origin: Literal['phase1', 'curator']
    status: Literal['open', 'resolved']
    notes: Annotated[str, StringConstraints(max_length=4000)]
    feedback_ids: list[id_type('fb')]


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
