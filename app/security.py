"""Пароли и токены. Только стандартная библиотека Python, чтобы не тянуть лишнего."""
import hashlib
import hmac
import os
import secrets
import time


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, expected = stored.split("$")
        h = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), expected)
    except Exception:
        return False


DUMMY_HASH = hash_password("dummy-password")  # чтобы ответ не выдавал, есть ли такой логин


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class LoginLimiter:
    """Не более 5 неудачных входов на один логин за 5 минут (в памяти, для одного сервера)."""

    def __init__(self, limit: int = 5, window: int = 300):
        self.limit, self.window, self.fails = limit, window, {}

    def _recent(self, key: str) -> list[float]:
        now = time.time()
        self.fails[key] = [t for t in self.fails.get(key, []) if now - t < self.window]
        return self.fails[key]

    def allowed(self, key: str) -> bool:
        return len(self._recent(key)) < self.limit

    def fail(self, key: str) -> None:
        self._recent(key).append(time.time())

    def reset(self, key: str) -> None:
        self.fails.pop(key, None)
