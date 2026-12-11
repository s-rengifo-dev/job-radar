import contextlib
import copy
import io
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from jobradar import http, notify
from jobradar.cli import main
from jobradar.focus import active_today, build_focuses, local_now
from jobradar.http import SourceError
from jobradar.models import Job
from jobradar.pipeline import analyze
from jobradar.sources.base import Source

FIXTURES = Path(__file__).parent / "fixtures"
TIERS_PATH = FIXTURES / "config.tiers.yaml"
with open(TIERS_PATH, encoding="utf-8") as fh:
    TIERS = yaml.safe_load(fh)
with open(FIXTURES / "config.test.yaml", encoding="utf-8") as fh:
    LEGACY = yaml.safe_load(fh)

COL = timezone(timedelta(hours=-5))
# Diciembre de 2026: martes 8, miércoles 9, jueves 10, sábado 12, domingo 13
TUE, WED, THU, SAT, SUN = (datetime(2026, 12, d, 7, 17, tzinfo=COL) for d in (8, 9, 10, 12, 13))


def scheduled_cfg():
    cfg = copy.deepcopy(TIERS)
    cfg["focus"][0]["days"] = ["lun", "mar", "mie", "jue", "vie", "sab"]
    cfg["focus"][1]["days"] = ["mar", "vie"]
    cfg["focus"][2]["days"] = ["mar", "vie"]
    return cfg


def good_job(i=1, title="QA Automation Engineer", **kw):
    return Job(title, f"Empresa {i}", "Colombia", f"https://boards.greenhouse.io/e{i}/jobs/{i}", "test",
               description="Python Selenium pytest Jira Postman SQL Scrum", remote=True, **kw)


def ids(cfg):
    return [f["id"] for f in build_focuses(cfg)]


# ---------- horario por días ----------
def test_each_focus_only_runs_on_its_days():
    cfg = scheduled_cfg()
    assert ids(active_today(cfg, THU)) == ["qa"]
    assert ids(active_today(cfg, TUE)) == ["qa", "backend", "android"]
    assert ids(active_today(cfg, SAT)) == ["qa"]


def test_nothing_is_scheduled_on_sunday_and_the_original_is_untouched():
    cfg = scheduled_cfg()
    cfg["focus"][0]["days"] = ["lun", "mar", "mie", "jue", "vie", "sab"]
    assert build_focuses(active_today(cfg, SUN)) == []
    assert ids(cfg) == ["qa", "backend", "android"]      # active_today trabaja sobre una copia


def test_day_names_accept_accents_and_full_words():
    cfg = copy.deepcopy(TIERS)
    cfg["focus"][0]["days"] = ["Miércoles"]
    assert ids(active_today(cfg, WED))[:1] == ["qa"]
    assert "qa" not in ids(active_today(cfg, THU))


def test_focus_without_days_runs_every_day_and_legacy_config_is_unchanged():
    assert ids(active_today(TIERS, SUN)) == ["qa", "backend", "android"]
    assert len(build_focuses(active_today(LEGACY, SUN))) == 1


def test_local_now_uses_the_configured_utc_offset():
    now = local_now({"schedule": {"utc_offset": -5}})
    assert now.utcoffset() == timedelta(hours=-5)
    assert local_now({}, THU) is THU                     # inyección de la fecha para pruebas


def test_analyze_with_no_active_focus_returns_empty_instead_of_failing():
    cfg = active_today(scheduled_cfg(), SUN)
    assert analyze([good_job()], cfg, check_urls=False) == ([], [])


# ---------- formato del resumen ----------
def digest(jobs, **kw):
    accepted, _ = analyze(jobs, TIERS, check_urls=False)
    return notify.format_digest(accepted, when=THU, **kw)


def test_digest_groups_by_tier_with_medals_and_a_link():
    text = "\n".join(digest([good_job(1), good_job(2, "Android Developer Kotlin")]))
    assert "jueves 10 dic" in text
    assert "🥇 <b>Nivel 1" in text
    assert '<a href="https://boards.greenhouse.io/e1/jobs/1">Ver oferta</a>' in text
    assert "CV: CV_QA" in text


def test_digest_escapes_html_and_refuses_non_http_links():
    evil = good_job(1, "QA <script>alert(1)</script> & Co")
    evil.company, evil.url = "A&B <i>", "javascript:alert(1)"
    text = "\n".join(notify.format_digest([evil], when=THU))
    assert "<script>" not in text and "&lt;script&gt;" in text
    assert "A&amp;B &lt;i&gt;" in text
    assert "javascript:" not in text and "<a href" not in text


