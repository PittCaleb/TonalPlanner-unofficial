import pytest
from fastapi.testclient import TestClient

from tonalweb import __version__
from tonalweb.app import create_app
from tonalweb.feedback import Feedback, clean_message, main
from tonalweb.usage import UsageLog

from test_app import SECRET, fake_tonal, sign_in  # noqa: F401  (fixtures and helpers)

GOOD = {"kind": "bug", "headline": " Chart is\tblank ", "details": "Line one\r\nLine two\x1b[2J", "page": "/library", "email": ""}


@pytest.fixture
def site(usage_database, fake_tonal):  # noqa: F811
    return TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(usage_database)),
                      follow_redirects=False)


def send(site, headers=None, **changes):
    return site.post("/api/feedback", json={**GOOD, **changes}, headers=headers)


def test_messages_are_tidied():
    message = clean_message(GOOD)
    assert message.headline == "Chart is blank" and message.details == "Line one\nLine two [2J"
    for bad in ({"kind": "spam"}, {"kind": []}, {"headline": " "}, {"details": ""}, {"headline": "x" * 121},
                {"details": "x" * 5001}, {"email": "nope"}, {"headline": 5}):
        with pytest.raises(ValueError):
            clean_message({**GOOD, **bad})


def test_a_message_is_saved_signed_out_or_in(site, usage_database):
    assert send(site).json() == {"sent": True}
    sign_in(site)
    assert send(site, kind="contact", email="fan@example.org").status_code == 200
    newest, first = Feedback(usage_database).newest()
    assert (first["kind"], first["headline"], first["page"], first["email"]) == ("bug", "Chart is blank", "/library", "")
    assert first["version"] == __version__ and first["sent_at"].endswith("+00:00")
    assert newest["email"] == "fan@example.org" and "me@example.com" not in repr(newest)   # not tied to the account


def test_bad_foreign_and_spam_messages_are_not_saved(site, usage_database):
    assert send(site, headline="").json()["message"] == "Please add a headline."
    assert send(site, headers={"Origin": "https://evil.example"}).status_code == 403
    assert site.post("/api/feedback", data=GOOD).status_code == 415
    assert site.post("/api/feedback", json=[]).status_code == 400
    assert send(site, website="http://spam.example").status_code == 200
    assert Feedback(usage_database).newest() == []


def test_too_many_messages_are_refused(site):
    assert [send(site).status_code for _ in range(6)] == [200] * 5 + [429]


def test_the_page_fills_in_where_you_came_from(site):
    page = site.get("/feedback?from=/library").text
    assert 'value="http://testserver/library"' in page and f"version {__version__}" in page
    for label in ("Feature request", "Bug report", "Contact"):
        assert f">{label}</option>" in page
    for other in ("//evil.example", "https://evil.example", "/feedback"):
        assert 'id="fb-page" class="wide" type="text" maxlength="500" autocomplete="off" value=""' in \
            site.get("/feedback", params={"from": other}).text
    assert "<script>x" not in site.get("/feedback", params={"from": '/"><script>x'}).text
    sign_in(site)
    assert 'href="/feedback?from=/dashboard"' in site.get("/dashboard").text


def test_without_a_database_the_page_gives_the_email(fake_tonal):  # noqa: F811
    site = TestClient(create_app(secret_key=SECRET, client_id="cid"))
    page = site.get("/feedback").text
    assert "feedback-form" not in page and "mailto:" in page and send(site).status_code == 503


def test_the_command_lists_and_deletes(tmp_path, capsys):
    path = str(tmp_path / "usage.sqlite3")
    Feedback(UsageLog(path).database).save(clean_message({**GOOD, "email": "a@b.co"}))
    main(["--file", path])
    out = capsys.readouterr().out
    assert "#1  Bug report" in out and "Email: a@b.co" in out and "    Line two" in out
    main(["--file", path, "--delete", "1"])
    main(["--file", path])
    assert "No messages yet." in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--file", path, "--delete", "1"])
