import copy
import tempfile
from pathlib import Path

import yaml

from jobradar.cli import main
from jobradar.focus import (assign_focus, build_focuses, cv_hints, focus_queries, select_focus)
from jobradar.models import Job
from jobradar.pipeline import analyze
from jobradar.report import write_reports
from jobradar.sources.brave import BraveSource
from jobradar.sources.himalayas import HimalayasSource

FIXTURES = Path(__file__).parent / "fixtures"
TIERS_PATH = FIXTURES / "config.tiers.yaml"
with open(TIERS_PATH, encoding="utf-8") as fh:
    TIERS = yaml.safe_load(fh)
with open(FIXTURES / "config.test.yaml", encoding="utf-8") as fh:
    LEGACY = yaml.safe_load(fh)


def job(title, desc="", loc="Colombia", **kw):
    return Job(title, kw.pop("company", "Acme"), loc, kw.pop("url", "https://boards.greenhouse.io/a/1"),
               "test", description=desc, remote=kw.pop("remote", True), **kw)


# ---------- construcción de enfoques ----------
def test_legacy_config_without_focus_still_works_as_one_tier():
    focuses = build_focuses(LEGACY)
    assert len(focuses) == 1 and focuses[0]["tier"] == 1
    assert focuses[0]["profile"] is LEGACY["profile"]
    assert focuses[0]["min_match"] == LEGACY["output"]["min_match"]


def test_focuses_follow_list_order_and_merge_shared_profile():
    qa, backend, android = build_focuses(TIERS)
    assert [f["tier"] for f in (qa, backend, android)] == [1, 2, 3]
    assert [f["id"] for f in (qa, backend, android)] == ["qa", "backend", "android"]
    assert android["cv"] == "CV_Android"
    # el inglés es compartido; los cargos y habilidades son propios de cada enfoque
    assert backend["profile"]["english_level"] == "A2"
    assert "node.js" in backend["profile"]["skills"] and "kotlin" not in backend["profile"]["skills"]
    # las palabras que descartan se SUMAN a las globales
    neg = android["profile"]["negative_keywords"]
    assert "ventas" in neg and "ios" in neg and "ios" not in qa["profile"]["negative_keywords"]


def test_focus_can_override_shared_settings():
    cfg = copy.deepcopy(TIERS)
    cfg["focus"][1]["remote_only"] = False
    qa, backend, _ = build_focuses(cfg)
    assert qa["profile"]["remote_only"] is True and backend["profile"]["remote_only"] is False


def test_select_focus_keeps_tier_numbers_and_rejects_unknown_ids():
    only_android = select_focus(TIERS, ["android"])
    focuses = build_focuses(only_android)
    assert [(f["id"], f["tier"]) for f in focuses] == [("android", 3)]
    assert len(build_focuses(TIERS)) == 3            # el original no se modifica
    try:
        select_focus(TIERS, ["devops"])
    except ValueError as exc:
        assert "devops" in str(exc) and "qa" in str(exc)
    else:
        raise AssertionError("debía rechazar un enfoque desconocido")


# ---------- consultas ----------
def test_queries_come_from_every_active_focus_in_tier_order():
    qs = focus_queries(TIERS)
    assert qs[0] == "QA automation" and "desarrollador backend Node.js" in qs and "desarrollador Android Kotlin" in qs
    assert qs.index("QA automation") < qs.index("desarrollador backend Node.js") < qs.index("desarrollador Android Kotlin")
    assert focus_queries(select_focus(TIERS, ["qa"])) == ["QA automation", "analista de pruebas", "QA junior remoto"]


def test_english_only_sources_use_queries_en_and_others_use_queries():
    assert "Node.js backend developer" in HimalayasSource().queries_for(TIERS)
    assert "Node.js backend developer" not in BraveSource().queries_for(TIERS)
    assert "desarrollador Android Kotlin" in BraveSource().queries_for(TIERS)


