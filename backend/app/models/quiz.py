from ..extensions import db
from .base import iso, new_id, utc_now

DT = db.DateTime(timezone=True)


def _fk(table, nullable=False, ondelete="CASCADE"):
    return db.Column(db.String(32), db.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=True)


class Quiz(db.Model):
    __tablename__ = "quizzes"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics", nullable=True, ondelete="SET NULL")
    document_id = _fk("documents", nullable=True, ondelete="SET NULL")
    title = db.Column(db.String(200), nullable=False)
    objective = db.Column(db.String(300))
    difficulty = db.Column(db.String(10), nullable=False, default="medium")  # starting difficulty
    quiz_type = db.Column(db.String(10), nullable=False, default="mcq")
    length = db.Column(db.Integer, nullable=False, default=5)
    feedback_mode = db.Column(db.String(10), nullable=False, default="immediate")  # immediate | end
    created_at = db.Column(DT, nullable=False, default=utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "topic_id": self.topic_id,
            "document_id": self.document_id,
            "objective": self.objective,
            "difficulty": self.difficulty,
            "length": self.length,
            "feedback_mode": self.feedback_mode,
            "created_at": iso(self.created_at),
        }


class QuizQuestion(db.Model):
    """The pool holds questions of every difficulty; the adaptive engine picks from it."""

    __tablename__ = "quiz_questions"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    quiz_id = _fk("quizzes")
    position = db.Column(db.Integer, nullable=False)
    question = db.Column(db.Text, nullable=False)
    choices = db.Column(db.JSON, nullable=False)
    answer = db.Column(db.Text, nullable=False)          # never sent before the learner answers
    explanation = db.Column(db.Text, nullable=False, default="")
    difficulty = db.Column(db.String(10), nullable=False, default="medium")
    concept = db.Column(db.String(80), nullable=False, default="General")
    source = db.Column(db.JSON)                          # {"document_id","filename","page"} or null


class QuizAttempt(db.Model):
    __tablename__ = "quiz_attempts"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    quiz_id = _fk("quizzes")
    user_id = _fk("users")
    status = db.Column(db.String(12), nullable=False, default="active")  # active | completed
    started_at = db.Column(DT, nullable=False, default=utc_now)
    completed_at = db.Column(DT)
    score = db.Column(db.Float)                  # accuracy 0..100
    current_difficulty = db.Column(db.String(10), nullable=False, default="medium")
    current_question_id = db.Column(db.String(32))  # the one question we are waiting an answer for
    total = db.Column(db.Integer, nullable=False, default=5)


class QuizResponse(db.Model):
    __tablename__ = "quiz_responses"
    __table_args__ = (db.UniqueConstraint("attempt_id", "question_id", name="uq_attempt_question"),)

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    attempt_id = _fk("quiz_attempts")
    question_id = _fk("quiz_questions")
    user_id = _fk("users")
    submitted_answer = db.Column(db.Text, nullable=False)
    correct = db.Column(db.Boolean, nullable=False)
    difficulty = db.Column(db.String(10), nullable=False)
    concept = db.Column(db.String(80), nullable=False, default="General")
    response_time_ms = db.Column(db.Integer)
    created_at = db.Column(DT, nullable=False, default=utc_now)
