from pathlib import Path

import yaml

from jobradar.models import Job
from jobradar.scoring import score_job

CONFIG_PATH = Path(__file__).parent / "fixtures" / "config.test.yaml"

with open(CONFIG_PATH, encoding="utf-8") as fh:
    PROFILE = yaml.safe_load(fh)["profile"]


def make(title, desc="", loc="Colombia"):
    return Job(title, "Acme", loc, "https://x.com/1", "test", description=desc)


def test_ideal_job_scores_high():
    job = score_job(make("QA Automation Engineer",
                         "Python, Selenium, pytest, Jira, Xray, Postman, SQL, Scrum"), PROFILE)
    assert job.match_score >= 90
    assert {"python", "selenium", "xray"} <= set(job.matched_skills)


def test_unrelated_job_scores_low():
    job = score_job(make("Vendedor de software", "ventas, comisiones"), PROFILE)
    assert job.match_score < 40
    assert "Área ajena a QA" in job.match_notes


def test_senior_and_years_penalty():
    base = score_job(make("QA Engineer", "Python Selenium 2 years of experience"), PROFILE).match_score
    senior = score_job(make("Senior QA Engineer", "Python Selenium 10+ years of experience"), PROFILE)
    assert senior.match_score < base - 25
    assert any("10+" in n for n in senior.match_notes)


def test_location_out_of_reach_is_penalized():
    ok = score_job(make("QA Engineer", "python", "Worldwide"), PROFILE).match_score
    bad = score_job(make("QA Engineer", "python", "United States only"), PROFILE).match_score
    assert bad < ok - 30


def test_score_is_clamped():
    job = score_job(make("Vendedor", "", "Mars"), PROFILE)
    assert 0 <= job.match_score <= 100


def test_required_years_only_counts_experience_requirements():
    from jobradar.scoring import required_years
    from jobradar.text import fold

    assert required_years(fold("Requisitos: 3+ years of professional experience")) == [3]
    assert required_years(fold("Con 4 años de experiencia en QA")) == [4]
    assert required_years(fold("Experiencia mínima de 2 años en pruebas")) == [2]
    assert required_years(fold("Experience: 5+ years in test automation")) == [5]
    # Cifras de la empresa o sin la palabra experiencia no son requisitos:
    assert required_years(fold("We are a company with over 15 years of experience helping clients")) == []
    assert required_years(fold("Somos líderes hace 20 años en el mercado")) == []
    assert required_years(fold("Contrato de 2 años")) == []


def test_company_age_does_not_penalize_the_offer():
    job = score_job(make("SDET Junior", "Python Selenium. BairesDev has 15+ years of experience in staffing"), PROFILE)
    assert not any("años de experiencia" in n for n in job.match_notes)
