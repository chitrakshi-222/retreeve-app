from ..extensions import db
from .base import iso, new_id, utc_now

DT = db.DateTime(timezone=True)


def _fk(table, nullable=False, ondelete="CASCADE"):
    return db.Column(db.String(32), db.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=True)


class Topic(db.Model):
    __tablename__ = "topics"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    title = db.Column(db.String(200), nullable=False)
    notes = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="learning")
    important = db.Column(db.Boolean, nullable=False, default=False)
    # spaced repetition (ease_factor is stored x100, like the old database)
    ease_factor = db.Column(db.Integer, nullable=False, default=250)
    repetition_count = db.Column(db.Integer, nullable=False, default=0)
    interval_days = db.Column(db.Integer, nullable=False, default=1)
    last_reviewed_at = db.Column(DT)
    next_review_date = db.Column(DT)
    test_results = db.Column(db.JSON, nullable=False, default=list)
    weak_areas = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(DT, nullable=False, default=utc_now)
    updated_at = db.Column(DT, nullable=False, default=utc_now, onupdate=utc_now)

    def to_dict(self):
        """Same field names the old Appwrite documents had, so the existing UI keeps working."""
        return {
            "$id": self.id,
            "$createdAt": iso(self.created_at),
            "$updatedAt": iso(self.updated_at),
            "user_id": self.user_id,
            "title": self.title,
            "notes": self.notes or "",
            "status": self.status,
            "important": bool(self.important),
            "ease_factor": self.ease_factor,
            "repetition_count": self.repetition_count,
            "interval": self.interval_days,
            "created_at": iso(self.created_at),
            "last_reviewed_at": iso(self.last_reviewed_at),
            "next_review_date": iso(self.next_review_date),
            "test_results": list(self.test_results or []),
            "weak_areas": self.weak_areas or "",
        }


class TopicPrerequisite(db.Model):
    """'topic_id requires prerequisite_id' (a directed edge in the topic graph, set by the learner)."""

    __tablename__ = "topic_prerequisites"
    __table_args__ = (db.UniqueConstraint("topic_id", "prerequisite_id", name="uq_topic_prereq"),)

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics")
    prerequisite_id = _fk("topics")


class ReviewSession(db.Model):
    """One simple AI test taken from the topic page (the original 'test' feature)."""

    __tablename__ = "review_sessions"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics")
    questions = db.Column(db.JSON, nullable=False, default=list)  # includes answers: never sent before submit
    answers = db.Column(db.JSON, nullable=False, default=dict)
    score = db.Column(db.Integer)
    weaknesses = db.Column(db.Text, nullable=False, default="")
    recommended_next_review_at = db.Column(DT)
    status = db.Column(db.String(20), nullable=False, default="pending")
    test_type = db.Column(db.String(20), nullable=False, default="general")
    target_weakness = db.Column(db.String(200))
    points_earned = db.Column(db.Integer, nullable=False, default=0)
    points_claimable = db.Column(db.Integer, nullable=False, default=0)
    points_claimed = db.Column(db.Boolean, nullable=False, default=False)
    points_claimed_at = db.Column(DT)
    model = db.Column(db.String(80))
    created_at = db.Column(DT, nullable=False, default=utc_now)


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    message = db.Column(db.String(500), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    kind = db.Column(db.String(20), nullable=False, default="info")
    created_at = db.Column(DT, nullable=False, default=utc_now)

    def to_dict(self):
        return {
            "$id": self.id,
            "$createdAt": iso(self.created_at),
            "userId": self.user_id,
            "message": self.message,
            "isRead": bool(self.is_read),
        }


class UserProgress(db.Model):
    __tablename__ = "user_progress"

    user_id = db.Column(db.String(32), db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    total_points = db.Column(db.Integer, nullable=False, default=0)


class MasteryEvent(db.Model):
    """One piece of assessment evidence for a topic (a quiz or a test result)."""

    __tablename__ = "mastery_events"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics")
    source = db.Column(db.String(20), nullable=False)  # quiz | test | activity
    score = db.Column(db.Float, nullable=False)        # 0..1 (difficulty-weighted accuracy)
    n_items = db.Column(db.Integer, nullable=False, default=1)
    ref_id = db.Column(db.String(32))                  # quiz attempt id or review session id
    created_at = db.Column(DT, nullable=False, default=utc_now)


class LearningActivity(db.Model):
    """Things the learner did (tutor chats, reviews...). NOT proof of mastery."""

    __tablename__ = "learning_activities"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics", nullable=True, ondelete="SET NULL")
    activity_type = db.Column(db.String(30), nullable=False)
    duration_seconds = db.Column(db.Integer)
    created_at = db.Column(DT, nullable=False, default=utc_now)


class Recommendation(db.Model):
    __tablename__ = "recommendations"
    __table_args__ = (db.UniqueConstraint("user_id", "topic_id", name="uq_recommendation_user_topic"),)

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics")
    score = db.Column(db.Float, nullable=False, default=0)
    reason = db.Column(db.Text, nullable=False, default="")
    components = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(DT, nullable=False, default=utc_now)
    updated_at = db.Column(DT, nullable=False, default=utc_now, onupdate=utc_now)


class RecommendationFeedback(db.Model):
    __tablename__ = "recommendation_feedback"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    topic_id = _fk("topics")
    recommendation_id = _fk("recommendations", nullable=True, ondelete="SET NULL")
    action = db.Column(db.String(20), nullable=False)  # start | saved | not_relevant | completed
    created_at = db.Column(DT, nullable=False, default=utc_now)
