from datetime import datetime, timezone

from jobradar.text import contains_term, fold, parse_age_days, strip_html

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def test_fold_removes_accents_and_case():
    assert fold("Automatización de PRUEBAS") == "automatizacion de pruebas"


def test_contains_term_requires_whole_word():
    assert contains_term(fold("senior qa engineer"), "qa")
    assert not contains_term(fold("aqa department"), "qa")
    assert contains_term(fold("usamos ci/cd y node.js"), "ci/cd")
    assert contains_term(fold("usamos ci/cd y node.js"), "node.js")


def test_strip_html_keeps_text_and_breaks():
    raw = "<p>Hola&nbsp;<b>QA</b></p><ul><li>Python</li><li>SQL</li></ul>"
    text = strip_html(raw)
    assert "<" not in text
    assert "Python" in text and "SQL" in text and "QA" in text


def test_parse_age_iso_and_relative():
    assert round(parse_age_days("2026-11-30T12:00:00Z", NOW)) == 2
    assert parse_age_days("hace 3 días", NOW) == 3
    assert parse_age_days("5 days ago", NOW) == 5
    assert parse_age_days("hace 1 semana", NOW) == 7
    assert round(parse_age_days("12 hours ago", NOW), 1) == 0.5
    assert parse_age_days("hoy", NOW) == 0.0


def test_parse_age_unknown_returns_none():
    assert parse_age_days("", NOW) is None
    assert parse_age_days("cuando sea", NOW) is None


def test_http_errors_include_server_message_and_hide_keys():
    from unittest.mock import MagicMock, patch
    from jobradar import http

    resp = MagicMock(status_code=401, text='{"error": "Invalid API key"}')
    with patch.object(http._session, "get", return_value=resp):
        try:
            http.get_json("https://serpapi.com/search.json?api_key=SECRETO123", retries=0)
        except http.SourceError as exc:
            assert "Invalid API key" in str(exc) and exc.status == 401
            assert "SECRETO123" not in str(exc)
        else:
            raise AssertionError("debía lanzar SourceError")
    assert "SECRETO123" not in http.redact("GET https://x.com/?api_key=SECRETO123&q=a")