def test_digest_limits_offers_per_tier_and_says_how_many_are_left():
    jobs = [good_job(i) for i in range(1, 9)]
    accepted, _ = analyze(jobs, TIERS, check_urls=False)
    text = "\n".join(notify.format_digest(accepted, when=THU, top_per_tier=3))
    assert text.count("Ver oferta") == 3 and "y 5 más" in text


def test_digest_when_empty_respects_notify_empty_but_always_reports_errors():
    assert "no hay ofertas nuevas" in notify.format_digest([], when=THU)[0]
    assert notify.format_digest([], when=THU, notify_empty=False) == []
    with_error = notify.format_digest([], when=THU, notify_empty=False, errors=["google_jobs: llave inválida"])
    assert "llave inválida" in with_error[0]


def test_digest_footer_reports_hidden_and_suspicious_counts():
    text = notify.format_digest([], when=THU, stats={"hidden_onsite": 3, "hidden_english": 1}, suspicious_count=2)[0]
    assert "3 ocultas por no ser remotas" in text and "1 ocultas por exigir más inglés" in text
    assert "2 descartadas por sospechosas" in text


def test_long_digests_are_split_without_cutting_an_offer_in_half():
    jobs = []
    for i in range(40):
        job = good_job(i, "QA Automation Engineer " + "X" * 100)
        job.url = f"https://boards.greenhouse.io/e{i}/jobs/{'9' * 200}"
        jobs.append(job)
    accepted, _ = analyze(jobs, {**TIERS, "output": {**TIERS["output"], "max_results": 100}}, check_urls=False)
    messages = notify.format_digest(accepted, when=THU, top_per_tier=40)
    assert len(messages) > 1
    for message in messages:
        assert len(message) <= 4096
        assert message.count("<a ") == message.count("</a>")          # ningún enlace quedó partido
        assert message.count("<b>") == message.count("</b>")


# ---------- envío ----------
def test_send_message_calls_the_bot_api_with_html_and_no_link_preview():
    with patch("jobradar.http.post_json", return_value={"ok": True}) as post:
        notify.send_message("123:SECRETO", "42", "hola")
    assert post.call_args.args[0] == "https://api.telegram.org/bot123:SECRETO/sendMessage"
    body = post.call_args.args[1]
    assert body["chat_id"] == "42" and body["parse_mode"] == "HTML"
    assert body["link_preview_options"] == {"is_disabled": True}
    assert post.call_args.kwargs["secrets"] == ("123:SECRETO",)


def test_send_message_raises_when_telegram_answers_not_ok():
    with patch("jobradar.http.post_json", return_value={"ok": False, "description": "chat not found"}):
        try:
            notify.send_message("t", "1", "hola")
        except SourceError as exc:
            assert "chat not found" in str(exc)
        else:
            raise AssertionError("debía lanzar SourceError")


def test_the_bot_token_never_appears_in_error_messages():
    response = MagicMock(status_code=401, text='{"ok":false,"description":"Unauthorized 123:SECRETO"}')
    with patch.object(http._session, "post", return_value=response):
        try:
            notify.send_message("123:SECRETO", "1", "hola")
        except SourceError as exc:
            assert "123:SECRETO" not in str(exc) and exc.status == 401
        else:
            raise AssertionError("debía lanzar SourceError")


def test_send_digest_sends_every_message_in_order():
    sent = []
    with patch("jobradar.notify.send_message", side_effect=lambda t, c, text: sent.append(text)):
        notify.send_digest(["uno", "dos", "tres"], "tok", "chat", pause=0)
    assert sent == ["uno", "dos", "tres"]


def test_find_chats_lists_each_chat_once():
    payload = {"ok": True, "result": [
        {"update_id": 1, "message": {"chat": {"id": 555, "type": "private", "first_name": "Sebastián"}}},
        {"update_id": 2, "message": {"chat": {"id": 555, "type": "private", "first_name": "Sebastián"}}},
        {"update_id": 3, "channel_post": {"chat": {"id": 9}}},
    ]}
    with patch("jobradar.http.get_json", return_value=payload) as get:
        chats = notify.find_chats("tok")
    assert chats == [{"id": 555, "type": "private", "name": "Sebastián"}]
    assert get.call_args.args[0].endswith("/getUpdates")


def test_credentials_need_both_values():
    with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "c"}):
        assert notify.credentials() == ("t", "c")
    with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t"}, clear=True):
        assert notify.credentials() is None