def test_source_specific_queries_still_override_focus_queries():
    cfg = {**TIERS, "himalayas": {"queries": ["solo esta"]}}
    assert HimalayasSource().queries_for(cfg) == ["solo esta"]


def test_config_without_focus_falls_back_to_search_queries():
    cfg = {"search": {"queries": ["analista de pruebas"]}}
    assert BraveSource().queries_for(cfg) == ["analista de pruebas"]


# ---------- asignación de ofertas ----------
def test_each_offer_goes_to_the_tier_that_fits_best():
    focuses = build_focuses(TIERS)
    qa = assign_focus(job("QA Automation Engineer", "Python Selenium pytest Jira Postman"), focuses)
    be = assign_focus(job("Desarrollador Backend Node.js", "Node.js Express MySQL MongoDB REST"), focuses)
    an = assign_focus(job("Android Developer Kotlin", "Kotlin Android Studio Jetpack Compose Retrofit"), focuses)
    assert (qa.focus, qa.tier) == ("qa", 1)
    assert (be.focus, be.tier) == ("backend", 2)
    assert (an.focus, an.tier) == ("android", 3) and an.cv == "CV_Android"
    assert an.match_score >= 70 and "kotlin" in an.matched_skills


def test_ties_go_to_the_higher_priority_tier():
    twin = copy.deepcopy(build_focuses(TIERS)[0])
    first = {**twin, "id": "primero", "tier": 1}
    second = {**twin, "id": "segundo", "tier": 2}
    assigned = assign_focus(job("QA Engineer", "Python Selenium"), [second, first])
    assert assigned.focus == "primero"


def test_unrelated_offer_scores_low_everywhere():
    assigned = assign_focus(job("Vendedor de seguros", "ventas y comisiones"), build_focuses(TIERS))
    assert assigned.match_score < 40


def test_negative_keywords_of_a_focus_only_hurt_that_focus():
    focuses = build_focuses(TIERS)
    ios = assign_focus(job("iOS Developer Swift", "Swift Xcode mobile"), focuses)
    assert ios.focus != "android" or ios.match_score < 40


# ---------- ayuda para el CV ----------
def test_cv_hints_highlight_by_weight_and_flag_terms_missing_from_profile():
    qa = build_focuses(TIERS)[0]
    j = job("QA Automation Engineer", "Python, Selenium y Jira. Experiencia con Appium, Docker y Jenkins. pytest")
    assign_focus(j, [qa])
    assert j.highlight[:2] == ["python", "selenium"]            # los de más peso primero
    assert set(j.gaps) == {"appium", "docker", "jenkins"}       # los menciona la oferta y no están en tu perfil
    highlight, gaps = cv_hints(job("QA", "Python y Playwright"), qa)
    assert gaps == []                                           # sin términos ajenos, sin ruido


def test_gaps_never_list_skills_you_already_have():
    backend = build_focuses(TIERS)[1]
    j = job("Backend Node.js", "Node.js con Docker, Redis y GraphQL")
    assign_focus(j, [backend])
    assert "docker" not in j.gaps and {"redis", "graphql"} <= set(j.gaps)   # docker ya está en tus skills


# ---------- pipeline ----------
def _boost(title, desc, company):
    return job(title, desc, company=company, url=f"https://boards.greenhouse.io/{company}/1")


def test_analyze_orders_by_tier_then_rank_and_limits_per_tier():
    jobs = [
        _boost("Android Developer Kotlin", "Kotlin Android Studio Jetpack Compose Retrofit MVVM Firebase", "a1"),
        _boost("QA Automation Engineer", "Python Selenium pytest Jira Postman SQL Scrum", "q1"),
        _boost("QA Engineer", "Python Selenium Jira", "q2"),
        _boost("QA Analyst", "Python Jira", "q3"),
        _boost("Backend Node.js Developer", "Node.js Express MySQL MongoDB REST Git", "b1"),
    ]
    cfg = copy.deepcopy(TIERS)
    cfg["output"]["max_results"] = 2
    accepted, _ = analyze(jobs, cfg, check_urls=False)
    assert [j.tier for j in accepted] == [1, 1, 2, 3]             # nivel 1 primero y máximo 2 por nivel
    assert [j.company for j in accepted if j.tier == 1] == ["q1", "q2"]


