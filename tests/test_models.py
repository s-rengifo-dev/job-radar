from jobradar.models import Job, canonical_url, host_of


def test_canonical_url_strips_tracking_but_keeps_ids():
    a = canonical_url("http://www.Example.com/jobs/1/?utm_source=x&gh_jid=99&ref=abc#frag")
    assert a == "https://example.com/jobs/1?gh_jid=99"


def test_host_of():
    assert host_of("https://www.linkedin.com/jobs/view/1") == "linkedin.com"
    assert host_of("") == ""


def test_dedupe_key_same_job_different_portals():
    a = Job("QA Engineer", "Acme S.A.", "", "https://a.com/1", "brave")
    b = Job("QA  Engineer", "ACME S.A.", "", "https://b.com/9", "remotive")
    assert a.dedupe_key == b.dedupe_key


def test_dedupe_key_falls_back_to_url_without_company():
    job = Job("QA", "", "", "https://a.com/1?utm_medium=x", "brave")
    assert job.dedupe_key == "https://a.com/1"


def test_rank_weights_match_by_trust():
    job = Job("QA", "Acme", "", "https://a.com", "x", match_score=80, trust_score=50)
    assert job.rank == 40.0
    assert job.to_dict()["rank"] == 40.0
