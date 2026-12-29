import pytest
from fastapi.testclient import TestClient
from pytonal_unofficial import TonalAuthError

from tonalweb import app as app_module
from tonalweb import config as config_module
from tonalweb.app import create_app
from tonalweb.config import CHECK_SECONDS, Config, read_all, save
from tonalweb.line import HOLD_SECONDS, KEEP_SECONDS, SEEN_SECONDS, NewUserLine
from tonalweb.usage import UsageLog

from test_app import PASSWORD, SECRET, fake_tonal  # noqa: F401  (a fixture)


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def line(clock):
    return NewUserLine(clock)


def test_nobody_waits_until_the_limit_then_they_wait_in_order(line):
    assert [line.ask(who, 2).let_in for who in "ab"] == [True, True]
    c, d = line.ask("c", 2), line.ask("d", 2)
    assert (c.let_in, c.ahead, d.let_in, d.ahead) == (False, 0, False, 1)
    with line.loading("a"):
        assert not line.check(c.ticket, 2).let_in
    assert line.check(d.ticket, 2).ahead == 1          # a spot opened, but c is first
    assert line.check(c.ticket, 2).let_in
    assert line.check(d.ticket, 2).ahead == 0


def test_an_unused_spot_frees_itself_but_one_that_is_loading_does_not(line, clock):
    line.ask("a", 1)
    with line.loading("a"):
        clock.now += HOLD_SECONDS + 1
        waiting = line.ask("b", 1)
        assert not waiting.let_in
    assert line.check(waiting.ticket, 1).let_in
    clock.now += HOLD_SECONDS + 1
    assert line.counts() == {"in": 0, "waiting": 0}


def test_people_who_come_back_count_but_do_not_wait(line):
    with line.loading("returning"):
        assert line.counts()["in"] == 1
        assert not line.ask("new", 1).let_in


def test_two_tabs_loading_count_once_and_until_both_finish(line):
    first = line.loading("a")
    first.__enter__()
    with line.loading("a"):
        assert line.counts()["in"] == 1
    assert line.counts()["in"] == 1
    first.__exit__(None, None, None)
    assert line.counts()["in"] == 0


def test_a_spot_is_given_back_when_a_load_fails(line):
    with pytest.raises(RuntimeError):
        with line.loading("a"):
            raise RuntimeError
    assert line.counts()["in"] == 0


def test_asking_twice_keeps_one_place(line):
    line.ask("a", 1)
    assert line.ask("b", 1).ticket == line.ask("b", 1).ticket
    assert line.counts()["waiting"] == 1


def test_someone_who_stops_checking_is_passed_then_dropped(line, clock):
    line.ask("a", 1)
    line.hold("a", 1000)
    away, here = line.ask("away", 1), line.ask("here", 1)
    clock.now += SEEN_SECONDS + 1
    assert line.check(here.ticket, 1).ahead == 1       # still has their place...
    assert line.check(here.ticket, 2).let_in           # ...but doesn't hold up the person behind
    clock.now += KEEP_SECONDS
    assert line.check(away.ticket, 1) is None


def test_leaving_moves_the_line_up(line):
    line.ask("a", 1)
    b, c = line.ask("b", 1), line.ask("c", 1)
    line.leave(b.ticket)
    line.leave("no such ticket")
    assert line.check(c.ticket, 1).ahead == 0


def test_a_limit_of_0_turns_the_line_off_for_those_waiting_too(line):
    line.ask("a", 1)
    waiting = line.ask("b", 1)
    assert line.check(waiting.ticket, 0).let_in and line.ask("c", 0).let_in


# ---- Settings ----

def test_settings_start_at_their_defaults_and_a_change_is_picked_up(usage_database, clock):
    config = Config(usage_database, clock)
    assert config.number("new_user_line_at") == 20
    assert config.due() and not config.due()
    config.refresh()
    assert read_all(usage_database) == {"new_user_line_at": "20"}
    save(usage_database, "new_user_line_at", 35)
    assert config.number("new_user_line_at") == 20
    clock.now += CHECK_SECONDS
    assert config.due()
    config.refresh()
    assert config.number("new_user_line_at") == 35
    for bad in ("lots", "-3", ""):
        config._values = {"new_user_line_at": bad}
        assert config.number("new_user_line_at") == 20


def test_settings_reject_unknown_names_and_negative_values(usage_database):
    with pytest.raises(ValueError):
        save(usage_database, "nope", 1)
    with pytest.raises(ValueError):
        save(usage_database, "new_user_line_at", -1)


def test_the_last_settings_stay_if_the_table_cannot_be_read(tmp_path, clock):
    (tmp_path / "blocked").write_text("a file where the folder should be")
    config = Config(UsageLog(tmp_path / "blocked" / "usage.sqlite3").database, clock)
    config._values = {"new_user_line_at": "7"}
    config.refresh()
    assert config.number("new_user_line_at") == 7
    assert not Config(None, clock).due()