def test_hidden_filters_use_the_profile_of_the_assigned_focus():
    onsite_backend = _boost("Backend Node.js Developer", "Node.js Express MySQL MongoDB REST Git. Presencial", "b2")
    onsite_backend.remote = None                                   # que lo deduzca del texto: presencial
    stats = {}
    accepted, _ = analyze([onsite_backend], TIERS, check_urls=False, stats=stats)
    assert accepted == [] and stats == {"hidden_onsite": 1}
    cfg = copy.deepcopy(TIERS)
    cfg["focus"][1]["remote_only"] = False                          # el backend sí acepta presencial
    accepted, _ = analyze([onsite_backend], cfg, check_urls=False)
    assert [j.tier for j in accepted] == [2]


def test_focus_specific_min_match():
    cfg = copy.deepcopy(TIERS)
    cfg["focus"][2]["min_match"] = 99
    android = _boost("Android Developer Kotlin", "Kotlin Android Studio", "a2")
    accepted, _ = analyze([android], cfg, check_urls=False)
    assert accepted == []


# ---------- reporte y CLI ----------
def test_report_groups_offers_by_tier_with_cv_suggestion():
    focuses = build_focuses(TIERS)
    a = assign_focus(_boost("QA Automation Engineer", "Python Selenium Appium", "q1"), focuses)
    b = assign_focus(_boost("Android Developer Kotlin", "Kotlin Android Studio", "a1"), focuses)
    with tempfile.TemporaryDirectory() as tmp:
        paths = write_reports([a, b], [], tmp, "Test")
        html = paths["html"].read_text(encoding="utf-8")
        csv_text = paths["csv"].read_text(encoding="utf-8-sig")
    assert html.index("Nivel 1 · QA y automatización") < html.index("Nivel 3 · Desarrollo Android")
    assert "CV sugerido:</strong> CV_QA" in html and "appium" in html
    header = csv_text.splitlines()[0]
    assert header.startswith("tier,focus,rank") and "cv" in header


def test_report_escapes_focus_text_from_the_config():
    j = Job("QA", "Acme", "", "https://a.com/1", "t", tier=1, focus="x", focus_label="<b>Nivel</b>", cv="<i>CV</i>")
    with tempfile.TemporaryDirectory() as tmp:
        html = write_reports([j], [], tmp, "Test")["html"].read_text(encoding="utf-8")
    assert "<b>Nivel</b>" not in html and "<i>CV</i>" not in html


def test_cli_focus_option_runs_only_that_tier_and_rejects_unknown():
    with tempfile.TemporaryDirectory() as tmp:
        assert main(["run", "--demo", "--out", tmp, "--config", str(TIERS_PATH), "--focus", "android"]) == 0
        html = next(Path(tmp).glob("*.html")).read_text(encoding="utf-8")
        assert "Nivel 3 · Desarrollo Android" in html and "Nivel 1" not in html
        assert main(["run", "--demo", "--out", tmp, "--config", str(TIERS_PATH), "--focus", "devops"]) == 2


def test_cli_debug_flag_lists_ranked_offers_with_tier_remote_and_hidden_marks():
    # Regresión: una edición borró _print_debug y --debug fallaba con NameError sin que ninguna prueba lo notara.
    import contextlib
    import io

    buffer = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(buffer):
        code = main(["run", "--demo", "--debug", "--out", tmp, "--config", str(TIERS_PATH)])
    out = buffer.getvalue()
    assert code == 0
    assert "DEBUG: top" in out
    assert "N3:android" in out and "N1:qa" in out      # nivel y enfoque de cada oferta
    assert "⊘" in out                                  # ofertas ocultas por un filtro del perfil
    assert "remoto" in out
