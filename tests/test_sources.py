from unittest.mock import patch

from jobradar.http import SourceError
from jobradar.sources import build_sources
from jobradar.sources.brave import BraveSource, split_title
from jobradar.sources.google_jobs import GoogleJobsSource
from jobradar.sources.remoteok import RemoteOKSource
from jobradar.sources.remotive import RemotiveSource

CFG = {"search": {"location": "Colombia", "country": "co", "language": "es"},
       "brave": {"sites": ["linkedin.com/jobs"]}}


def test_google_jobs_parsing():
    payload = {"jobs_results": [{
        "title": "QA Automation", "company_name": "Acme", "location": "Bogotá",
        "via": "vía LinkedIn", "description": "Python",
        "job_highlights": [{"items": ["Selenium", "Jira"]}],
        "detected_extensions": {"posted_at": "hace 2 días", "salary": "5M COP"},
        "apply_options": [{"link": "https://linkedin.com/jobs/view/1"}],
    }]}
    with patch.dict("os.environ", {"SERPAPI_KEY": "k"}), \
         patch("jobradar.http.get_json", return_value=payload) as get:
        jobs = GoogleJobsSource().search("qa", CFG)
    assert get.call_args.kwargs["params"]["engine"] == "google_jobs"
    job = jobs[0]
    assert (job.company, job.via, job.posted, job.salary) == ("Acme", "LinkedIn", "hace 2 días", "5M COP")
    assert "Selenium" in job.description and job.url.startswith("https://linkedin.com")


def test_split_title_variants():
    assert split_title("QA Engineer - Acme | LinkedIn") == ("QA Engineer", "Acme")
    assert split_title("Acme hiring QA Engineer in Bogotá, Colombia") == ("QA Engineer", "Acme")
    assert split_title("Analista QA at Bancolombia") == ("Analista QA", "Bancolombia")
    # Una ciudad no es una empresa: mejor vacío que inventado.
    assert split_title("Empleos de QA en Colombia - Computrabajo") == ("Empleos de QA en Colombia", "")
    assert split_title("Analista QA en Bogotá") == ("Analista QA en Bogotá", "")


def test_brave_builds_site_query_and_parses():
    payload = {"web": {"results": [{
        "title": "QA Engineer - Acme | LinkedIn", "url": "https://co.linkedin.com/jobs/view/9",
        "description": "Busca <strong>QA</strong> con Python", "page_age": "2026-11-28T00:00:00"}]}}
    with patch.dict("os.environ", {"BRAVE_API_KEY": "k"}), \
         patch("jobradar.http.get_json", return_value=payload) as get:
        jobs = BraveSource().search("qa automation", CFG)
    assert "site:linkedin.com/jobs" in get.call_args.kwargs["params"]["q"]
    assert jobs[0].company == "Acme" and "<strong>" not in jobs[0].description


def test_brave_retries_without_country_on_422():
    calls = []

    def fake(url, params=None, headers=None, **kw):
        calls.append(dict(params))
        if "country" in params:
            raise SourceError("bad country", status=422)
        return {"web": {"results": []}}

    with patch.dict("os.environ", {"BRAVE_API_KEY": "k"}), patch("jobradar.http.get_json", side_effect=fake):
        assert BraveSource().search("qa", CFG) == []
    assert len(calls) == 2 and "country" not in calls[1]


def test_remotive_parsing_strips_html():
    payload = {"jobs": [{"title": "QA", "company_name": "Acme", "url": "https://remotive.com/1",
                         "candidate_required_location": "Worldwide", "description": "<p>Python</p>",
                         "publication_date": "2026-11-25T10:00:00", "salary": "$50k"}]}
    with patch("jobradar.http.get_json", return_value=payload):
        job = RemotiveSource().search("", CFG)[0]
    assert job.description == "Python" and job.location == "Worldwide"


def test_remoteok_skips_legal_notice():
    payload = [{"legal": "aviso"},
               {"position": "QA Tester", "company": "Foo", "url": "https://remoteok.com/1",
                "tags": ["qa", "python"], "salary_min": 40000, "salary_max": 60000, "date": "2026-11-20T00:00:00+00:00"}]
    with patch("jobradar.http.get_json", return_value=payload):
        jobs = RemoteOKSource().search("", CFG)
    assert len(jobs) == 1 and "40,000" in jobs[0].salary and "python" in jobs[0].description


def test_build_sources_skips_missing_keys():
    with patch.dict("os.environ", {}, clear=True):
        active, warnings = build_sources(["google_jobs", "remotive", "nope"])
    assert [s.name for s in active] == ["remotive"]
    assert len(warnings) == 2


def test_google_jobs_no_results_is_not_a_failure():
    payload = {"error": "Google hasn't returned any results for this query."}
    with patch.dict("os.environ", {"SERPAPI_KEY": "k"}), patch("jobradar.http.get_json", return_value=payload):
        assert GoogleJobsSource().search("qa", CFG) == []


def test_google_jobs_surfaces_real_api_errors():
    payload = {"error": "Invalid API key. Your API key should be here: https://serpapi.com/manage-api-key"}
    with patch.dict("os.environ", {"SERPAPI_KEY": "k"}), patch("jobradar.http.get_json", return_value=payload):
        try:
            GoogleJobsSource().search("qa", CFG)
        except SourceError as exc:
            assert "Invalid API key" in str(exc)
        else:
            raise AssertionError("debía lanzar SourceError")