def test_the_command_shows_and_changes_settings(tmp_path, capsys, monkeypatch):
    file = str(tmp_path / "usage.sqlite3")
    config_module.main(["new_user_line_at", "25", "--file", file])
    config_module.main(["--file", file])
    assert capsys.readouterr().out.count("new_user_line_at = 25") == 2
    with pytest.raises(SystemExit):
        config_module.main(["new_user_line_at", "-1", "--file", file])
    monkeypatch.setenv("TONALWEB_DATA_DIR", "off")
    with pytest.raises(SystemExit):
        config_module.main([])


# ---- The sign-in page ----

@pytest.fixture
def busy(usage_database, monkeypatch):
    """A site where one history is as many as there's room for. .line is its line."""
    made = []
    monkeypatch.setattr(app_module, "NewUserLine", lambda: made.append(NewUserLine()) or made[0])
    save(usage_database, "new_user_line_at", 1)
    site = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=UsageLog(usage_database)),
                      follow_redirects=False)
    site.line = made[0]
    return site


def ask(site, **body):
    return site.post("/api/line", json=body)


def login(site, email):
    return site.post("/login", data={"email": email, "password": PASSWORD})


def test_a_new_person_waits_then_signs_in_and_never_waits_again(busy, fake_tonal):
    assert ask(busy, email="first@example.com").json() == {"go": True}
    waiting = ask(busy, email="second@example.com").json()
    assert waiting["ahead"] == 0
    refused = login(busy, "second@example.com")        # a page that didn't ask can't jump the line
    assert refused.status_code == 503 and "only a few at a time" in refused.text
    assert not fake_tonal.instances                    # and Tonal never hears about it
    assert login(busy, "first@example.com").status_code == 303
    assert busy.line.counts() == {"in": 1, "waiting": 1}
    assert busy.get("/api/movement-history").status_code == 200
    assert busy.line.counts() == {"in": 0, "waiting": 1}
    assert ask(busy, ticket=waiting["ticket"]).json() == {"go": True}
    # The spot is now the second person's, and the first has been here before.
    assert ask(busy, email=" First@Example.com").json() == {"go": True}
    assert login(busy, "first@example.com").status_code == 303
    assert "ticket" in ask(busy, email="third@example.com").json()


def test_a_mistyped_password_keeps_the_spot(busy, fake_tonal):
    ask(busy, email="first@example.com")
    fake_tonal.login_error = TonalAuthError("nope")
    assert login(busy, "first@example.com").status_code == 401
    assert "ticket" in ask(busy, email="second@example.com").json()
    fake_tonal.login_error = None
    assert ask(busy, email="first@example.com").json() == {"go": True}
    assert login(busy, "first@example.com").status_code == 303


def test_a_failed_history_gives_the_spot_back(busy, fake_tonal):
    login(busy, "first@example.com")
    fake_tonal.history_error = app_module.requests.ConnectionError("down")
    assert busy.get("/api/movement-history").status_code == 502
    assert busy.line.counts()["in"] == 0


def test_leaving_a_lost_place_and_nonsense(busy):
    ask(busy, email="first@example.com")
    ticket = ask(busy, email="second@example.com").json()["ticket"]
    assert ask(busy, leave=ticket).json() == {"gone": True}
    assert ask(busy, ticket=ticket).json() == {"gone": True}
    assert ask(busy).status_code == ask(busy, email=" ").status_code == 400
    assert busy.post("/api/line", json=[1]).status_code == 400
    assert busy.post("/api/line", content="{", headers={"content-type": "application/json"}).status_code == 400
    assert busy.post("/api/line", data={"email": "x"}).status_code == 415
    assert busy.post("/api/line", json={"email": "x"}, headers={"origin": "https://evil.example"}).status_code == 403


def test_one_address_cannot_fill_the_line(busy):
    codes = [ask(busy, email=f"{i}@example.com").status_code for i in range(31)]
    assert codes == [200] * 30 + [429]


def test_without_a_database_nobody_waits():
    site = TestClient(create_app(secret_key=SECRET, client_id="cid"), follow_redirects=False)
    assert all(ask(site, email=f"{i}@example.com").json() == {"go": True} for i in range(25))
    assert login(site, "me@example.com").status_code == 303


def test_a_broken_database_lets_people_in(tmp_path):
    (tmp_path / "blocked").write_text("x")
    log = UsageLog(tmp_path / "blocked" / "usage.sqlite3")
    site = TestClient(create_app(secret_key=SECRET, client_id="cid", usage=log), follow_redirects=False)
    assert ask(site, email="me@example.com").json() == {"go": True}
    assert login(site, "me@example.com").status_code == 303
