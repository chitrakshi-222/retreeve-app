import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.utils import rate_limit


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        rate_limit.reset_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _signup(app, name, email):
    c = app.test_client()  # every client has its own cookie jar = its own login
    res = c.post("/api/auth/signup", json={"name": name, "email": email, "password": "secret123"})
    assert res.status_code == 201
    return c


@pytest.fixture()
def alice(app):
    return _signup(app, "Alice", "alice@example.com")


@pytest.fixture()
def bob(app):
    return _signup(app, "Bob", "bob@example.com")