# ---------- CLI ----------
def run_cli(argv, env=None, send=None):
    """Ejecuta el CLI sin tocar internet ni tu .env real. Devuelve (código, salida, mensajes)."""
    sent = []
    send = send or (lambda token, chat, text: sent.append(text))
    buffer = io.StringIO()
    with patch("jobradar.cli.load_env"), patch.dict(os.environ, env or {}, clear=True), \
         patch("jobradar.notify.send_message", side_effect=send), contextlib.redirect_stdout(buffer):
        code = main(argv)
    return code, buffer.getvalue(), sent


CREDS = {"TELEGRAM_BOT_TOKEN": "tok", "TELEGRAM_CHAT_ID": "42"}


def test_cli_demo_can_send_the_digest_to_telegram():
    with tempfile.TemporaryDirectory() as tmp:
        code, out, sent = run_cli(["run", "--demo", "--telegram", "--out", tmp, "--config", str(TIERS_PATH)], CREDS)
    assert code == 0 and "mensaje(s) enviado(s) a Telegram" in out
    assert any("Nivel 1" in text for text in sent)


def test_cli_returns_failure_when_telegram_credentials_are_missing():
    with tempfile.TemporaryDirectory() as tmp:
        code, out, sent = run_cli(["run", "--demo", "--telegram", "--out", tmp, "--config", str(TIERS_PATH)])
    assert code == 1 and "faltan TELEGRAM_BOT_TOKEN" in out and sent == []


def test_cli_scheduled_mode_does_nothing_when_no_focus_is_due_today():
    cfg = active_today(scheduled_cfg(), SUN)
    with tempfile.TemporaryDirectory() as tmp, patch("jobradar.cli.active_today", return_value=cfg), \
         patch("jobradar.cli.build_sources", side_effect=AssertionError("no debía buscar")):
        code, out, sent = run_cli(["run", "--scheduled", "--telegram", "--out", tmp, "--config", str(TIERS_PATH)], CREDS)
    assert code == 0 and "no hay enfoques programados" in out and sent == []


class FakeSource(Source):
    name = "fake"
    uses_queries = False

    def search(self, query, cfg):
        return [good_job(1)]


def test_failed_telegram_delivery_keeps_offers_unseen_so_they_are_retried():
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "seen.db")
        cfg = copy.deepcopy(TIERS)
        cfg["sources"], cfg["output"]["db_path"] = ["fake"], db
        cfg_path = Path(tmp) / "cfg.yaml"
        cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
        argv = ["run", "--only-new", "--telegram", "--no-url-check", "--out", tmp, "--config", str(cfg_path)]

        def seen():
            return sqlite3.connect(db).execute("SELECT COUNT(*) FROM seen").fetchone()[0]

        def boom(*_):
            raise SourceError("Telegram caído")

        with patch("jobradar.cli.build_sources", return_value=([FakeSource()], [])):
            code, out, _ = run_cli(argv, CREDS, send=boom)
            assert code == 1 and "Telegram falló" in out and seen() == 0      # nada marcado como visto

            code, out, sent = run_cli(argv, CREDS)                           # el reintento sí entrega
            assert code == 0 and seen() == 1
            assert any("Empresa 1" in text for text in sent)

            code, out, sent = run_cli(argv, CREDS)                           # ya vista: solo avisa que no hay nuevas
            assert code == 0 and any("no hay ofertas nuevas" in text for text in sent)


def test_telegram_command_finds_the_chat_id_and_sends_a_test_message():
    chats = [{"id": 555, "type": "private", "name": "Sebastián"}]
    with patch("jobradar.notify.find_chats", return_value=chats):
        code, out, _ = run_cli(["telegram", "--find-chat"], {"TELEGRAM_BOT_TOKEN": "tok"})
    assert code == 0 and "TELEGRAM_CHAT_ID=555" in out
    code, out, sent = run_cli(["telegram", "--test"], CREDS)
    assert code == 0 and "Mensaje de prueba enviado" in out and "funciona" in sent[0]


def test_telegram_command_explains_what_is_missing():
    code, out, _ = run_cli(["telegram", "--test"])
    assert code == 2 and "TELEGRAM_BOT_TOKEN" in out
    code, out, _ = run_cli(["telegram", "--test"], {"TELEGRAM_BOT_TOKEN": "tok"})
    assert code == 2 and "TELEGRAM_CHAT_ID" in out
    with patch("jobradar.notify.find_chats", return_value=[]):
        code, out, _ = run_cli(["telegram", "--find-chat"], {"TELEGRAM_BOT_TOKEN": "tok"})
    assert code == 1 and "pulsa Start" in out
