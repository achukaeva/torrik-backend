import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db():
    """Перед каждым тестом база чистая, чтобы тесты не влияли друг на друга."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


def make_player(client, nick="Аня"):
    r = client.post("/players", json={"nickname": nick})
    assert r.status_code == 201
    data = r.json()
    return data, {"Authorization": f"Bearer {data['token']}"}


def test_full_flow():
    with TestClient(app) as c:
        p, h = make_player(c)
        assert p["best_score"] == 0 and p["souvenirs"] == []
        r = c.post("/runs", json={"score": 90, "souvenir_ids": [3, 1]}, headers=h)
        assert r.status_code == 200
        assert r.json()["best_score"] == 90 and r.json()["souvenirs"] == [1, 3]
        # рекорд не уменьшается, сувениры объединяются
        r = c.post("/runs", json={"score": 40, "souvenir_ids": [3, 7]}, headers=h).json()
        assert r["best_score"] == 90 and r["souvenirs"] == [1, 3, 7] and r["runs_count"] == 2


def test_auth_required():
    with TestClient(app) as c:
        assert c.get("/players/me").status_code == 401
        assert c.get("/players/me", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_validation():
    with TestClient(app) as c:
        _, h = make_player(c)
        assert c.post("/runs", json={"score": 500}, headers=h).status_code == 422  # слишком много
        assert c.post("/runs", json={"score": 35}, headers=h).status_code == 422  # не кратно 10
        assert c.post("/runs", json={"score": 10, "souvenir_ids": [99]}, headers=h).status_code == 422
        assert c.post("/players", json={"nickname": "   "}).status_code == 422


def test_leaderboard_order_and_rename():
    with TestClient(app) as c:
        _, h1 = make_player(c, "Первый")
        _, h2 = make_player(c, "Второй")
        make_player(c, "Не играл")
        c.post("/runs", json={"score": 50}, headers=h1)
        c.post("/runs", json={"score": 100, "souvenir_ids": [0]}, headers=h2)
        rows = c.get("/leaderboard").json()
        assert [r["nickname"] for r in rows][:2] == ["Второй", "Первый"]
        assert all(r["nickname"] != "Не играл" for r in rows)
        c.put("/players/me", json={"nickname": "Новое имя"}, headers=h1)
        assert c.get("/players/me", headers=h1).json()["nickname"] == "Новое имя"
        assert c.get("/leaderboard?limit=1").json()[0]["rank"] == 1


def test_register_login_logout():
    with TestClient(app) as c:
        r = c.post("/auth/register", json={"login": "Anna_N", "password": "secret123", "nickname": "Аня"})
        assert r.status_code == 201 and r.json()["login"] == "anna_n" and r.json()["registered"]
        # такой же логин (в другом регистре) занят
        assert c.post("/auth/register", json={"login": "anna_n", "password": "secret123"}).status_code == 409
        # неверный пароль и верный пароль
        assert c.post("/auth/login", json={"login": "anna_n", "password": "wrong-pass"}).status_code == 401
        r = c.post("/auth/login", json={"login": "ANNA_N", "password": "secret123"})
        assert r.status_code == 200
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        assert c.get("/players/me", headers=h).json()["nickname"] == "Аня"
        assert c.post("/auth/logout", headers=h).status_code == 204
        assert c.get("/players/me", headers=h).status_code == 401  # токен больше не действует


def test_guest_keeps_progress_after_register():
    with TestClient(app) as c:
        guest, h = make_player(c, "Гость")
        c.post("/runs", json={"score": 70, "souvenir_ids": [5]}, headers=h)
        r = c.post("/auth/register", json={"login": "guest_user", "password": "password1"}, headers=h)
        assert r.status_code == 201 and r.json()["id"] == guest["id"]
        assert r.json()["best_score"] == 70 and r.json()["souvenirs"] == [5]


def test_register_validation_and_login_limit():
    with TestClient(app) as c:
        assert c.post("/auth/register", json={"login": "ab", "password": "password1"}).status_code == 422
        assert c.post("/auth/register", json={"login": "good_login", "password": "short"}).status_code == 422
        c.post("/auth/register", json={"login": "victim", "password": "password1"})
        codes = [c.post("/auth/login", json={"login": "victim", "password": "bad"}).status_code for _ in range(6)]
        assert codes[:5] == [401] * 5 and codes[5] == 429


def test_demo_page():
    with TestClient(app) as c:
        assert c.get("/").status_code == 200
