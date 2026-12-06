from pathlib import Path

import yaml

from jobradar.english import posting_language, required_english
from jobradar.models import Job
from jobradar.pipeline import analyze, hidden_reason
from jobradar.remote import detect_remote
from jobradar.scoring import score_job
from jobradar.text import fold

CONFIG_PATH = Path(__file__).parent / "fixtures" / "config.test.yaml"
with open(CONFIG_PATH, encoding="utf-8") as fh:
    CFG = yaml.safe_load(fh)

# Tu perfil: A2, acepta hasta B1 (tolerancia 1), solo remoto.
PROFILE = {**CFG["profile"], "english_level": "A2", "english_tolerance": 1,
           "english_filter": True, "remote_only": True}


def req(text):
    return required_english(Job("QA", "Acme", "", "https://a.com", "t", description=text))


def make(title="QA Automation Engineer", desc="", loc="Colombia", **kw):
    return Job(title, "Acme", loc, "https://boards.greenhouse.io/a/1", "test", description=desc, **kw)


# ---------- detección del nivel de inglés ----------
def test_explicit_cefr_codes_and_ranges():
    assert req("Requisitos: inglés avanzado (C1) para reuniones").level == "c1"
    assert req("English level B2 required").level == "b2"
    assert req("English level B1-B2 required").level == "b1"     # rango: se toma el piso
    assert req("Inglés pre-intermedio (A2/B1)").level == "a2"


def test_level_words_in_spanish_and_english():
    assert req("Se requiere inglés básico para leer documentación").level == "a2"
    assert req("Nivel de inglés intermedio").level == "b1"
    assert req("Nivel de inglés intermedio alto").level == "b2"
    assert req("Fluent English required").level == "c1"
    assert req("Perfil bilingüe").level == "c1"


def test_keyword_closest_to_english_wins():
    assert req("Advanced Excel and basic English").level == "a2"
    assert req("advanced English, basic Excel").level == "c1"


def test_optional_english_is_not_a_requirement():
    r = req("Advanced English is a plus")
    assert r.level is None and r.optional
    assert req("Inglés deseable").level is None


def test_assumptions_are_flagged_as_assumed():
    unspecified = req("Inglés requerido")
    assert unspecified.level == "b1" and unspecified.assumed
    english_text = ("We are looking for a QA engineer to join our team. You will work with the "
                    "developers and we are looking for someone with strong testing skills and "
                    "experience with the tools of the trade in our product")
    assert posting_language(fold(english_text)) == "en"
    r = req(english_text)
    assert r.level == "b2" and r.assumed


def test_spanish_offer_without_mention_has_no_requirement():
    r = req("Buscamos QA con experiencia en Selenium y pytest para nuestro equipo en Bogotá, "
            "con buen ambiente y beneficios de ley para todos los que trabajan en la empresa")
    assert r.level is None and not r.assumed


# ---------- integración con el puntaje ----------
def test_explicit_high_english_is_hidden_not_just_penalized():
    job = score_job(make(desc="Python Selenium. Inglés avanzado (C1) obligatorio", remote=True), PROFILE)
    assert job.english_required == "C1" and job.english_gap == 2 and not job.english_assumed
    assert any("Exige inglés C1" in n for n in job.match_notes)
    assert hidden_reason(job, PROFILE) == "english"


def test_compatible_english_gets_a_small_bonus():
    plain = score_job(make(desc="Python Selenium"), PROFILE).match_score
    basic = score_job(make(desc="Python Selenium. Inglés básico"), PROFILE)
    assert basic.english_gap == 0 and basic.match_score == plain + 8
    b1 = score_job(make(desc="Python Selenium. Inglés intermedio"), PROFILE)   # A2 + 1 nivel
    assert b1.english_gap == 0