def test_jooble_posts_body_and_keeps_origin_portal():
    from jobradar.sources.jooble import JoobleSource

    payload = {"jobs": [{
        "title": "<b>QA</b> Automation", "company": "Acme", "location": "Bogotá",
        "snippet": "Python y <b>Selenium</b>", "link": "https://jooble.org/desc/123",
        "source": "jobleads.com", "updated": "2026-12-01T00:00:00", "salary": ""}]}
    cfg = {"search": {"location": "Colombia"}, "jooble": {"locations": ["Colombia", "Remote"]}}
    with patch.dict("os.environ", {"JOOBLE_API_KEY": "abc-123"}), \
         patch("jobradar.http.post_json", return_value=payload) as post:
        jobs = JoobleSource().search("qa", cfg)
    assert post.call_count == 2                      # una llamada por ubicación
    assert post.call_args.args[0] == "https://jooble.org/api/abc-123"
    assert post.call_args.args[1]["keywords"] == "qa"
    assert post.call_args.kwargs["secrets"] == ("abc-123",)
    assert jobs[0].title == "QA Automation" and jobs[0].via == "jobleads.com"
    assert "<b>" not in jobs[0].description


def test_himalayas_parsing_worldwide_and_epoch_date():
    from jobradar.sources.himalayas import HimalayasSource

    payload = {"jobs": [
        {"title": "QA Engineer", "companyName": "Acme", "locationRestrictions": [],
         "applicationLink": "https://himalayas.app/jobs/qa-1", "pubDate": 1764547200,
         "minSalary": 40000, "maxSalary": 60000, "currency": "USD",
         "description": "<p>Python</p>"},
        {"title": "SDET", "companyName": "Beta", "locationRestrictions": ["Colombia", "Mexico"],
         "guid": "https://himalayas.app/jobs/sdet-2", "excerpt": "Selenium"},
    ]}
    with patch("jobradar.http.get_json", return_value=payload) as get:
        jobs = HimalayasSource().search("qa", {"himalayas": {"country": "CO"}})
    assert get.call_args.kwargs["params"] == {"q": "qa", "sort": "recent", "country": "CO"}
    assert jobs[0].location == "Worldwide" and jobs[0].posted.startswith("2025-12-01")
    assert jobs[0].salary == "USD 40,000–60,000" and jobs[0].description == "Python"
    assert jobs[1].location == "Colombia, Mexico" and jobs[1].url.endswith("sdet-2")


def test_source_uses_its_own_queries_when_configured():
    cfg = {"search": {"queries": ["analista de pruebas"]},
           "himalayas": {"queries": ["QA engineer", "SDET"]}}
    from jobradar.sources.himalayas import HimalayasSource
    assert HimalayasSource().queries_for(cfg) == ["QA engineer", "SDET"]
    assert RemotiveSource().queries_for(cfg) == [""]            # feed fijo
    assert BraveSource().queries_for(cfg) == ["analista de pruebas"]  # cae a la general


def _gj_item(options, via="vía JobLeads"):
    return {"title": "QA", "company_name": "Acme", "location": "Bogotá", "via": via,
            "apply_options": [{"title": t, "link": l} for t, l in options]}


def test_google_jobs_prefers_free_apply_option_over_paywalled_one():
    item = _gj_item([("JobLeads", "https://www.jobleads.com/co/job/qa-1"),
                     ("Indeed", "https://co.indeed.com/viewjob?jk=abc")])
    job = GoogleJobsSource._to_job(item, {})
    assert job.url == "https://co.indeed.com/viewjob?jk=abc"
    assert job.via == "co.indeed.com"           # ya no figura como JobLeads
    from jobradar.trust import is_blocked
    assert is_blocked(job) is None


def test_google_jobs_keeps_blocked_link_when_it_is_the_only_option():
    from jobradar.trust import is_blocked

    job = GoogleJobsSource._to_job(_gj_item([("JobLeads", "https://www.jobleads.com/co/job/qa-1")]), {})
    assert is_blocked(job) == "jobleads.com"     # se ocultará más adelante


def test_google_jobs_respects_user_blocked_domains():
    item = _gj_item([("Otro", "https://pago.example.com/1"), ("LinkedIn", "https://linkedin.com/jobs/view/2")],
                    via="vía Otro")
    job = GoogleJobsSource._to_job(item, {"blocked_domains": ["pago.example.com"]})
    assert job.url == "https://linkedin.com/jobs/view/2"


def test_brave_invalid_token_is_fatal_and_not_retried():
    body = 'HTTP 422: {"error":{"code":"SUBSCRIPTION_TOKEN_INVALID"}}'
    calls = []

    def fake(url, params=None, headers=None, **kw):
        calls.append(1)
        raise SourceError(body, status=422)

    with patch.dict("os.environ", {"BRAVE_API_KEY": "mala"}), patch("jobradar.http.get_json", side_effect=fake):
        try:
            BraveSource().search("qa", CFG)
        except SourceError as exc:
            assert exc.fatal and "BRAVE_API_KEY" in str(exc)
        else:
            raise AssertionError("debía lanzar SourceError")
    assert len(calls) == 1        # antes se hacía una segunda llamada inútil sin país
