"""Application factory: builds and configures the Flask app."""
from flask import Flask, jsonify
from flask_cors import CORS

from .config import Config
from .extensions import db, migrate


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    migrate.init_app(app, db)

    # Only our own frontend is allowed to call this API.
    CORS(app, origins=[app.config["FRONTEND_ORIGIN"]], supports_credentials=True)

    # Importing models here lets migrations (Alembic) discover all tables.
    from . import models  # noqa: F401

    from .api import (auth, documents, health, mastery, notifications, quizzes,
                      recommendations, reviews, topics, tutor)
    for module in (health, auth, topics, reviews, notifications, mastery,
                   recommendations, documents, tutor, quizzes):
        app.register_blueprint(module.bp)

    from .services.llm_service import LLMError

    @app.errorhandler(LLMError)
    def ai_problem(e):
        # AI problems are shown to the user as a friendly message, never as a crash
        return jsonify(error=e.message), e.status

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error="That file is too large (maximum 10 MB)."), 413

    # Consistent JSON errors (the frontend always receives JSON, never HTML)
    @app.errorhandler(404)
    def not_found(_e):
        return jsonify(error="Not found"), 404

    @app.errorhandler(405)
    def method_not_allowed(_e):
        return jsonify(error="Method not allowed"), 405

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify(error="Internal server error"), 500

    return app
