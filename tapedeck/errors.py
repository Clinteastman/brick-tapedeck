"""Turns server errors into short plain messages."""

OFFLINE = -1
TIMEOUT = -2
# numbers from music_assistant_models/errors.py
MEDIA_NOT_FOUND = 2
AUTH_CODES = (20, 21, 23)
NOT_ALLOWED, RATE_LIMITED, STREAM_HELD = 22, 25, 29


class MAError(Exception):
    def __init__(self, code, details=""):
        super().__init__(details or f"error {code}")
        self.code = code
        self.details = details or ""


def is_rate_limit(err):
    if err.code == RATE_LIMITED:
        return True
    text = err.details.lower()
    return any(w in text for w in ("rate limit", "rate-limit", "ratelimit", "too many requests", "429"))


def is_one_stream(err):
    if err.code == STREAM_HELD:
        return True
    text = err.details.lower()
    return "stream" in text and any(w in text for w in ("already", "another", "one at a time", "in use", "elsewhere"))


def friendly(err):
    if err.code == OFFLINE:
        return "Not connected to Music Assistant."
    if err.code == TIMEOUT:
        return "Music Assistant took too long to answer."
    if err.code in AUTH_CODES:
        return "Music Assistant did not accept the token."
    if err.code == NOT_ALLOWED:
        return "This token is not allowed to do that."
    if is_rate_limit(err):
        return "The music service asked us to slow down. Try again in a minute."
    if is_one_stream(err):
        return "Spotify can only play in one place. Stop it on the other speaker first."
    text = err.details.strip()
    return text.splitlines()[0][:120] if text else "That did not work."
