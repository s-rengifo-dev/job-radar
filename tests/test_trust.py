from datetime import datetime, timezone

from jobradar.models import Job
from jobradar.trust import assess, verdict

NOW = datetime(2026, 12, 2, tzinfo=timezone.utc)


def make(**kw):
    base = dict(title="QA Engineer", company="Acme", location="Colombia",
                url="https://boards.greenhouse.io/acme/jobs/1", source="test",
                description="Buscamos QA con Python.", posted="hace 2 días")
    base.update(kw)
    return Job(**base)


def test_clean_job_is_fully_trusted():
    job = assess(make(), now=NOW)
    assert job.trust_score == 100 and job.trust_flags == []
    assert verdict(job.trust_score) == "confiable"


def test_scam_phrases_and_contact_are_flagged():
    job = assess(make(description="Gana dinero rápido. Inversión inicial requerida. "
                                  "Escribe a rh.global@gmail.com por WhatsApp"), now=NOW)
    assert job.trust_score < 50
    assert verdict(job.trust_score) == "sospechosa"
    assert any("estafa" in f for f in job.trust_flags)


def test_unrealistic_weekly_usd_salary():
    job = assess(make(description="Pagamos 2000 USD semanales sin experiencia"), now=NOW)
    assert any("semanal" in f.lower() for f in job.trust_flags)


def test_shortener_http_and_risky_tld():
    short = assess(make(url="http://bit.ly/abc"), now=NOW)
    assert any("acortado" in f for f in short.trust_flags)
    assert any("HTTPS" in f for f in short.trust_flags)
    risky = assess(make(url="https://empleos-qa.xyz/1"), now=NOW)
    assert any("riesgo" in f for f in risky.trust_flags)


def test_unknown_domain_small_penalty_only():
    job = assess(make(url="https://careers.acme-corp.com/qa"), now=NOW)
    assert job.trust_score == 90


def test_dead_link_and_missing_company():
    job = assess(make(url_alive=False, company=""), now=NOW)
    assert job.trust_score <= 35


def test_blocked_link_is_not_penalized():
    job = assess(make(url_alive=None), now=NOW)
    assert job.trust_score == 100


def test_stale_posting():
    job = assess(make(posted="2026-09-01T00:00:00Z"), now=NOW)
    assert any("Publicada hace" in f for f in job.trust_flags)


def test_corroboration_bonus_is_capped():
    job = make(url="https://careers.acme-corp.com/qa")
    job.sources_seen = ["brave", "google_jobs"]
    assess(job, now=NOW)
    assert job.trust_score == 100  # 90 + 10
    assert any("2 fuentes" in f for f in job.trust_flags)


def test_custom_extra_phrases():
    job = assess(make(description="oferta con palabra-prohibida"),
                 {"extra_scam_phrases": ["palabra-prohibida"]}, now=NOW)
    assert job.trust_score < 100


def test_paywalled_portals_are_blocked_by_link_or_origin():
    from jobradar.trust import is_blocked

    by_link = make(url="https://www.jobleads.com/job/123")
    by_origin = make(url="https://jooble.org/desc/9", via="JobLeads")   # redirección de Jooble
    by_domain_in_via = make(url="https://jooble.org/desc/9", via="jobleads.io")
    clean = make(url="https://jooble.org/desc/9", via="linkedin.com")
    assert is_blocked(by_link) == "jobleads.com"
    assert is_blocked(by_origin) == "jobleads.com"
    assert is_blocked(by_domain_in_via) == "jobleads.io"
    assert is_blocked(clean) is None


def test_blocked_domains_are_extendable_from_config():
    from jobradar.trust import is_blocked

    job = make(url="https://empleo-de-pago.com/x")
    assert is_blocked(job) is None
    assert is_blocked(job, {"blocked_domains": ["empleo-de-pago.com"]}) == "empleo-de-pago.com"
