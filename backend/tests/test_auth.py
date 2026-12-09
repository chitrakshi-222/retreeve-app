GOOD = {"name": "Asha", "email": "Asha@Example.com", "password": "secret123"}


def signup(client, **overrides):
    return client.post("/api/auth/signup", json={**GOOD, **overrides})


def test_signup_success_logs_user_in(client):
    res = signup(client)
    assert res.status_code == 201
    user = res.get_json()["user"]
    assert user["$id"]
    assert user["email"] == "asha@example.com"  # stored in lowercase
    assert "password" not in str(user).lower()  # never returned
    assert client.get("/api/auth/me").status_code == 200


def test_password_is_hashed_in_database(app, client):
    from app.models.user import User

    signup(client)
    user = User.query.filter_by(email="asha@example.com").first()
    assert user.password_hash != "secret123"
    assert user.check_password("secret123")


def test_duplicate_email_rejected_even_with_different_case(client):
    assert signup(client).status_code == 201
    res = signup(client, email="ASHA@example.com")
    assert res.status_code == 409


def test_short_password_rejected(client):
    res = signup(client, password="short")
    assert res.status_code == 400
    assert "Password" in res.get_json()["error"]


def test_invalid_email_rejected(client):
    assert signup(client, email="not-an-email").status_code == 400


def test_missing_name_rejected(client):
    assert signup(client, name="  ").status_code == 400


def test_login_wrong_password(client):
    signup(client)
    client.post("/api/auth/logout")
    res = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong-pass"})
    assert res.status_code == 401
    assert res.get_json()["error"] == "Invalid email or password."


def test_login_unknown_email_same_message(client):
    res = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "whatever1"})
    assert res.status_code == 401
    assert res.get_json()["error"] == "Invalid email or password."


def test_login_success_then_logout(client):
    signup(client)
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    res = client.post("/api/auth/login", json={"email": "ASHA@example.com", "password": "secret123"})
    assert res.status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_me_requires_login(client):
    res = client.get("/api/auth/me")
    assert res.status_code == 401
    assert "error" in res.get_json()


def test_bad_json_body_is_handled(client):
    res = client.post("/api/auth/signup", data="not json", content_type="text/plain")
    assert res.status_code == 400