def test_assumed_requirements_only_penalize_lightly_and_never_hide():
    english_text = ("We are looking for a QA engineer to join our team. You will work with the "
                    "developers and we are looking for someone with strong testing skills and "
                    "experience with the tools of the trade in our product. Remote work")
    job = score_job(make(desc=english_text), PROFILE)
    assert job.english_assumed and job.english_gap == 1
    reason = hidden_reason(job, {**PROFILE, "remote_only": False})
    assert reason is None


def test_penalty_applies_only_when_filter_is_off():
    desc = "Python Selenium. Inglés avanzado (C1) obligatorio"
    on = score_job(make(desc=desc), PROFILE).match_score
    off = score_job(make(desc=desc), {**PROFILE, "english_filter": False}).match_score
    assert off == on - 50                      # 25 puntos por cada uno de los 2 niveles de más


def test_english_logic_is_off_without_a_configured_level():
    job = score_job(make(desc="Inglés avanzado C1"), CFG["profile"])
    assert job.english_required == "" and job.english_gap == 0


# ---------- detección de remoto ----------
def test_remote_detection_from_text():
    def remote(title="QA", loc="Bogotá", desc=""):
        return detect_remote(Job(title, "X", loc, "https://a.com", "t", description=desc))

    assert remote(desc="Trabajo 100% remoto desde cualquier ciudad")
    assert remote(title="QA Remoto")
    assert not remote(desc="Modalidad híbrida, 3 días en oficina")
    assert not remote(desc="Modalidad presencial en nuestras oficinas")
    assert not remote(desc="El cargo no es remoto")
    assert not remote(desc="Experiencia en Selenium")
    # Arranque de la descripción y ubicación «Worldwide», típicos de ofertas en inglés:
    assert remote(title="QA Engineer - Playwright", loc="Worldwide", desc="Remote QA Engineer. Playwright")
    assert remote(desc="Remote QA Engineer. Playwright y Python")
    assert not remote(desc="Buscamos QA. " + "x " * 80 + "Ofrecemos apoyo si el equipo viaja a una sede remota")


def test_source_declared_remote_flag_wins_over_text():
    assert detect_remote(Job("QA", "X", "Bogotá", "https://a.com", "remotive", remote=True))
    assert not detect_remote(Job("QA", "X", "Remote", "https://a.com", "t", remote=False))


def test_remote_sources_and_google_filter_set_the_flag():
    from jobradar.sources.google_jobs import GoogleJobsSource
    from jobradar.sources.remotive import RemotiveSource

    item = {"title": "QA", "company_name": "A", "apply_options": [{"link": "https://x.com/1"}],
            "detected_extensions": {"work_from_home": True}}
    assert GoogleJobsSource._to_job(item, {}).remote is True
    item["detected_extensions"] = {}
    assert GoogleJobsSource._to_job(item, {}).remote is None
    assert RemotiveSource._to_job({"title": "QA", "url": "https://r.com/1"}).remote is True


# ---------- pipeline ----------
def test_analyze_applies_remote_and_english_filters_and_reports_counts():
    base = "Python Selenium Jira Postman SQL Scrum pytest"
    remote_ok = make(desc=f"{base}. 100% remoto. Inglés básico")
    remote_c1 = make("QA Automation Engineer II", desc=f"{base}. 100% remoto. Inglés avanzado C1")
    onsite = make("QA Automation Engineer III", desc=f"{base}. Modalidad presencial")
    for i, job in enumerate((remote_ok, remote_c1, onsite)):
        job.company = f"Empresa {i}"
    stats = {}
    accepted, _ = analyze([remote_ok, remote_c1, onsite], {**CFG, "profile": PROFILE},
                          check_urls=False, stats=stats)
    assert [j.company for j in accepted] == ["Empresa 0"]
    assert stats == {"hidden_onsite": 1, "hidden_english": 1}


def test_filters_do_nothing_when_not_configured():
    onsite = make(desc="Python Selenium Jira Postman SQL. Modalidad presencial. Inglés avanzado C1")
    accepted, _ = analyze([onsite], CFG, check_urls=False)
    assert len(accepted) == 1
