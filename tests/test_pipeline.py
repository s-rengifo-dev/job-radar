import json
import tempfile
from pathlib import Path

import yaml

from jobradar.cli import load_demo, main
from jobradar.models import Job
from jobradar.pipeline import analyze, dedupe
from jobradar.report import write_reports
from jobradar.storage import Storage

CONFIG_PATH = Path(__file__).parent / "fixtures" / "config.test.yaml"

with open(CONFIG_PATH, encoding="utf-8") as fh:
    CFG = yaml.safe_load(fh)


def test_dedupe_merges_sources_and_keeps_longest_description():
    a = Job("QA Eng", "Acme", "", "https://a.com/1", "brave", description="corta")
    b = Job("QA Eng", "Acme", "Bogotá", "https://b.com/2", "remotive", description="descripción más larga")
    merged = dedupe([a, b])
    assert len(merged) == 1
    assert merged[0].sources_seen == ["brave", "remotive"]
    assert merged[0].description == "descripción más larga" and merged[0].location == "Bogotá"


def test_demo_end_to_end_filters_scams_and_unrelated():
    accepted, suspicious = analyze(load_demo(), CFG, check_urls=False)
    titles = [j.title for j in accepted]
    assert titles[0].startswith("QA Automation Engineer")
    assert "Vendedor de software" not in titles
    assert not any("WhatsApp" in j.description and j in accepted for j in suspicious)
    assert len(suspicious) == 2
    assert all(j.trust_score < 50 for j in suspicious)
    ranks = [j.rank for j in accepted]
    assert ranks == sorted(ranks, reverse=True)


def test_cli_demo_generates_all_reports():
    with tempfile.TemporaryDirectory() as tmp:
        assert main(["run", "--demo", "--out", tmp, "--config", str(CONFIG_PATH)]) == 0
        files = {p.suffix for p in Path(tmp).iterdir()}
        assert files == {".html", ".csv", ".json"}


def test_html_report_escapes_untrusted_content():
    evil = Job("<script>alert(1)</script>", "Acme", "", "javascript:alert(1)", "test")
    with tempfile.TemporaryDirectory() as tmp:
        paths = write_reports([evil], [], tmp, "Test")
        html = paths["html"].read_text(encoding="utf-8")
        assert "<script>alert(1)" not in html
        assert "javascript:" not in html
        data = json.loads(paths["json"].read_text(encoding="utf-8"))
        assert data["accepted"][0]["title"] == "<script>alert(1)</script>"


def test_storage_only_new():
    db = Storage(":memory:")
    first = Job("QA", "Acme", "", "https://a.com/1", "x")
    db.mark_seen([first])
    again = Job("QA", "ACME", "", "https://other.com/2", "y")
    fresh = Job("QA Lead", "Beta", "", "https://b.com/3", "x")
    assert db.filter_new([again, fresh]) == [fresh]


def test_analyze_drops_offers_from_paywalled_portals():
    good = Job("QA Automation Engineer", "Acme", "Colombia", "https://boards.greenhouse.io/a/1",
               "test", description="Python Selenium Jira")
    paywalled = Job("QA Automation Engineer", "Otra", "Colombia", "https://jooble.org/desc/7",
                    "jooble", via="jobleads.com", description="Python Selenium Jira")
    accepted, suspicious = analyze([good, paywalled], CFG, check_urls=False)
    assert [j.company for j in accepted] == ["Acme"]
    assert suspicious == []          # se ocultan, no se tratan como estafa


def test_drop_blocked_reports_what_it_removed():
    from jobradar.pipeline import drop_blocked

    a = Job("QA", "A", "", "https://www.jobleads.com/1", "x")
    b = Job("QA", "B", "", "https://linkedin.com/jobs/1", "x")
    kept, dropped = drop_blocked([a, b])
    assert kept == [b] and dropped == [a]


def test_collect_stops_querying_a_source_after_a_fatal_error():
    from jobradar.http import SourceError
    from jobradar.pipeline import collect
    from jobradar.sources.base import Source

    class Broken(Source):
        name = "broken"
        calls = 0

        def search(self, query, cfg):
            Broken.calls += 1
            raise SourceError("llave inválida", status=422, fatal=True)

    class Fine(Source):
        name = "fine"

        def search(self, query, cfg):
            return [Job("QA", "Acme", "", "https://a.com/1", "fine")]

    cfg = {"search": {"queries": ["a", "b", "c", "d"]}}
    jobs, errors = collect([Broken(), Fine()], cfg, log=lambda *_: None)
    assert Broken.calls == 1 and len(errors) == 1     # no repite 4 veces el mismo error
    assert len(jobs) == 4                             # y las demás fuentes siguen
