from flask import Blueprint, g, jsonify

from ..extensions import db
from ..models.learning import Notification
from ..services.learning_data import ensure_due_notification
from ..utils.permissions import login_required, owned_or_404

bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@bp.get("")
@login_required
def list_notifications():
    ensure_due_notification(g.current_user.id)
    rows = (Notification.query.filter_by(user_id=g.current_user.id)
            .order_by(Notification.created_at.desc()).limit(50).all())
    return jsonify(notifications=[n.to_dict() for n in rows])


@bp.post("/<notification_id>/read")
@login_required
def mark_read(notification_id):
    n = owned_or_404(Notification, notification_id)
    n.is_read = True
    db.session.commit()
    return jsonify(n.to_dict())
