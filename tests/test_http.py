from unittest.mock import MagicMock, patch

from jobradar import http


def test_post_json_hides_key_placed_in_url_path():
    resp = MagicMock(status_code=403, text="forbidden for key abc-123")
    with patch.object(http._session, "post", return_value=resp) as post:
        try:
            http.post_json("https://jooble.org/api/abc-123", {"keywords": "qa"},
                           retries=0, secrets=("abc-123",))
        except http.SourceError as exc:
            assert "abc-123" not in str(exc)
            assert "HTTP 403" in str(exc) and exc.status == 403
        else:
            raise AssertionError("debía lanzar SourceError")
    assert post.call_args.kwargs["json"] == {"keywords": "qa"}


def test_post_json_returns_parsed_body():
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"jobs": []}
    with patch.object(http._session, "post", return_value=resp):
        assert http.post_json("https://x.com/api/k", {"a": 1}) == {"jobs": []}


def test_client_errors_are_not_retried():
    resp = MagicMock(status_code=401, text="no")
    with patch.object(http._session, "get", return_value=resp) as get:
        try:
            http.get_json("https://x.com", retries=3)
        except http.SourceError:
            pass
    assert get.call_count == 1
