import re
import time

import pytest
import requests
from fastapi.testclient import TestClient
from pytonal_unofficial import TonalApiError, TonalAuthError

import tonalweb.app as app_module
from tonalweb.app import create_app, summarize
from tonalweb.ratelimit import AttemptLimiter
from tonalweb.session import COOKIE_NAME, Session, SessionCodec

SECRET = "test-secret"
PASSWORD = "hunter2-super-secret"


class FakeTonalClient:
    """Stands in for pytonal_unofficial.TonalClient; records how it was used."""

    instances = []
    login_error = None
    stats_error = None
    history_error = None
    summaries_error = None
    feed_error = None
    library_error = None
    library_calls = 0
    library_records = {}
    coaches_error = None
    daily_error = None
    daily_days = None
    score_error = None
    activity_pages = []
    catalog_calls = 0
    benchmark_genders: list = []

    def __init__(self, email=None, password=None, client_id=None, offline_access=True, **_):
        self.email, self.password, self.client_id = email, password, client_id
        self.offline_access = offline_access
        self.id_token = None
        self.user_id = None
        self.token_expires_at = None
        self.closed = False
        FakeTonalClient.instances.append(self)

    @classmethod
    def from_token(cls, id_token, user_id=None, client_id=None, **_):
        client = cls(client_id=client_id, offline_access=False)
        client.id_token, client.user_id = id_token, user_id
        return client

    def login(self):
        if FakeTonalClient.login_error:
            raise FakeTonalClient.login_error
        self.id_token = "id-token-abc"
        self.token_expires_at = time.time() + 3600

    def get_profile(self):
        self.user_id = "user-1"
        return {"id": "user-1", "firstName": "Caleb"}

    def get_statistics(self):
        if FakeTonalClient.stats_error:
            raise FakeTonalClient.stats_error
        return {"workouts": {"total": 1234, "totalDuration": 7200}, "volume": {"total": 987654}}

    def get_current_streak(self):
        return {"currentStreak": 5, "maxStreak": 12}

    def get_daily_metrics(self, days=30):
        FakeTonalClient.daily_days = days
        if FakeTonalClient.daily_error:
            raise FakeTonalClient.daily_error
        from datetime import date as _date
        return [{"date": _date.today().isoformat(), "totalVolume": 9000, "totalWorkouts": 1}]

    calendar = {"dailySchedules": []}
    calendar_calls: list = []

    def get_calendar(self, start, end, **_):
        FakeTonalClient.calendar_calls.append((start, end))
        if isinstance(FakeTonalClient.calendar, Exception):
            raise FakeTonalClient.calendar
        return FakeTonalClient.calendar

    def get_movement_catalog(self):
        FakeTonalClient.catalog_calls += 1
        return [
            {"id": "m-bench", "name": "Bench Press", "bodyRegionDisplay": "Upper", "pushPull": "Push",
             "muscleGroups": ["Chest", "Triceps"], "onMachineInfo": {"armAngle": "Low", "accessory": "Smart Bar"},
             "descriptionHow": "Press the bar up.", "countReps": True, "onMachine": True,
             "offMachineAccessories": ["Bench"]},
            {"id": "m-row", "name": "Bent Over Row", "bodyRegion": "Upper", "pushPull": "Pull", "muscleGroups": ["Lats"]},
        ]

    movements: dict = {}         # movements Tonal has but its list leaves out
    movement_calls: list = []
    movement_error = None

    def get_movement(self, movement_id):
        FakeTonalClient.movement_calls.append(movement_id)
        if FakeTonalClient.movement_error:
            raise FakeTonalClient.movement_error
        if movement_id not in FakeTonalClient.movements:
            raise TonalApiError(404, "GET", "/x", "not found")
        return FakeTonalClient.movements[movement_id]

    def get_workout_summaries(self, offset=0, limit=20):
        if FakeTonalClient.summaries_error:
            raise FakeTonalClient.summaries_error
        return [{"id": "w-1", "name": "Upper Body Burn", "workoutType": "Strength", "targetArea": "Upper"}][offset:]

    def get_activities(self, offset=0, limit=100):
        return self.get_all_activities()

    def get_all_activities(self):
        if FakeTonalClient.feed_error:
            raise FakeTonalClient.feed_error
        return [{"activityId": "w-1", "workoutPreview": {
            "workoutTitle": "W01 (W1D1)", "programName": "The Blueprint", "coachName": "Coach Kim",
            "isGuidedWorkout": True}}, "junk"]

    def get_library_workout(self, workout_id):
        FakeTonalClient.library_calls += 1
        if FakeTonalClient.library_error:
            raise FakeTonalClient.library_error
        if workout_id in FakeTonalClient.library_records:
            return FakeTonalClient.library_records[workout_id]
        return {"id": workout_id, "title": "WO1 (W1D1)", "programId": "p-1", "coachId": "c-1"}

    def get_program(self, program_id):
        return {"id": program_id, "name": "The Blueprint", "weeks": 1, "workoutsPerWeek": 2, "coachId": "c-1",
                "programWorkouts": [{"workoutId": "lib-1", "programWeek": 1, "programDay": 1},
                                    {"workoutId": "lib-2", "programWeek": 1, "programDay": 2}]}

    def get_coaches(self):
        if FakeTonalClient.coaches_error:
            raise FakeTonalClient.coaches_error
        return [{"id": "c-1", "name": "Kim Lee", "trainingStyle": "Driven", "about": "Strong & steady.",
                 "instagramHandle": "kimlee"}, {"id": "c-2", "firstName": "Sam", "lastName": "Ray", "isGuest": True}, "junk"]

    customs = None   # a test's list of customs (else just "my-own")

    def get_custom_workouts(self, offset=0, limit=100):
        FakeTonalClient.customs_calls += 1
        if FakeTonalClient.customs is not None:
            return FakeTonalClient.customs[offset:offset + limit]
        return [{"id": "my-own"}] if offset == 0 else []

    def get_custom_workout(self, workout_id):
        for c in FakeTonalClient.customs or []:
            if c["id"] == workout_id:
                return c
        raise TonalApiError(404, "GET", "/x", "not found")

    def delete_custom_workout(self, workout_id):
        if FakeTonalClient.delete_error:
            raise FakeTonalClient.delete_error
        FakeTonalClient.deleted.append(workout_id)
        FakeTonalClient.customs = [c for c in FakeTonalClient.customs or [] if c["id"] != workout_id]

    def update_custom_workout(self, workout_id, sets, title=None):
        if not any(c["id"] == workout_id for c in FakeTonalClient.customs or []):
            raise ValueError(f"No custom workout {workout_id} on this account.")
        FakeTonalClient.updated.append((workout_id, title, sets))
        return {"id": workout_id}

    def get_workout_detail(self, activity_id):
        if activity_id == "missing":
            raise TonalApiError(404, "GET", "/x", "not found")
        if activity_id == "broken":
            raise requests.ConnectionError("down")
        return self.get_all_workout_activities()[0] | {"totalDuration": 1800, "activeDuration": 926,
                                                          "totalVolume": 1520}

    def get_strength_history(self, **kwargs):
        if FakeTonalClient.score_error:
            raise FakeTonalClient.score_error
        self.history_limit = kwargs.get("limit")
        return [
            {"overall": 1377, "upper": 1332, "core": 1381, "lower": 1417, "workoutActivityId": "w-2",
             "activityTime": "2026-12-16T18:01:50-05:00"},
            {"overall": 1376, "upper": 1330, "core": 1381, "lower": 1417, "workoutActivityId": "w-1",
             "activityTime": "2026-12-14T09:10:00-05:00"},
        ]

    def get_strength_scores(self):
        return [
            {"strengthBodyRegion": "Upper Body", "score": 1332, "familyActivity": [
                {"strengthFamily": "Back", "score": 1753.9}, {"strengthFamily": "Biceps", "score": 1003.6}]},
            {"strengthBodyRegion": "Lower Body", "score": 1417, "familyActivity": [
                {"strengthFamily": "Quads", "score": 1199.2}]},
            {"strengthBodyRegion": "Overall", "score": 1377},
        ]

    def get_user(self):
        return {"gender": "MALE"}

    def get_strength_distribution(self, gender=None):
        FakeTonalClient.benchmark_genders.append(gender)
        if gender == "Female":
            raise TonalApiError(400, "GET", "/x", "gender param")
        return {"overallScore": 1377, "percentile": 98 if gender else 99,
                "distributionPoints": [{"score": 50, "yValue": 1.69}, {"score": 0, "yValue": 0.24}]}

    def get_workout_activities(self, offset=0, limit=20):
        FakeTonalClient.activity_pages.append(offset)
        return self.get_all_workout_activities()[offset:offset + limit]

    def get_all_workout_activities(self):
        if FakeTonalClient.history_error:
            raise FakeTonalClient.history_error
        return [{
            "id": "w-1", "workoutId": "lib-1", "beginTime": "2026-12-01T15:00:00Z", "timezone": "America/New_York",
            "workoutSetActivity": [
                {"movementId": "m-bench", "blockNumber": 1, "repetition": 1, "repCount": 10, "totalVolume": 800,
                 "maxWeight": 80, "oneRepMax": 105.5, "prescribedReps": 10},
                {"movementId": "m-bench", "blockNumber": 1, "repetition": 2, "repCount": 8, "totalVolume": 720,
                 "maxWeight": 90, "oneRepMax": 112.0, "eccentric": True, "eccentricWeight": 15},
            ],
        }]

    created: list = []
    create_error = None
    updated: list = []
    customs_calls = 0
    deleted: list = []
    delete_error = None

    def create_custom_workout(self, title, sets):
        if FakeTonalClient.create_error:
            raise FakeTonalClient.create_error
        FakeTonalClient.created.append((title, sets))
        return {"id": "w-new", "title": title}

    scheduled: list = []
    schedule_error = None

    def schedule_workout(self, workout_id, day):
        if FakeTonalClient.schedule_error:
            raise FakeTonalClient.schedule_error
        FakeTonalClient.scheduled.append((workout_id, day.isoformat()))
        return {"status": "scheduled", "workoutId": workout_id, "date": day.isoformat(), "workoutSignupId": "s1"}

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def fake_tonal(monkeypatch):
    monkeypatch.setenv("TONALWEB_DATA_DIR", "off")
    monkeypatch.setenv("TONALWEB_CACHE_DIR", "off")
    FakeTonalClient.instances = []
    FakeTonalClient.calendar = {"dailySchedules": []}
    FakeTonalClient.calendar_calls = []
    FakeTonalClient.login_error = None
    FakeTonalClient.stats_error = None
    FakeTonalClient.history_error = None
    FakeTonalClient.summaries_error = None
    FakeTonalClient.feed_error = None
    FakeTonalClient.library_error = None
    FakeTonalClient.library_calls = 0
    FakeTonalClient.library_records = {}
    FakeTonalClient.coaches_error = None
    FakeTonalClient.daily_error = None
    FakeTonalClient.catalog_calls = 0
    FakeTonalClient.movements = {}
    FakeTonalClient.movement_calls = []
    FakeTonalClient.movement_error = None
    FakeTonalClient.benchmark_genders = []
    FakeTonalClient.score_error = None
    FakeTonalClient.activity_pages = []
    FakeTonalClient.created = []
    FakeTonalClient.create_error = None
    FakeTonalClient.updated = []
    FakeTonalClient.deleted = []
    FakeTonalClient.delete_error = None
    FakeTonalClient.customs = None
    FakeTonalClient.customs_calls = 0
    FakeTonalClient.scheduled = []
    FakeTonalClient.schedule_error = None
    monkeypatch.setattr(app_module, "TonalClient", FakeTonalClient)
    return FakeTonalClient


@pytest.fixture
def client():
    return TestClient(create_app(secret_key=SECRET, client_id="cid"), follow_redirects=False)


def sign_in(client):
    return client.post("/login", data={"email": "me@example.com", "password": PASSWORD})


def test_splash_has_the_key_messages(client):
    page = client.get("/").text
    for text in [
        "Your Tonal data", "Your weights before you start", "Build your own customs", "See what's climbing",
        "We never store your password", "We never store tokens", "saved in your own browser, not on our server",
        "pip install pytonal-unofficial", "git clone https://github.com/PittCaleb/TonalPlanner-unofficial",
        "https://pypi.org/project/pytonal-unofficial/", "https://github.com/PittCaleb/pytonal-unofficial",
        "https://github.com/PittCaleb/TonalPlanner-unofficial#running-it",
        "not affiliated", "Jeff Otano",
    ]:
        assert text in page, text
    assert "tonalweb-unofficial" not in page   # not on PyPI, so nobody should be told to install it from there


def test_signed_out_pages_have_a_menu_and_sign_in(client):
    page = client.get("/about").text
    menu = page[page.index('<details class="nav-menu"'):page.index("</details>")]
    assert all(f'href="{path}"' in menu for path in ["/#features", "/overview", "/manual", "/about"])
    assert 'class="nav-cta nav-sign-in" href="/login"' in page


def test_shared_links_have_a_preview(client):
    import re
    for path in ["/", "/manual", "/login"]:
        page = client.get(path + "?from=reddit").text
        assert f'<link rel="canonical" href="http://testserver{path}">' in page
        assert '<meta property="og:title" content="' in page and 'content="Sign in' not in page
        image = re.search(r'property="og:image" content="http://testserver([^"]+)"', page).group(1)
        assert client.get(image).headers["content-type"] == "image/png"


def test_unknown_address_gets_a_page_and_scripts_get_json(client):
    page = client.get("/no-such-page")
    assert page.status_code == 404 and "Page not found" in page.text and 'href="/"' in page.text
    assert page.headers["cache-control"] == "no-store" and page.headers["x-frame-options"] == "DENY"
    for path in ["/api/no-such-thing", "/static/no-such-file.js"]:
        missing = client.get(path)
        assert missing.status_code == 404 and missing.json() == {"detail": "Not Found"}
    sign_in(client)
    assert "Go to your dashboard" in client.get("/no-such-page").text


def test_unexpected_errors_get_a_page_without_the_details():
    app = create_app(secret_key=SECRET, client_id="cid")

    def broken():
        raise RuntimeError("private detail")

    app.add_api_route("/broken", broken)
    app.add_api_route("/api/broken", broken)
    c = TestClient(app, raise_server_exceptions=False)
    page = c.get("/broken")
    assert page.status_code == 500 and "Something went wrong" in page.text and "private detail" not in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"] and page.headers["cache-control"] == "no-store"
    assert c.get("/api/broken").json() == {"error": "server_error"}


def test_login_page_explains_pass_through(client):
    page = client.get("/login").text
    assert "only passing this through" in page
    assert 'autocomplete="current-password"' in page
    assert "password manager" in page


def test_privacy_page(client):
    page = client.get("/privacy").text
    assert "never store your password" in page and "Want it deleted?" in page


def test_security_headers(client):
    response = client.get("/")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert client.get("/login").headers["cache-control"] == "no-store"


def test_successful_login_passes_through_without_refresh_token(client, fake_tonal):
    response = sign_in(client)
    assert response.status_code == 303 and response.headers["location"] == "/dashboard"

    tonal = fake_tonal.instances[0]
    assert tonal.email == "me@example.com"
    assert tonal.client_id == "cid"
    assert tonal.offline_access is False          # never ask Tonal for a refresh token
    assert tonal.password is None and tonal.closed  # password dropped after use

    cookie_header = response.headers["set-cookie"]
    assert "HttpOnly" in cookie_header and "samesite=lax" in cookie_header.lower()
    assert PASSWORD not in cookie_header and "id-token-abc" not in cookie_header  # encrypted


def test_session_cookie_holds_only_token_id_and_name(client):
    sign_in(client)
    session = SessionCodec(SECRET).decode(client.cookies[COOKIE_NAME].strip('"'))
    assert session.token == "id-token-abc" and session.user_id == "user-1" and session.first_name == "Caleb"
    assert PASSWORD not in repr(session)


def test_dashboard_reads_live_stats_with_token_only_client(client, fake_tonal):
    sign_in(client)
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "Hi, Caleb." in page.text and "1,234" in page.text and "987,654" in page.text
    token_client = fake_tonal.instances[-1]
    assert token_client.password is None and token_client.id_token == "id-token-abc"


def test_dashboard_points_to_the_exports(client):
    sign_in(client)
    card = client.get("/dashboard").text.split('id="export-data"')[1].split("</div>")[0]
    for page in ("/workouts", "/movements"):
        assert f'href="{page}"' in card
        assert 'id="export-history"' in client.get(page).text


def test_dashboard_predicts_the_next_million(client, fake_tonal):
    sign_in(client)
    text = client.get("/dashboard").text
    assert fake_tonal.daily_days == 90
    assert "Next milestone &middot; 1,000,000 lbs" in text
    assert "Based on past 90 days of activity" in text
    assert "about 2 more workouts" in text
    assert "9,000 lbs per workout on average" in text


def test_dashboard_skips_the_prediction_without_daily_totals(client, fake_tonal):
    sign_in(client)
    fake_tonal.daily_error = requests.ConnectionError("down")
    text = client.get("/dashboard").text
    assert "No prediction yet" in text
    assert "1,234" in text


def test_predict_milestone_projects_recent_pace():
    from datetime import date
    today = date(2026, 12, 19)
    daily = [{"date": "2026-12-19", "totalVolume": 45000, "totalWorkouts": 4},
             {"date": "2026-09-21T00:00:00", "totalVolume": 45000, "totalWorkouts": 5},
             {"date": "2026-09-20", "totalVolume": 999999, "totalWorkouts": 99},  # day 91: outside
             {"date": "not a date", "totalVolume": 5}]
    p = app_module.predict_milestone(6_910_000, daily, today)
    assert p["target"] == 7_000_000
    assert p["volume_per_day"] == 1000
    assert (p["days_away"], p["date"]) == (90, date(2027, 3, 19))
    assert p["more_workouts"] == 9
    assert p["workouts_per_week"] == 0.7
    assert p["volume_per_workout"] == 10000


def test_predict_milestone_edges():
    from datetime import date
    today = date(2026, 12, 19)
    assert app_module.predict_milestone(None, [], today) is None
    assert app_module.predict_milestone(2_000_000, [], today) == {"target": 3_000_000, "days": 90, "date": None}
    exact = app_module.predict_milestone(999_999, [{"date": "2026-12-19", "totalVolume": 90}], today)
    assert (exact["days_away"], exact["more_workouts"]) == (1, None)


def test_rejected_login_keeps_email_but_never_echoes_password(client, fake_tonal):
    fake_tonal.login_error = TonalAuthError("nope")
    response = sign_in(client)
    assert response.status_code == 401
    assert "accept that email and password" in response.text
    assert 'value="me@example.com"' in response.text
    assert PASSWORD not in response.text
    assert COOKIE_NAME not in response.headers.get("set-cookie", "")


def test_tonal_unreachable(client, fake_tonal):
    fake_tonal.login_error = requests.ConnectionError("down")
    response = sign_in(client)
    assert response.status_code == 502 and "reach Tonal just now" in response.text


def test_busy_tonal_is_not_shown_as_a_wrong_password(client, fake_tonal):
    fake_tonal.login_error = TonalApiError(429, "POST", "/oauth/token", "too_many_requests")
    response = sign_in(client)
    assert response.status_code == 502 and "reach Tonal just now" in response.text
    assert "accept that email and password" not in response.text


def test_login_is_rate_limited():
    app = create_app(secret_key=SECRET, client_id="cid", limiter=AttemptLimiter(max_attempts=2, window_seconds=60))
    c = TestClient(app, follow_redirects=False)
    FakeTonalClient.login_error = TonalAuthError("nope")
    assert [sign_in(c).status_code for _ in range(3)] == [401, 401, 429]


def test_login_needs_client_id():
    c = TestClient(create_app(secret_key=SECRET, client_id=""), follow_redirects=False)
    assert "set up for sign-in yet" in c.get("/login").text
    assert sign_in(c).status_code == 503
    assert FakeTonalClient.instances == []


def test_dashboard_requires_sign_in(client):
    response = client.get("/dashboard")
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_expired_tonal_session_signs_out(client, fake_tonal):
    sign_in(client)
    fake_tonal.stats_error = TonalAuthError("expired")
    response = client.get("/dashboard")
    assert response.status_code == 303 and response.headers["location"] == "/login"
    assert f'{COOKIE_NAME}=""' in response.headers["set-cookie"]


def test_dashboard_survives_tonal_outage(client, fake_tonal):
    sign_in(client)
    fake_tonal.stats_error = requests.ConnectionError("down")
    assert "load your numbers from Tonal" in client.get("/dashboard").text


def test_signed_in_login_page_redirects_and_logout_clears(client):
    sign_in(client)
    assert client.get("/login").headers["location"] == "/dashboard"
    response = client.post("/logout")
    assert response.status_code == 303 and f'{COOKIE_NAME}=""' in response.headers["set-cookie"]


def test_tampered_or_expired_cookie_is_ignored():
    codec = SessionCodec(SECRET)
    assert codec.decode("garbage") is None
    assert codec.decode(None) is None
    expired = codec.encode(Session("t", "u", "n", time.time() - 1))
    assert codec.decode(expired) is None
    other_key = SessionCodec("other").encode(Session("t", "u", "n", time.time() + 60))
    assert codec.decode(other_key) is None


def test_summarize_handles_missing_fields():
    assert summarize(None, None)["workouts"] is None
    assert summarize({"workouts": {"totalDuration": 5400}}, {})["hours"] == 2
    assert summarize({"workouts": {"totalDuration": 5400}}, {})["avg_minutes"] is None


def test_summarize_averages_per_workout():
    stats = summarize({"workouts": {"total": 4, "totalDuration": 10800}, "volume": {"total": 40002}}, {})
    assert (stats["avg_minutes"], stats["avg_volume"]) == (45, 10000)
    assert summarize({"workouts": {"total": 0, "totalDuration": 60}}, {})["avg_minutes"] is None


def test_healthz(client):
    assert client.get("/healthz").json() == {"ok": True}


# --- Movement history ---

@pytest.mark.parametrize("path", ["/movements", "/movements/m-bench"])
def test_movement_pages_need_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_movement_history_api_needs_sign_in(client):
    response = client.get("/api/movement-history")
    assert response.status_code == 401
    assert response.json() == {"error": "signed_out"}


def test_movements_page_renders_the_table_shell(client):
    sign_in(client)
    page = client.get("/movements")
    assert page.status_code == 200
    assert 'id="movements-table"' in page.text
    assert 'id="export-history"' in page.text and 'id="export-dialog"' in page.text
    assert 'data-user="user-1"' in page.text
    assert 'data-version="25"' in page.text
    assert "never saved on our server" in page.text
    assert page.headers["cache-control"] == "no-store"


def test_movement_history_api_groups_sets_by_movement(client):
    sign_in(client)
    data = client.get("/api/movement-history").json()
    assert data["userId"] == "user-1"
    assert data["version"] == 25
    assert data["workoutCount"] == 1
    bench = next(m for m in data["movements"] if m["id"] == "m-bench")
    assert bench["armAngle"] == "Low"
    assert bench["sessions"] == [["2026-12-01", "10:00", "w-1", 2, 18, 1520, 80.0, 112.0,
                                  [[10, 80.0, [], 0.0, 105.5, 0.0], [8, 90.0, ["E"], 15.0, 112.0, 0.0]], False, False, 0]]
    row = next(m for m in data["movements"] if m["id"] == "m-row")
    assert row["sessions"] == []
    assert data["workouts"][0]["name"] == "Upper Body Burn"
    assert data["workouts"][0]["movements"] == ["m-bench"]
    assert data["workouts"][0]["program"] == "The Blueprint"
    assert data["workouts"][0]["coach"] == "Kim Lee"
    assert data["workouts"][0]["source"] == "Program"


def test_movement_catalog_is_cached_between_requests(client):
    sign_in(client)
    client.get("/api/movement-history")
    client.get("/movements/m-bench")
    assert FakeTonalClient.catalog_calls == 1


def test_movement_history_api_reports_tonal_errors(client, fake_tonal):
    sign_in(client)
    fake_tonal.history_error = requests.ConnectionError("down")
    response = client.get("/api/movement-history")
    assert response.status_code == 502


def test_movement_history_api_signs_out_on_expired_token(client, fake_tonal):
    sign_in(client)
    fake_tonal.history_error = TonalAuthError("expired")
    response = client.get("/api/movement-history")
    assert response.status_code == 401
    assert COOKIE_NAME in response.headers.get("set-cookie", "")


def test_movement_page_shows_library_details(client):
    sign_in(client)
    page = client.get("/movements/m-bench").text
    assert "Bench Press" in page
    assert "Arm angle: Low" in page
    assert "Triceps" in page
    assert "Press the bar up." in page
    assert 'href="/library?m=m-bench"' in page


def test_unknown_movement_is_a_404(client):
    sign_in(client)
    response = client.get("/movements/nope")
    assert response.status_code == 404
    assert "doesn" in response.text


def test_movement_history_still_loads_without_workout_names(client, fake_tonal):
    sign_in(client)
    fake_tonal.summaries_error = requests.ConnectionError("down")
    fake_tonal.feed_error = requests.ConnectionError("down")
    fake_tonal.library_error = requests.ConnectionError("down")
    data = client.get("/api/movement-history").json()
    assert data["workouts"][0]["name"] is None
    assert data["workouts"][0]["program"] is None
    assert data["workouts"][0]["source"] == "Other"


def test_feed_gives_the_name_when_summaries_fail(client, fake_tonal):
    sign_in(client)
    fake_tonal.summaries_error = requests.ConnectionError("down")
    data = client.get("/api/movement-history").json()
    assert data["workouts"][0]["name"] == "Week 1 - Day 1"
    assert data["workouts"][0]["coach"] == "Kim Lee"


def test_feed_names_the_coach_when_the_library_cannot(client, fake_tonal):
    sign_in(client)
    fake_tonal.library_error = requests.ConnectionError("down")
    data = client.get("/api/movement-history").json()
    assert data["workouts"][0]["coach"] == "Coach Kim"


def test_workout_records_are_fetched_once_across_loads(client, fake_tonal):
    sign_in(client)
    client.get("/api/movement-history")
    client.get("/api/movement-history")
    client.get("/workouts/w-1")
    assert fake_tonal.library_calls == 1


def test_guided_workout_ids_leave_out_custom_workouts():
    activities = [{"id": "a1", "workoutId": "mine"}, {"id": "a2", "workoutId": "built"},
                  {"id": "a3", "workoutId": "coached"}, {"id": "a4"}, "junk"]
    summaries = [{"id": "a2", "workoutType": "Custom"}, "junk"]
    assert app_module.guided_workout_ids(activities, summaries, ["mine", None]) == {"coached"}


def test_feed_auth_failure_signs_out(client, fake_tonal):
    sign_in(client)
    fake_tonal.feed_error = TonalAuthError("expired")
    assert client.get("/api/movement-history").status_code == 401


def test_all_custom_workouts_pages_until_a_short_page():
    class Paged:
        def get_custom_workouts(self, offset=0, limit=100):
            return [{"id": f"c{offset + i}"} for i in range(min(limit, 5 - offset))]
    assert [w["id"] for w in app_module.all_custom_workouts(Paged(), page_size=2)] == ["c0", "c1", "c2", "c3", "c4"]


# --- Workouts ---

@pytest.mark.parametrize("path", ["/workouts", "/workouts/w-1"])
def test_workout_pages_need_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 303


def test_workouts_page_renders_the_table_shell(client):
    sign_in(client)
    page = client.get("/workouts").text
    assert 'id="workouts-table"' in page
    assert 'id="export-history"' in page
    assert "/js/history-export.js" in page
    assert 'data-version="25"' in page


def test_workout_page_lays_out_blocks_movements_and_sets(client):
    sign_in(client)
    page = client.get("/workouts/w-1")
    assert page.status_code == 200
    text = page.text
    assert "Block 1" in text
    assert "<span>Time under tension</span><b>15:26</b>" in text
    assert "<span>Density (lbs/min)</span><b>51</b>" in text
    assert "Bench Press" in text
    assert 'href="/movements/m-bench"' in text
    assert "30m" in text
    assert 'href="/programs/p-1"' in text
    assert 'href="/coaches/c-1"' in text
    assert "Arm angle: Low" in text
    assert 'class="mode mode-e"' in text
    # An Eccentric set shows the weight dialed in (75), not its heaviest with the mode's extra (90); the badge says
    # which mode was on.
    assert '<td class="col-num">75.0</td>' in text
    assert "+15.0" not in text


def test_unknown_workout_is_a_404(client):
    sign_in(client)
    response = client.get("/workouts/missing")
    assert response.status_code == 404
    assert "doesn" in response.text


def test_workout_page_reports_tonal_errors(client):
    sign_in(client)
    response = client.get("/workouts/broken")
    assert response.status_code == 502
    assert "couldn" in response.text



# --- Coaches ---

@pytest.mark.parametrize("path", ["/coaches", "/coaches/c-1"])
def test_coach_pages_need_sign_in(client, path):
    assert client.get(path).status_code == 303


@pytest.mark.parametrize("path", ["/api/coaches", "/api/programs?ids=p-1"])
def test_catalog_apis_need_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.json() == {"error": "signed_out"}


def test_coaches_page_renders_the_table_shell(client):
    sign_in(client)
    page = client.get("/coaches")
    assert page.status_code == 200
    assert 'id="coaches-table"' in page.text
    assert 'href="/coaches"' in page.text


def test_coach_page_shows_the_profile(client):
    sign_in(client)
    page = client.get("/coaches/c-1")
    assert page.status_code == 200
    assert "Kim Lee" in page.text
    assert "Driven" in page.text
    assert "Strong &amp; steady." in page.text
    assert 'href="https://www.instagram.com/kimlee/"' in page.text
    assert 'data-coach="c-1"' in page.text


def test_unknown_coach_is_a_404(client):
    sign_in(client)
    page = client.get("/coaches/nobody")
    assert page.status_code == 404
    assert "doesn" in page.text


def test_coach_page_signs_out_on_expired_token(client, fake_tonal):
    sign_in(client)
    fake_tonal.coaches_error = TonalAuthError("expired")
    response = client.get("/coaches/c-1", follow_redirects=False)
    assert response.status_code in (302, 303)


def test_coaches_api_lists_profiles(client):
    sign_in(client)
    coaches = client.get("/api/coaches").json()["coaches"]
    assert coaches["c-1"]["trainingStyle"] == "Driven"
    assert coaches["c-2"]["name"] == "Sam Ray"
    assert coaches["c-2"]["guest"] is True


def test_programs_api_returns_sessions(client):
    sign_in(client)
    programs = client.get("/api/programs?ids=p-1,,p-1").json()["programs"]
    assert programs["p-1"]["name"] == "The Blueprint"
    assert [s["workoutId"] for s in programs["p-1"]["sessions"]] == ["lib-1", "lib-2"]


def test_catalog_api_signs_out_on_expired_token(client, fake_tonal):
    sign_in(client)
    fake_tonal.coaches_error = TonalAuthError("expired")
    response = client.get("/api/coaches")
    assert response.status_code == 401
    assert COOKIE_NAME in response.headers.get("set-cookie", "")


def test_history_carries_coach_and_program_ids(client):
    sign_in(client)
    workout = client.get("/api/movement-history").json()["workouts"][0]
    assert (workout["coachId"], workout["programId"], workout["workoutId"]) == ("c-1", "p-1", "lib-1")


def test_workout_page_links_the_coach_page(client):
    sign_in(client)
    assert 'href="/coaches/c-1"' in client.get("/workouts/w-1").text



# --- Programs ---

@pytest.mark.parametrize("path", ["/programs", "/programs/p-1"])
def test_program_pages_need_sign_in(client, path):
    assert client.get(path).status_code == 303


def test_programs_page_renders_the_table_shell(client):
    sign_in(client)
    page = client.get("/programs")
    assert page.status_code == 200
    assert 'id="programs-table"' in page.text
    assert 'href="/programs"' in page.text


def test_program_page_shows_the_program_and_its_coach(client):
    sign_in(client)
    page = client.get("/programs/p-1")
    assert page.status_code == 200
    assert "The Blueprint" in page.text
    assert 'href="/coaches/c-1"' in page.text
    assert 'id="program-data"' in page.text
    assert '"workoutId": "lib-2"' in page.text


def test_unknown_program_is_a_404(client, monkeypatch):
    sign_in(client)
    def missing(self, program_id):
        raise TonalApiError(404, "GET", "/v6/programs/x", "not found")
    monkeypatch.setattr(FakeTonalClient, "get_program", missing)
    page = client.get("/programs/nope")
    assert page.status_code == 404
    assert "doesn" in page.text


def test_program_page_signs_out_on_expired_token(client, fake_tonal):
    sign_in(client)
    fake_tonal.coaches_error = TonalAuthError("expired")
    response = client.get("/programs/p-1", follow_redirects=False)
    assert response.status_code == 303


def test_workout_page_links_the_program_page(client):
    sign_in(client)
    assert 'href="/programs/p-1"' in client.get("/workouts/w-1").text


# --- Calendar ---

def test_calendar_needs_sign_in(client):
    assert client.get("/calendar").status_code == 303


def test_calendar_page_renders_the_heatmap_shell(client):
    sign_in(client)
    page = client.get("/calendar")
    assert page.status_code == 200
    assert 'id="heatmap"' in page.text
    for metric in ("workouts", "volume", "prs"):
        assert f'data-metric="{metric}"' in page.text
    assert 'href="/calendar"' in page.text



def test_dashboard_has_a_compact_heatmap(client):
    sign_in(client)
    text = client.get("/dashboard").text
    assert 'data-heatmap="compact"' in text
    assert "/static/js/calendar.js" in text



# --- Strength ---

def test_strength_needs_sign_in(client):
    assert client.get("/strength").status_code == 303


def test_strength_page_renders_the_shell(client):
    sign_in(client)
    page = client.get("/strength")
    assert page.status_code == 200
    assert 'id="strength-groups"' in page.text
    assert 'href="/strength"' in page.text


def test_strength_score_api_needs_sign_in(client):
    assert client.get("/api/strength-score").status_code == 401


def test_strength_score_api_shapes_history_breakdown_and_benchmarks(client, fake_tonal):
    sign_in(client)
    data = client.get("/api/strength-score").json()
    assert data["columns"] == ["date", "time", "overall", "upper", "core", "lower", "activityId"]
    assert data["history"] == [["2026-12-14", "09:10", 1376, 1330, 1381, 1417, "w-1"],
                               ["2026-12-16", "18:01", 1377, 1332, 1381, 1417, "w-2"]]
    assert fake_tonal.instances[-1].history_limit is None          # pytonal's default: the whole history
    assert fake_tonal.benchmark_genders == [None, "Male", "Female"]   # pytonal's own gender filter
    current = data["current"]
    assert current["overall"] == 1377
    assert [r["name"] for r in current["regions"]] == ["Upper", "Lower"]
    assert current["regions"][0]["families"] == [{"name": "Back", "score": 1754}, {"name": "Biceps", "score": 1004}]
    assert current["weakest"] == "Biceps"
    assert data["benchmarks"]["all"] == {"score": 1377, "percentile": 99, "points": [[0, 0.24], [50, 1.69]]}
    assert data["benchmarks"]["Male"]["percentile"] == 98
    assert data["benchmarks"]["Female"] is None
    assert data["gender"] == "Male"


def test_strength_score_api_reports_tonal_outage(client, fake_tonal):
    sign_in(client)
    fake_tonal.score_error = requests.ConnectionError("down")
    response = client.get("/api/strength-score")
    assert response.status_code == 502
    assert response.json() == {"error": "tonal_unavailable"}


def test_strength_page_has_the_score_section_and_dashboard_tile(client):
    sign_in(client)
    page = client.get("/strength").text
    for marker in ['id="score-app"', 'id="score-chart"', 'id="score-brush"', 'data-range="30"', 'data-range="all"',
                   'id="family-grid"', 'id="bench-chart"', "strength-score.js"]:
        assert marker in page
    assert 'id="score-tile"' in client.get("/dashboard").text


def test_volume_page_needs_sign_in_and_links_from_nav_and_dashboard(client, fake_tonal):
    assert client.get("/volume").status_code == 303
    assert client.get("/api/volume-total").status_code == 401
    sign_in(client)
    page = client.get("/volume").text
    for marker in ['id="volume-app"', 'id="volume-next"', 'id="volume-chart"', 'id="volume-brush"', 'data-range="all"',
                   'id="milestone-table"', "Days per workout", "volume.js", "workout-sizes.js",
                   'id="sizes-bracket"', 'data-size="1000"', 'id="sizes-chart"', "history-data.js", 'href="/volume"']:
        assert marker in page
    assert '<a href="/volume">See every milestone</a>' in client.get("/dashboard").text


def test_volume_total_api_gives_tonals_total_and_the_projection(client, fake_tonal):
    from datetime import date, timedelta
    sign_in(client)
    data = client.get("/api/volume-total").json()
    assert fake_tonal.daily_days == 90
    assert (data["total"], data["step"]) == (987654, 500_000)   # under 3 million: 500k milestones
    p = data["prediction"]
    assert p["target"] == 1_000_000 and p["volume_per_day"] == 100
    assert p["date"] == (date.today() + timedelta(days=p["days_away"])).isoformat()


def test_volume_total_api_without_daily_totals_still_gives_the_total(client, fake_tonal):
    sign_in(client)
    fake_tonal.daily_error = requests.ConnectionError("down")
    data = client.get("/api/volume-total").json()
    assert data["total"] == 987654
    assert data["prediction"] == {"target": 1_000_000, "days": 90, "date": None}


def test_volume_total_api_reports_tonal_outage(client, fake_tonal):
    sign_in(client)
    fake_tonal.stats_error = requests.ConnectionError("down")
    response = client.get("/api/volume-total")
    assert response.status_code == 502
    assert response.json() == {"error": "tonal_unavailable"}


def test_milestone_step_is_500k_until_3_million():
    assert app_module.milestone_step(0) == 500_000
    assert app_module.milestone_step(2_999_999) == 500_000
    assert app_module.milestone_step(3_000_000) == 1_000_000
    p = app_module.predict_milestone(2_600_000, [], __import__("datetime").date(2026, 12, 19), step=500_000)
    assert p["target"] == 3_000_000


def test_balance_page_needs_sign_in_and_is_in_the_nav(client, fake_tonal):
    assert client.get("/balance").status_code == 303
    sign_in(client)
    page = client.get("/balance").text
    for marker in ['id="balance-app"', 'data-range="90"', 'data-by="sets"', 'data-by="volume"', 'id="muscle-list"',
                   'id="pair-list"', 'id="neglect-list"', 'id="month-grid"', "balance.js", "history-data.js",
                   'href="/balance"']:
        assert marker in page
    assert len(fake_tonal.instances) == 1   # the page itself asks Tonal for nothing; the history loads separately


def test_nav_groups_pop_outs_current_page_and_folding_menu(client, fake_tonal):
    import re
    sign_in(client)
    page = client.get("/balance").text
    bar = page[page.index('<div class="nav-links">'):page.index('<details class="nav-menu"')]
    assert re.findall(r'class="nav-pop" href="(/[a-z]+)"', bar) == ["/workouts", "/movements", "/library"]
    assert re.findall(r'class="nav-group-toggle[^"]*">([A-Za-z]+)<', bar) == ["History", "Progress", "Plan"]
    links = re.findall(r'href="(/[a-z]+)"', bar)
    assert links == ["/workouts", "/movements", "/library",
                     "/workouts", "/calendar", "/programs", "/coaches",
                     "/movements", "/strength", "/volume", "/balance",
                     "/library", "/custom", "/settings", "/manual", "/about"]
    assert 'class="nav-group-toggle is-current">Progress' in bar   # Balance is under Progress
    assert bar.count("is-current") == 1
    menu = page[page.index('<details class="nav-menu"'):page.index('class="nav-custom"')]
    assert re.findall(r'class="nav-menu-heading">([A-Za-z]+)<', menu) == ["History", "Progress", "Plan"]
    # the menu holds the groups, without the pop-outs; Dashboard heads it, shown only on phones
    assert re.findall(r'href="(/[a-z]+)"', menu) == ["/dashboard"] + links[3:]
    assert page.count('aria-current="page"') == 2                     # Balance, in its group and in the menu
    assert 'href="/balance" aria-current="page"' in page
    assert 'class="nav-cta" href="/dashboard"' in page
    assert page.index('class="nav-custom"') < page.index('class="nav-cta"')   # the Custom cart sits just before Dashboard


def test_signed_out_nav_links_to_about(client):
    page = client.get("/").text
    nav = page[page.index('<nav class="site-nav"'):page.index("</nav>")]
    assert 'href="/about"' in nav


def test_fetch_pages_asks_for_pages_in_waves_and_stops_at_a_short_page():
    from tonalweb.app import fetch_pages
    rows = [{"id": i} for i in range(23)]
    asked = []

    def page(offset):
        asked.append(offset)
        return rows[offset:offset + 5]

    assert fetch_pages(page, page_size=5, workers=3) == rows
    assert sorted(asked) == [0, 5, 10, 15, 20, 25]


def test_fetch_pages_drops_duplicates_and_reads_wrapped_pages():
    from tonalweb.app import fetch_pages
    pages = {0: {"data": [{"id": "a"}, {"id": "b"}]}, 2: [{"id": "b"}, {"id": "c"}], 4: []}
    assert fetch_pages(lambda o: pages.get(o, []), page_size=2, workers=3) == [{"id": "a"}, {"id": "b"}, {"id": "c"}]


def test_movement_history_closes_every_client_it_opens(client, fake_tonal):
    sign_in(client)
    before = len(fake_tonal.instances)
    client.get("/api/movement-history")
    opened = fake_tonal.instances[before:]
    assert len(opened) >= 2 and all(c.closed for c in opened)
    assert 0 in fake_tonal.activity_pages


def test_movement_page_has_the_weight_grid_for_on_machine_movements(client):
    sign_in(client)
    page = client.get("/movements/m-bench").text
    assert 'id="weight-grid"' in page
    assert 'data-alternating="false"' in page
    assert "/static/js/weight-grid.js" in page


def test_movement_page_has_no_weight_grid_off_the_machine(client):
    sign_in(client)
    page = client.get("/movements/m-row").text
    assert 'id="weight-grid"' not in page


# --- Custom workout builder ---

@pytest.mark.parametrize("path", ["/custom"])
def test_custom_page_needs_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_movement_catalog_api_needs_sign_in(client):
    response = client.get("/api/movement-catalog")
    assert response.status_code == 401
    assert response.json() == {"error": "signed_out"}


def test_custom_page_renders_the_builder_shell(client):
    sign_in(client)
    page = client.get("/custom")
    assert page.status_code == 200
    assert 'id="custom-app"' in page.text
    assert 'id="picker-list"' in page.text
    assert 'id="weights-dialog"' in page.text  # what the suggested weights mean, opened by each card's info button
    assert "/static/js/custom.js" in page.text
    assert page.headers["cache-control"] == "no-store"


def test_custom_page_loads_history_for_suggested_weights(client):
    sign_in(client)
    page = client.get("/custom")
    assert f'data-user="user-1" data-version="{app_module.DATA_VERSION}"' in page.text
    # The shared history and the Weight to match math load before the builder that uses them.
    order = [page.text.index(f"/static/js/{name}.js") for name in ("history-data", "weight-grid", "custom")]
    assert order == sorted(order)


def test_signed_in_pages_load_the_custom_draft_and_nav_link(client):
    sign_in(client)
    page = client.get("/movements")
    assert "/static/js/custom-draft.js" in page.text
    assert '<body data-user="user-1" ' in page.text
    assert 'href="/custom"' in page.text


def test_signed_out_pages_skip_the_custom_draft(client):
    page = client.get("/")
    assert "custom-draft.js" not in page.text
    assert "<body>" in page.text


def test_movement_page_has_an_add_button(client):
    sign_in(client)
    page = client.get("/movements/m-bench")
    assert 'class="add-move add-move-lg" data-movement-id="m-bench"' in page.text


def test_movement_catalog_api_lists_movements_by_name(client):
    sign_in(client)
    movements = client.get("/api/movement-catalog").json()["movements"]
    assert [m["name"] for m in movements] == ["Bench Press", "Bent Over Row"]
    bench = movements[0]
    assert bench["countReps"] is True
    assert bench["isAlternating"] is False
    assert bench["accessory"] == "Smart Bar"
    assert bench["bench"] is True
    assert "descriptionHow" not in bench


def test_builder_movement_reports_modes_tonal_turns_off():
    from tonalweb.history import builder_movement
    on = builder_movement({"id": "a", "name": "Curl", "onMachineInfo": {"spotterDisabled": True, "chainsDisabled": False}})
    assert on["disabledModes"] == ["spotter"]
    assert on["bench"] is False
    off = builder_movement({"id": "b", "name": "Plank", "offMachineAccessories": ["Mat"]})
    assert off["disabledModes"] == ["flex", "eccentric", "chains", "spotter", "burnout", "dropSet"]
    assert off["offMachine"] == ["Mat"]


def test_movement_catalog_api_reports_tonal_errors(client, monkeypatch):
    sign_in(client)

    def broken(self, client):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(app_module.CatalogCache, "get", broken)
    response = client.get("/api/movement-catalog")
    assert response.status_code == 502


# ---- Sending the custom to Tonal ----

def custom_draft(**changes):
    item = {"movementId": "m-bench", "name": "Bench Press", "targets": [12, 10, 8], "warmUp": True,
            "flex": True, "spotter": True, "dropSet": True}
    item.update(changes)
    return {"title": "  Push   day ", "blocks": [{"sets": 3, "items": [item]}, {"sets": 2, "items": []}]}


def test_send_custom_builds_the_rows_and_saves_them_to_tonal(client, fake_tonal):
    sign_in(client)
    response = client.post("/api/custom/send", json=custom_draft())
    assert response.status_code == 200
    assert response.json() == {"id": "w-new", "title": "Push day", "sets": 4, "updated": False}
    (title, sets), = fake_tonal.created
    assert title == "Push day"
    assert [(s["round"], s["prescribedReps"], s["warmUp"], s["weightPercentage"]) for s in sets] == [
        (1, 12, True, 60), (2, 12, False, 100), (3, 10, False, 100), (4, 8, False, 100)]
    assert all(s["flex"] and s["spotter"] and not s["eccentric"] for s in sets)
    assert [s["dropSet"] for s in sets] == [False, True, True, True]  # never on the warm-up


def test_send_custom_runs_a_lift_for_time_when_asked(client, fake_tonal):
    sign_in(client)
    response = client.post("/api/custom/send", json=custom_draft(timed=True, targets=[30, 45, 60]))
    assert response.status_code == 200
    (title, sets), = fake_tonal.created
    assert [(s.get("prescribedDuration"), s.get("prescribedReps")) for s in sets] == [
        (30, None), (30, None), (45, None), (60, None)]
    bad = client.post("/api/custom/send", json=custom_draft(timed=True, targets=[2, 30, 30]))
    assert bad.status_code == 400 and "5 to 300 seconds" in bad.json()["message"]


@pytest.mark.parametrize("title", ["", "   ", None, 7])
def test_send_custom_needs_a_name(client, fake_tonal, title):
    sign_in(client)
    draft = custom_draft()
    draft["title"] = title
    response = client.post("/api/custom/send", json=draft)
    assert response.status_code == 400
    assert "name" in response.json()["message"]
    assert fake_tonal.created == []


@pytest.mark.parametrize("draft, message", [
    ({"title": "x", "blocks": [{"sets": 3, "items": []}]}, "at least one movement"),
    ({"title": "x", "blocks": "nope"}, "couldn't be read"),
    ({"title": "x" * 81, "blocks": []}, "at most 80"),
    (custom_draft(targets=[10, 10]), "3 sets of 1 to 50 reps"),
    (custom_draft(targets=[10, 10, 0]), "3 sets of 1 to 50 reps"),
    (custom_draft(eccentric=True), "one weight mode"),
    (custom_draft(movementId="m-gone"), "isn't in Tonal's movement library"),
    ({"title": "x", "blocks": [{"sets": 3, "items": [{"movementId": "m-row", "name": "Row", "targets": [10] * 3,
                                                      "chains": True}]}]}, "doesn't offer Chains for Bent Over Row"),
    ({"title": "x", "blocks": [{"sets": 3, "items": [{"movementId": "m-row", "name": "Row", "targets": [10] * 3,
                                                      "dropSet": True}]}]}, "doesn't offer Drop set for Bent Over Row"),
    ({"title": "x", "blocks": [{"sets": 11, "items": []}]}, "1 to 10 sets"),
])
def test_send_custom_refuses_drafts_tonal_would_not_take(client, fake_tonal, draft, message):
    sign_in(client)
    response = client.post("/api/custom/send", json=draft)
    assert response.status_code == 400
    assert message in response.json()["message"]
    assert fake_tonal.created == []


def test_send_custom_needs_sign_in_json_and_same_origin(client, fake_tonal):
    assert client.post("/api/custom/send", json=custom_draft()).status_code == 401
    sign_in(client)
    assert client.post("/api/custom/send", content="title=x",
                       headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 415
    assert client.post("/api/custom/send", json=custom_draft(),
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/custom/send", json=custom_draft(),
                       headers={"Origin": "http://testserver"}).status_code == 200
    assert client.post("/api/custom/send", content="{not json",
                       headers={"Content-Type": "application/json"}).status_code == 400


def test_send_custom_reports_tonal_refusals_and_outages(client, fake_tonal):
    sign_in(client)
    fake_tonal.create_error = TonalApiError(400, "POST", "/v6/user-workouts", '{"error":"bad set"}')
    refused = client.post("/api/custom/send", json=custom_draft())
    assert refused.status_code == 502
    assert refused.json()["status"] == 400 and "bad set" in refused.json()["detail"]
    fake_tonal.create_error = requests.ConnectionError("down")
    down = client.post("/api/custom/send", json=custom_draft())
    assert down.status_code == 502 and "Nothing was sent" in down.json()["message"]
    fake_tonal.create_error = TonalAuthError("expired")
    assert client.post("/api/custom/send", json=custom_draft()).status_code == 401


def test_send_custom_is_rate_limited_per_user(fake_tonal):
    app_client = TestClient(create_app(secret_key=SECRET, client_id="cid",
                                       send_limiter=AttemptLimiter(max_attempts=2, window_seconds=60)),
                            follow_redirects=False)
    sign_in(app_client)
    codes = [app_client.post("/api/custom/send", json=custom_draft()).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert len(fake_tonal.created) == 2


def test_custom_page_has_the_send_button(client):
    sign_in(client)
    page = client.get("/custom").text
    assert 'id="send-custom"' in page and "Send to Tonal" in page and 'id="send-hint"' in page


def test_send_custom_can_drop_only_the_last_set(client, fake_tonal):
    sign_in(client)
    draft = custom_draft(targets=[8, 8], flex=False, dropLast=True)
    draft["blocks"][0]["sets"] = 2
    assert client.post("/api/custom/send", json=draft).status_code == 200
    (_, sets), = fake_tonal.created
    assert [(s["round"], s["warmUp"], s["spotter"], s["dropSet"]) for s in sets] == [
        (1, True, True, False), (2, False, True, False), (3, False, False, True)]


def test_drop_last_needs_a_drop_set_and_two_sets(client, fake_tonal):
    from tonalweb.custom import draft_blocks
    catalog = fake_tonal().get_movement_catalog()
    one = custom_draft(targets=[8], dropLast=True, warmUp=False)
    one["blocks"][0]["sets"] = 1
    assert draft_blocks(one, catalog)[0]["exercises"][0]["drop_set"] is True
    off = custom_draft(dropSet=False, dropLast=True)
    assert "drop_set" not in draft_blocks(off, catalog)[0]["exercises"][0]


def test_custom_page_explains_the_modes_and_has_its_own_confirm(client):
    sign_in(client)
    page = client.get("/custom").text
    assert 'id="modes-dialog"' in page and "data-open-modes" in page
    for mode in ("Smart Flex", "Eccentric", "Chains", "Spotter", "Burnout", "Drop set", "60%"):
        assert mode in page
    assert 'id="confirm-dialog"' in page


def test_builder_never_uses_the_browsers_confirm():
    from pathlib import Path
    script = (Path(app_module.__file__).parent / "static/js/custom.js").read_text()
    assert "window.confirm" not in script


def test_custom_page_has_each_dialog_once_inside_the_page(client):
    sign_in(client)
    page = client.get("/custom").text
    assert page.count('id="modes-dialog"') == 1 and page.count('id="confirm-dialog"') == 1
    assert page.index('id="modes-dialog"') > page.index("<body")


def test_custom_page_title_is_plain(client):
    sign_in(client)
    page = client.get("/custom").text
    title = page[page.index("<title>"):page.index("</title>")]
    assert "<dialog" not in title and "Custom workout" in title


def test_static_links_carry_a_version_and_static_files_revalidate(client):
    page = client.get("/").text
    assert re.search(r'/static/css/[\w.-]+\.css\?v=[0-9a-f]+"', page)
    response = client.get("/static/js/site.js")
    assert response.headers["cache-control"] == "no-cache"


def test_library_page_and_api(library_store):
    store = library_store
    store.claim_today()   # so signing in doesn't start a sync against the fake client
    with store._connect() as db:
        db.execute("INSERT INTO programs (id, name, published_at, first_seen_at, seen_at) VALUES ('p1', 'Lift', '2026-03-06T14:30:02Z', 'x', 'x')")
        db.execute("INSERT INTO workouts (id, title, program_id, week, day, first_seen_at, seen_at) VALUES ('w1', 'Day 1', 'p1', 1, 1, 'x', 'x')")
        db.execute("INSERT INTO workouts (id, title, level, published_at, listed, first_seen_at, seen_at) VALUES ('w2', 'Solo', 'ADVANCED', '2023-02-08T00:00:00Z', 1, 'x', 'x')")
        db.execute("INSERT INTO workout_movements VALUES ('w2', 'm1')")
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    assert c.get("/api/library").status_code == 401
    assert c.get("/library").status_code == 303
    sign_in(c)
    page = c.get("/library").text
    assert "Every workout on Tonal" in page
    assert 'id="f-move"' in page and 'id="move-picks"' in page
    workouts = {w["id"]: w for w in c.get("/api/library").json()["workouts"]}
    assert workouts["w1"]["released"] == "2026-03-06" and workouts["w1"]["program"] == "Lift"
    assert workouts["w2"]["released"] == "2023-02-08" and workouts["w2"]["level"] == "Advanced"
    assert workouts["w2"]["movements"] == ["m1"]
    assert c.get("/api/library-movement-counts").json() == {"counts": {"m1": {"workouts": 1, "programs": 0}}}
    assert 'data-sort="library"' in c.get("/movements").text


def test_library_workout_page_and_plan(library_store, monkeypatch):
    store = library_store
    store.claim_today()
    with store._connect() as db:
        db.execute("INSERT INTO workouts (id, title, first_seen_at, seen_at) VALUES ('w1', 'Push', 'x', 'x')")
    fetched = []

    def sets_for(client, workout_id):
        fetched.append(workout_id)
        return [{"movementId": "m1", "blockNumber": 1, "round": 2, "prescribedReps": 10}]
    monkeypatch.setattr(store, "sets_for", sets_for)
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    assert c.get("/library/w1").status_code == 303
    assert c.get("/api/library/w1").status_code == 401
    sign_in(c)
    page = c.get("/library/w1").text
    assert "Plan Workout" in page
    assert 'data-schedule-workout="w1"' in page and 'data-schedule-title="Push"' in page and "/js/schedule.js" in page
    assert c.get("/library/nope").status_code == 404
    assert c.get("/api/library/nope").status_code == 404
    plan = c.get("/api/library/w1").json()
    assert plan["workout"]["title"] == "Push" and fetched == ["w1"]
    assert plan["blocks"][0]["movements"][0]["sets"][0]["reps"] == 10
    monkeypatch.setattr(store, "sets_for", lambda client, workout_id: None)
    assert c.get("/api/library/w1").status_code == 502


def test_up_next_lists_planned_workouts_with_library_details(library_store):
    import json
    store = library_store
    store.claim_today()
    with store._connect() as db:
        db.execute("INSERT INTO coaches (id, name, first_seen_at, seen_at) VALUES ('c1', 'Pat', 'x', 'x')")
        db.execute("INSERT INTO programs (id, name, coach_id, record, first_seen_at, seen_at) VALUES "
                   "('p1', 'Hybrid HIIT', 'c1', ?, 'x', 'x')", (json.dumps({"description": "Lift, then sweat."}),))
        db.execute("INSERT INTO workouts (id, title, program_id, week, day, duration, record, first_seen_at, seen_at) "
                   "VALUES ('w2', 'W02', 'p1', 1, 2, 2768, ?, 'x', 'x')",
                   (json.dumps({"movementIds": ["m-row", "m-bench"], "targetArea": "LOWER BODY", "description": ""}),))
        db.execute("INSERT INTO workout_movements VALUES ('w2', 'm-bench'), ('w2', 'm-row')")
    FakeTonalClient.calendar = {"dailySchedules": [
        {"date": "2026-12-20", "tiles": [{"type": "PROGRAM_WORKOUT", "workoutId": "old", "title": "Workout 1"}]},
        {"date": "2026-12-21", "tiles": [
            {"type": "PROGRAM_WORKOUT_SUMMARY", "workoutId": "done", "completed": True},
            {"type": "PROGRAM_WORKOUT", "workoutId": "w2", "title": "Workout 2", "duration": 2700,
             "programWorkoutsData": {"programName": "Hybrid HIIT", "programId": "p1"}},
            {"type": "DAILY_LIFT_WORKOUT", "workoutId": "lift", "title": "Daily Lift"}]},
        {"date": "2026-12-22", "recommendationType": "RECOVERY", "tiles": [{"type": "WORKOUT", "workoutId": "rec"}]},
        {"date": "2026-12-23", "tiles": [{"type": "CUSTOM_WORKOUT", "workoutId": "mine", "title": "My Core"}]},
    ]}
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    assert c.get("/api/up-next").status_code == 401
    sign_in(c)
    assert 'id="up-next"' in c.get("/dashboard").text
    workouts = c.get("/api/up-next?today=2026-12-21").json()["workouts"]
    assert [w["workoutId"] for w in workouts] == ["w2", "lift", "mine"]
    assert workouts[1]["dailyLift"] and "href" not in workouts[1]   # not a Daily Lift by Tonal's record: no details
    first = workouts[0]
    assert first["title"] == "Workout 2" and first["program"] == "Hybrid HIIT" and (first["week"], first["day"]) == (1, 2)
    assert first["coach"] == "Pat" and first["duration"] == 2700 and first["description"] is None
    assert first["movements"] == ["Bent Over Row", "Bench Press"] and first["inLibrary"]
    assert first["href"] == "/library/w2?from=dashboard"
    assert workouts[2]["inLibrary"] is False and workouts[2]["custom"] and "href" not in workouts[2]
    assert FakeTonalClient.calendar_calls[-1][0].isoformat() == "2026-12-21"
    FakeTonalClient.calendar = requests.ConnectionError("down")
    assert c.get("/api/up-next").status_code == 502


def test_schedule_puts_a_workout_on_the_calendar_for_one_of_the_next_days(client, fake_tonal):
    from datetime import date as _date, timedelta as _td
    tomorrow = (_date.today() + _td(days=1)).isoformat()
    assert client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": tomorrow}).status_code == 401
    sign_in(client)
    ok = client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": tomorrow})
    assert ok.status_code == 200 and ok.json() == {"status": "scheduled", "date": tomorrow}
    assert fake_tonal.scheduled == [("w-new", tomorrow)]
    far = (_date.today() + _td(days=30)).isoformat()
    for body in [{"workoutId": "w-new", "date": far}, {"workoutId": "", "date": tomorrow},
                 {"workoutId": "w-new", "date": "someday"}, ["nope"]]:
        assert client.post("/api/calendar/schedule", json=body).status_code == 400
    assert client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": tomorrow},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/calendar/schedule", content="x",
                       headers={"Content-Type": "text/plain"}).status_code == 415
    assert len(fake_tonal.scheduled) == 1


def test_schedule_reports_utc_days_refusals_and_outages(client, fake_tonal):
    from datetime import date as _date
    today = _date.today().isoformat()
    sign_in(client)
    fake_tonal.schedule_error = ValueError("Tonal's calendar starts at tomorrow")
    early = client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": today})
    assert early.status_code == 400 and "UTC" in early.json()["message"]
    fake_tonal.schedule_error = TonalApiError(400, "POST", "/v6/workout-signups", "no")
    assert client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": today}).status_code == 502
    fake_tonal.schedule_error = RuntimeError("not on the calendar")   # accepted, but the read-back missed it
    unconfirmed = client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": today})
    assert unconfirmed.status_code == 200 and unconfirmed.json() == {"status": "scheduled", "date": today}
    fake_tonal.schedule_error = requests.ConnectionError("down")
    down = client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": today})
    assert down.status_code == 502 and "Check Tonal" in down.json()["message"]
    fake_tonal.schedule_error = TonalAuthError("expired")
    assert client.post("/api/calendar/schedule", json={"workoutId": "w-new", "date": today}).status_code == 401


def test_custom_page_loads_the_shared_schedule_dialog(client):
    sign_in(client)
    page = client.get("/custom").text
    assert "/js/schedule.js" in page and 'id="schedule-dialog"' not in page   # the script builds the dialog


def test_workout_page_offers_to_schedule_it_again(client):
    sign_in(client)
    page = client.get("/workouts/w-1").text
    assert 'data-schedule-workout="lib-1"' in page and "Schedule again" in page and "/js/schedule.js" in page


def test_plan_page_back_link_follows_where_you_came_from(library_store):
    store = library_store
    store.claim_today()
    with store._connect() as db:
        db.execute("INSERT INTO programs (id, name, first_seen_at, seen_at) VALUES ('p 1', 'Lift & Shift', 'x', 'x')")
        db.execute("INSERT INTO workouts (id, title, program_id, week, day, first_seen_at, seen_at) "
                   "VALUES ('w1', 'Day 1', 'p 1', 1, 1, 'x', 'x'), ('w2', 'Solo', NULL, NULL, NULL, 'x', 'x')")
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    sign_in(c)
    assert 'href="/programs/p%201">&larr; Lift &amp; Shift</a>' in c.get("/library/w1?from=program").text
    assert 'href="/dashboard">&larr; Dashboard</a>' in c.get("/library/w1?from=dashboard").text
    for path in ["/library/w1", "/library/w1?from=elsewhere", "/library/w2?from=program"]:
        assert 'href="/library">&larr; Library</a>' in c.get(path).text


DAILY_LIFT = {"id": "dl-1", "type": "DailyLift", "title": "Pat's Daily Lift", "level": "INTERMEDIATE",
              "duration": 4048, "targetArea": "LOWER BODY", "shortDescription": "",
              "movementIds": ["m-bench", "m-row"],
              "sets": [{"movementId": "m-bench", "blockNumber": 1, "round": 1, "prescribedDuration": 30},
                       {"movementId": "m-row", "blockNumber": 1, "round": 1, "prescribedReps": 12}]}


def test_daily_lift_is_on_up_next_and_has_a_plan_page(library_store):
    store = library_store
    FakeTonalClient.library_records = {"dl-1": DAILY_LIFT, "lib-x": {"id": "lib-x", "type": "Custom"}}
    FakeTonalClient.calendar = {"dailySchedules": [
        {"date": "2026-12-21", "recommendationType": "ACTIVE", "tiles": [
            {"type": "DAILY_LIFT_WORKOUT", "workoutId": "dl-1", "title": "Pat's Daily Lift", "duration": 4048},
            {"type": "WORKOUT", "workoutId": "rec"}]},
        {"date": "2026-12-22", "tiles": [{"type": "DAILY_LIFT_WORKOUT", "workoutId": "dl-1"}]},
    ]}
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    assert c.get("/api/daily-lift/dl-1").status_code == 401
    sign_in(c)
    workouts = c.get("/api/up-next?today=2026-12-21").json()["workouts"]
    assert [w["workoutId"] for w in workouts] == ["dl-1"]   # today only; suggestions still skipped
    card = workouts[0]
    assert card["href"] == "/daily-lift/dl-1?from=dashboard" and card["type"] == "Daily Lift"
    assert card["movements"] == ["Bench Press", "Bent Over Row"] and card["level"] == "Intermediate"

    page = c.get("/daily-lift/dl-1?from=dashboard").text
    assert 'data-plan-api="/api/daily-lift/dl-1"' in page and 'id="plan-edit"' in page
    assert "data-schedule-workout" not in page and 'href="/dashboard">&larr; Dashboard' in page
    calls = FakeTonalClient.library_calls
    plan = c.get("/api/daily-lift/dl-1").json()
    assert FakeTonalClient.library_calls == calls   # shared with Up next, not read again
    assert plan["workout"]["title"] == "Pat's Daily Lift" and plan["workout"]["dailyLift"]
    sets = [m["sets"][0] for m in plan["blocks"][0]["movements"]]
    assert (sets[0]["seconds"], sets[0]["reps"]) == (30, None) and sets[1]["reps"] == 12
    assert c.get("/api/daily-lift/lib-x").status_code == 404   # only a Daily Lift, nothing else
    FakeTonalClient.library_error = requests.ConnectionError("down")
    assert c.get("/api/daily-lift/dl-2").status_code == 502


def test_plan_pages_offer_edit(library_store):
    store = library_store
    with store._connect() as db:
        db.execute("INSERT INTO workouts (id, title, first_seen_at, seen_at) VALUES ('w1', 'Push', 'x', 'x')")
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    sign_in(c)
    page = c.get("/library/w1").text
    assert 'id="plan-edit"' in page and 'data-plan-api="/api/library/w1"' in page and "data-schedule-workout" in page


MY_CUSTOM = {"id": "c-1", "userId": "user-1", "title": "Leg Day", "duration": 1500, "createdAt": "2026-12-20T10:00:00Z",
             "targetArea": "LOWER BODY", "movementIds": ["m-bench"], "type": "Custom",
             "sets": [{"movementId": "m-bench", "blockNumber": 1, "round": 1, "prescribedReps": 10}]}


def test_customs_list_as_library_rows_and_reused_for_a_while(client, fake_tonal):
    assert client.get("/api/customs").status_code == 401
    sign_in(client)
    fake_tonal.customs = [MY_CUSTOM, {"id": "c-2", "title": "Old", "movementIds": None}]
    rows = client.get("/api/customs").json()["workouts"]
    assert [r["id"] for r in rows] == ["c-1", "c-2"]
    assert rows[0]["custom"] and rows[0]["type"] == "Custom"
    assert rows[0]["released"] == "2026-12-20" and rows[0]["movements"] == ["m-bench"] and rows[1]["movements"] == []
    calls = fake_tonal.customs_calls
    client.get("/api/customs")
    assert fake_tonal.customs_calls == calls   # kept in memory


def test_custom_plan_page_is_only_for_your_own_customs(client, fake_tonal):
    sign_in(client)
    fake_tonal.customs = [MY_CUSTOM, dict(MY_CUSTOM, id="c-other", userId="someone-else")]
    page = client.get("/customs/c-1").text
    assert 'data-plan-api="/api/customs/c-1"' in page and 'id="plan-edit"' in page and "data-schedule-workout" in page
    plan = client.get("/api/customs/c-1").json()
    assert plan["workout"]["title"] == "Leg Day" and plan["workout"]["custom"] and plan["workout"]["id"] == "c-1"
    assert plan["blocks"][0]["movements"][0]["sets"][0]["reps"] == 10
    assert client.get("/api/customs/c-other").status_code == 404
    assert client.get("/api/customs/nope").status_code == 404


def test_save_changes_replaces_your_custom_and_refreshes_the_list(client, fake_tonal):
    sign_in(client)
    fake_tonal.customs = [MY_CUSTOM]
    client.get("/api/customs")
    calls = fake_tonal.customs_calls
    response = client.post("/api/custom/send", json=dict(custom_draft(), replaceId="c-1"))
    assert response.status_code == 200
    assert response.json() == {"id": "c-1", "title": "Push day", "sets": 4, "updated": True}
    (workout_id, title, sets), = fake_tonal.updated
    assert (workout_id, title, len(sets)) == ("c-1", "Push day", 4) and fake_tonal.created == []
    client.get("/api/customs")
    assert fake_tonal.customs_calls == calls + 1   # forgotten after saving
    gone = client.post("/api/custom/send", json=dict(custom_draft(), replaceId="c-gone"))
    assert gone.status_code == 400 and "isn't in your Custom Workouts" in gone.json()["message"]
    for bad in [7, ""]:
        assert client.post("/api/custom/send", json=dict(custom_draft(), replaceId=bad)).status_code == 400
    assert len(fake_tonal.updated) == 1


def test_up_next_custom_cards_link_to_their_plan(client, fake_tonal):
    sign_in(client)
    fake_tonal.customs = [MY_CUSTOM]
    fake_tonal.calendar = {"dailySchedules": [{"date": "2026-12-21", "tiles": [
        {"type": "CUSTOM_WORKOUT", "workoutId": "c-1", "title": "Leg Day"},
        {"type": "CUSTOM_WORKOUT", "workoutId": "c-deleted", "title": "Gone"}]}]}
    cards = client.get("/api/up-next?today=2026-12-21").json()["workouts"]
    assert cards[0]["href"] == "/customs/c-1?from=dashboard" and cards[0]["movements"] == ["Bench Press"]
    assert cards[0]["inLibrary"] is False and "href" not in cards[1]


def test_delete_removes_only_your_own_custom(client, fake_tonal):
    assert client.post("/api/customs/c-1/delete", json={}).status_code == 401
    sign_in(client)
    fake_tonal.customs = [MY_CUSTOM, dict(MY_CUSTOM, id="c-2", title="Keep")]
    assert 'id="plan-delete"' in client.get("/customs/c-1").text
    assert client.post("/api/customs/c-1/delete", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/customs/c-1/delete", content="x", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post("/api/customs/lib-1/delete", json={}).status_code == 404   # not one of yours
    assert fake_tonal.deleted == []
    client.get("/api/customs")   # cached list, then a delete must not reuse it
    ok = client.post("/api/customs/c-1/delete", json={})
    assert ok.status_code == 200 and ok.json() == {"status": "deleted"} and fake_tonal.deleted == ["c-1"]
    assert [r["id"] for r in client.get("/api/customs").json()["workouts"]] == ["c-2"]
    fake_tonal.delete_error = requests.ConnectionError("down")
    down = client.post("/api/customs/c-2/delete", json={})
    assert down.status_code == 502 and "Check your Custom Workouts" in down.json()["message"]


def test_delete_button_is_only_on_custom_plans(library_store):
    store = library_store
    with store._connect() as db:
        db.execute("INSERT INTO workouts (id, title, first_seen_at, seen_at) VALUES ('w1', 'Push', 'x', 'x')")
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    sign_in(c)
    assert 'id="plan-delete"' not in c.get("/library/w1").text
    assert 'id="plan-delete"' not in c.get("/daily-lift/dl-1").text


def test_batch_delete_removes_only_your_customs_and_reports_each(client, fake_tonal, monkeypatch):
    pauses = []
    monkeypatch.setattr(app_module, "batch_pause", pauses.append)
    assert client.post("/api/customs/delete", json={"ids": ["c-1"]}).status_code == 401
    sign_in(client)
    fake_tonal.customs = [MY_CUSTOM, dict(MY_CUSTOM, id="c-2", title="Two"), dict(MY_CUSTOM, id="c-3", title="Three")]
    for body in [{}, {"ids": []}, {"ids": "c-1"}, {"ids": [7]}, {"ids": ["c"] * 0}]:
        assert client.post("/api/customs/delete", json=body).status_code == 400
    too_many = client.post("/api/customs/delete", json={"ids": [f"x{i}" for i in range(51)]})
    assert too_many.status_code == 400 and "up to 50" in too_many.json()["message"]
    assert client.post("/api/customs/delete", json={"ids": ["c-1"]},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    result = client.post("/api/customs/delete", json={"ids": ["c-1", "lib-1", "c-2", "c-1"]}).json()
    assert result["deleted"] == ["c-1", "c-2"] and fake_tonal.deleted == ["c-1", "c-2"]
    assert result["failed"] == [{"id": "lib-1", "title": "A custom", "message": "not in your Custom Workouts"}]
    assert pauses == [app_module.BATCH_DELETE_PAUSE]   # between the two real deletes
    assert [r["id"] for r in client.get("/api/customs").json()["workouts"]] == ["c-3"]
    fake_tonal.delete_error = TonalApiError(500, "DELETE", "/x", "nope")
    failed = client.post("/api/customs/delete", json={"ids": ["c-3"]}).json()
    assert failed["deleted"] == [] and failed["failed"][0]["message"] == "Tonal refused (500)"
    assert failed["failed"][0]["title"] == "Three"


def test_library_has_the_delete_bar_but_no_select_all(client):
    sign_in(client)
    page = client.get("/library").text
    assert 'id="batch-bar"' in page and 'id="col-check"' in page
    assert "select all" not in page.lower() and 'type="checkbox"' not in page


def test_about_page_has_the_contact_address(client):
    page = client.get("/about").text
    assert "mailto:caleb@tonalplanner.fit" in page and 'id="contact"' in page
    footer = client.get("/").text
    assert 'href="/about"' in footer and 'href="/feedback?from=/"' in footer


def test_about_page_shows_the_version_and_when_it_was_merged(client, monkeypatch):
    from tonalweb import __version__
    monkeypatch.setenv("TONALWEB_MERGED_ON", "2026-12-05")
    assert f"Version {__version__}, last updated December 5, 2026." in client.get("/about").text
    for unset in ["", "not a date"]:
        monkeypatch.setenv("TONALWEB_MERGED_ON", unset)
        assert f"Version {__version__}." in client.get("/about").text


def test_newest_release_note_is_for_this_version():
    from tonalweb import __version__
    from tonalweb.releases import RELEASES
    assert RELEASES[0].version == __version__   # raising the version means adding its release notes
    order = [(release.day, tuple(int(part) for part in release.version.split("."))) for release in RELEASES]
    assert order == sorted(order, reverse=True)
    assert all(release.name and release.changes for release in RELEASES)


def test_release_history_lists_every_release_without_signing_in(client):
    from markupsafe import escape
    from tonalweb.releases import RELEASES
    page = client.get("/releases")
    assert page.status_code == 200 and page.text.count('<article class="release">') == len(RELEASES)
    for release in RELEASES:
        assert str(escape(release.name)) in page.text and release.released_on in page.text
        assert all(str(escape(change)) in page.text for change in release.changes)
    assert 'href="/releases"' in client.get("/about").text


def test_manual_and_overview_are_public_and_linked(client):
    for path in ["/manual", "/overview"]:
        page = client.get(path)
        assert page.status_code == 200 and "Cache-Control" not in page.headers   # public, like the About page
        assert f"Allow: {path}" in client.get("/robots.txt").text
        assert f'href="{path}"' in client.get("/").text
    sign_in(client)
    dashboard = client.get("/dashboard").text
    assert 'id="owners-manual"' in dashboard and dashboard.count('href="/manual"') >= 3   # menus, card and footer


def test_manual_pictures_and_links_all_exist(client):
    import re
    manual, overview = client.get("/manual").text, client.get("/overview").text
    pictures = set(re.findall(r'<img src="([^"]+)"', manual + overview))
    assert len(pictures) > 30
    for picture in pictures:
        response = client.get(picture)
        assert response.status_code == 200 and response.headers["content-type"] == "image/webp"
    ids = re.findall(r' id="([^"]+)"', manual)
    assert len(ids) == len(set(ids))
    assert set(re.findall(r'href="#([^"]+)"', manual)) <= set(ids)


def test_dashboard_ends_with_the_latest_release(client):
    from markupsafe import escape
    from tonalweb.releases import RELEASES
    sign_in(client)
    page = client.get("/dashboard").text
    note = page[page.index('id="latest-release"'):]
    assert str(escape(RELEASES[0].name)) in note and f"Version {RELEASES[0].version}" in note and 'href="/releases"' in note
    assert page.index('id="tip-jar"') < page.index('id="latest-release"')


def test_robots_keeps_crawlers_to_the_public_pages(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200 and robots.headers["content-type"].startswith("text/plain")
    assert "Allow: /$" in robots.text and "Allow: /about" in robots.text and "\nDisallow: /\n" in robots.text
    assert "Allow: /releases" in robots.text and "Sitemap: http://testserver/sitemap.xml" in robots.text


def test_each_public_page_has_its_own_description(client):
    import re
    found = {}
    for path in ["/", "/overview", "/manual", "/about", "/releases", "/privacy", "/feedback"]:
        page = client.get(path).text
        text = re.search(r'<meta name="description" content="([^"]+)">', page).group(1)
        assert 50 < len(text) <= 160, path
        assert f'<meta property="og:description" content="{text}">' in page
        found[path] = text
    assert len(set(found.values())) == len(found)


def test_home_page_tells_search_engines_what_it_is(client):
    import json
    import re
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', client.get("/").text).group(1))
    assert data["@type"] == "WebApplication" and data["url"] == "http://testserver/"
    assert data["isAccessibleForFree"] is True and "unofficial" in data["name"]


def test_sign_out_is_in_the_menus_on_every_signed_in_page(client):
    assert 'action="/logout"' not in client.get("/about").text
    sign_in(client)
    for path in ["/balance", "/about"]:
        page = client.get(path).text
        assert page.count('class="nav-sign-out" method="post" action="/logout"') == 2   # the Plan menu and the folded one


def test_session_time_left_reads_naturally():
    assert [app_module.time_left(m * 60) for m in (547, 100, 89, 1, 0)] == [
        "9 hours", "2 hours", "89 minutes", "1 minute", "1 minute"]


def test_sitemap_lists_the_public_pages(client):
    import xml.etree.ElementTree as ET
    response = client.get("/sitemap.xml")
    assert response.headers["content-type"].startswith("application/xml")
    pages = [loc.text for loc in ET.fromstring(response.content).iter() if loc.tag.endswith("loc")]
    assert "http://testserver/manual" in pages and len(pages) == 6
    assert all(client.get(page).status_code == 200 for page in pages)


def test_behind_a_trusted_proxy_https_requests_pass_the_origin_check():
    # In production Caddy terminates HTTPS and forwards plain HTTP with X-Forwarded-Proto. uvicorn applies those
    # headers only for proxies in FORWARDED_ALLOW_IPS; this is the same middleware, trusting every proxy.
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
    app = create_app(secret_key=SECRET, client_id="cid")
    headers = {"Host": "tonalplanner.fit", "X-Forwarded-Proto": "https", "Origin": "https://tonalplanner.fit"}
    plain = TestClient(app, base_url="http://tonalplanner.fit")
    sign_in(plain)
    assert plain.post("/api/customs/delete", json={}, headers=headers).status_code == 403   # untrusted: origin mismatch
    proxied = TestClient(ProxyHeadersMiddleware(app, trusted_hosts="*"), base_url="http://tonalplanner.fit")
    proxied.cookies = plain.cookies
    assert proxied.post("/api/customs/delete", json={}, headers=headers).status_code == 400   # past the check


def test_tip_jar_shows_only_when_set(client, monkeypatch):
    from tonalweb import app as app_module
    monkeypatch.setitem(app_module.LINKS, "tip_jar", "")
    page = client.get("/about").text
    assert 'id="tip-jar"' not in page and "Chip in toward hosting" not in page
    monkeypatch.setitem(app_module.LINKS, "tip_jar", "https://ko-fi.com/example")
    for path in ["/about", "/", "/privacy"]:
        page = client.get(path).text
        assert '<p class="footer-tip"><a href="/tip"' in page   # footer, every page
    assert 'id="tip-jar"' in client.get("/about").text


def test_tip_goes_on_to_the_tip_jar(client, monkeypatch):
    from tonalweb import app as app_module
    monkeypatch.setitem(app_module.LINKS, "tip_jar", "https://ko-fi.com/example")
    response = client.get("/tip", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (302, "https://ko-fi.com/example")
    assert response.headers["cache-control"] == "no-store"   # every click has to reach the server to be counted
    monkeypatch.setitem(app_module.LINKS, "tip_jar", "")
    assert client.get("/tip", follow_redirects=False).headers["location"] == "/about"


def test_dashboard_ends_with_the_tip_jar_only_when_set(client, fake_tonal, monkeypatch):
    from tonalweb import app as app_module
    sign_in(client)
    monkeypatch.setitem(app_module.LINKS, "tip_jar", "")
    assert 'id="tip-jar"' not in client.get("/dashboard").text
    monkeypatch.setitem(app_module.LINKS, "tip_jar", "https://ko-fi.com/example")
    page = client.get("/dashboard").text
    assert page.index(">Explore</h2>") < page.index(">Tip jar</h2>")
    assert 'class="btn btn-primary btn-small" href="/tip"' in page


def test_workout_page_plan_button_goes_to_the_library_plan_or_your_custom(library_store, fake_tonal):
    from tonalweb.app import workout_plan_href
    store = library_store
    with store._connect() as db:
        db.execute("INSERT INTO workouts (id, title, first_seen_at, seen_at) VALUES ('lib-1', 'Day 1', 'x', 'x')")
    back = "?from=workout&activity=a%201"
    assert workout_plan_href({"workoutId": "lib-1"}, "a 1", store) == "/library/lib-1" + back
    assert workout_plan_href({"workoutId": "c-9", "source": "Custom"}, "a 1", store) == "/customs/c-9" + back
    assert workout_plan_href({"workoutId": "gone", "source": "Program"}, "a 1", store) is None   # retired from the library
    assert workout_plan_href({"workoutId": None}, "a 1", store) is None                          # free lift
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    sign_in(c)
    page = c.get("/workouts/w-1").text   # the fake workout w-1 was a run of lib-1
    assert 'href="/library/lib-1?from=workout&amp;activity=w-1"' in page and ">Plan</a>" in page
    plan = c.get("/library/lib-1?from=workout&activity=w-1").text
    assert 'href="/workouts/w-1">&larr; Your workout</a>' in plan
    assert ">Make a custom copy</button>" in plan and ">Edit</button>" not in plan
    assert ">Edit</button>" in c.get("/customs/c-9").text


def test_icons_are_served_at_the_root(client):
    for path, kind in [("/favicon.ico", "image/x-icon"), ("/apple-touch-icon.png", "image/png"),
                       ("/apple-touch-icon-precomposed.png", "image/png")]:
        r = client.get(path)
        assert r.status_code == 200 and r.headers["content-type"] == kind and len(r.content) > 500
    assert client.get("/apple-touch-icon.png").content.startswith(b"\x89PNG")
    page = client.get("/").text
    assert '<link rel="apple-touch-icon" href="/apple-touch-icon.png">' in page


def test_library_api_is_built_once_until_the_library_changes(library_store, monkeypatch):
    store = library_store
    store.claim_today()   # so signing in starts no sync
    store._save_workout_list([{"id": "w1", "title": "Pull"}], "2026-01-01")
    builds = []
    browse = store.browse
    monkeypatch.setattr(store, "browse", lambda: builds.append(1) or browse())
    c = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)
    assert c.get("/api/library").status_code == 401
    sign_in(c)
    first = c.get("/api/library")
    assert first.headers["content-type"] == "application/json"
    assert first.headers["cache-control"] == "no-store"
    assert [w["title"] for w in first.json()["workouts"]] == ["Pull"]
    assert c.get("/api/library").json() == first.json()
    assert len(builds) == 1

    store._save_workout_list([{"id": "w1", "title": "Pull"}, {"id": "w2", "title": "Legs"}], "2026-01-02")
    changed = c.get("/api/library").json()
    assert sorted(w["title"] for w in changed["workouts"]) == ["Legs", "Pull"]
    assert changed["status"]["workouts"] == 2
    assert len(builds) == 2


def test_history_loads_take_turns_and_free_their_turn_after_an_error(monkeypatch, fake_tonal):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(app_module, "HISTORY_LOADS_AT_ONCE", 1)
    running, most, lock = [0], [0], threading.Lock()

    def activities(client):
        with lock:
            running[0] += 1
            most[0] = max(most[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return []
    app = create_app(secret_key=SECRET, client_id="cid")
    with TestClient(app, follow_redirects=False) as c:   # "with": one event loop for every request, as on a server
        sign_in(c)
        fake_tonal.history_error = requests.ConnectionError("down")
        assert c.get("/api/movement-history").status_code == 502
        fake_tonal.history_error = None
        monkeypatch.setattr(app_module, "all_workout_activities", activities)
        with ThreadPoolExecutor(3) as pool:
            codes = list(pool.map(lambda _: c.get("/api/movement-history").status_code, range(3)))
    assert codes == [200, 200, 200]
    assert most[0] == 1


def test_pages_still_open_while_a_crowd_waits_for_histories(monkeypatch, fake_tonal):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    release, crowd = threading.Event(), 60   # more people than the server has request threads (40)

    def activities(client):
        release.wait(30)
        return []
    monkeypatch.setattr(app_module, "all_workout_activities", activities)
    app = create_app(secret_key=SECRET, client_id="cid")
    asked = threading.Semaphore(0)
    session_of = app_module.SessionCodec.decode
    monkeypatch.setattr(app_module.SessionCodec, "decode", lambda *a: (asked.release(), session_of(*a))[1])
    with TestClient(app, follow_redirects=False) as c, ThreadPoolExecutor(crowd + 1) as pool:
        sign_in(c)
        while asked.acquire(blocking=False):
            pass
        try:
            loads = [pool.submit(c.get, "/api/movement-history") for _ in range(crowd)]
            for _ in range(40):   # as many as could ever have got in if waiting held a thread
                assert asked.acquire(timeout=10)
            assert pool.submit(c.get, "/healthz").result(timeout=5).status_code == 200
        finally:
            release.set()
        assert {load.result(timeout=30).status_code for load in loads} == {200}


def test_last_day_volume_is_the_latest_day_with_any():
    days = [{"date": "2026-12-20", "totalVolume": 5000}, {"date": "2026-12-23", "totalVolume": 7000.4},
            {"date": "2026-12-25", "totalVolume": 0}, {"date": "2026-12-24"}]
    assert app_module.last_day_volume(days) == 7000
    assert app_module.last_day_volume([]) == 0


def test_dashboard_carries_what_the_count_up_needs(client):
    client.post("/login", data={"email": "me@example.com", "password": PASSWORD})
    page = client.get("/dashboard").text
    assert 'id="kpi-volume" data-value="987654" data-last="9000"' in page
    assert page.index("count-up.js") < page.index("strength-score.js")


def test_a_database_outage_only_takes_the_library_away(monkeypatch, fake_tonal):
    from contextlib import contextmanager
    from tonalweb.database import DatabaseUnavailable, SqliteDatabase
    from tonalweb.librarydb import LibraryStore
    from tonalweb.usage import UsageLog

    class Down(SqliteDatabase):
        errors = (DatabaseUnavailable,)

        @contextmanager
        def connect(self, schema):
            raise DatabaseUnavailable("MySQL at db:3306/x can't be reached")
            yield
    down = Down("unused")
    app = create_app(secret_key=SECRET, client_id="cid", library_db=LibraryStore(down), usage=UsageLog(down))
    c = TestClient(app, follow_redirects=False)
    assert sign_in(c).headers["location"] == "/dashboard"
    assert c.get("/dashboard").status_code == 200
    assert c.get("/api/movement-history").status_code == 200
    assert c.get("/api/up-next").status_code == 200
    api = c.get("/api/library")
    assert api.status_code == 503 and api.json() == {"error": "library_unavailable"}
    page = c.get("/library/w1")
    assert page.status_code == 503 and "try again" in page.text and "db:3306" not in page.text
    assert app_module.workout_plan_href({"workoutId": "w1", "source": "Custom"}, "a1", LibraryStore(down)) \
        == "/customs/w1?from=workout&activity=a1"


CRUNCH = {"id": "m-crunch", "name": "Kneeling Cable Crunch", "publishState": "archived", "onMachine": True,
          "onMachineInfo": {"accessory": "Rope"}, "descriptionHow": "Kneel facing Tonal."}


def library_with_crunch(store, monkeypatch):
    store.claim_today()
    with store._connect() as db:
        db.execute("INSERT INTO workouts (id, title, first_seen_at, seen_at) VALUES ('w1', 'Core', 'x', 'x')")
    monkeypatch.setattr(store, "sets_for", lambda client, workout_id: [
        {"movementId": "m-crunch", "blockNumber": 1, "round": 1, "prescribedDuration": 60,
         "prescribedResistanceLevel": 3}])
    return TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=store), follow_redirects=False)


def test_a_movement_missing_from_tonals_list_is_looked_up_once_and_saved(library_store, monkeypatch):
    FakeTonalClient.movements = {"m-crunch": CRUNCH}
    c = library_with_crunch(library_store, monkeypatch)
    sign_in(c)
    for _ in range(2):
        movement = c.get("/api/library/w1").json()["blocks"][0]["movements"][0]
        assert movement["name"] == "Kneeling Cable Crunch" and movement["sets"][0]["level"] == 3
    page = c.get("/movements/m-crunch")
    assert page.status_code == 200 and "Kneel facing Tonal." in page.text
    assert "add-move-lg" not in page.text and "add-move-lg" in c.get("/movements/m-bench").text
    assert FakeTonalClient.movement_calls == ["m-crunch"]
    assert c.get("/api/library").json()["movementNames"] == {"m-crunch": "Kneeling Cable Crunch"}
    # The builder only offers what Tonal lists.
    assert "m-crunch" not in [m["id"] for m in c.get("/api/movement-catalog").json()["movements"]]
    # After a restart, the saved copy is used.
    again = TestClient(create_app(secret_key=SECRET, client_id="cid", library_db=library_store), follow_redirects=False)
    sign_in(again)
    assert again.get("/api/library/w1").json()["blocks"][0]["movements"][0]["name"] == "Kneeling Cable Crunch"
    assert FakeTonalClient.movement_calls == ["m-crunch"]


def test_a_failed_lookup_leaves_the_page_working_and_is_tried_again(library_store, monkeypatch):
    c = library_with_crunch(library_store, monkeypatch)
    sign_in(c)
    FakeTonalClient.movement_error = TonalApiError(503, "GET", "/x", "busy")
    name = lambda: c.get("/api/library/w1").json()["blocks"][0]["movements"][0]["name"]  # noqa: E731
    assert name() == "Unknown movement"
    FakeTonalClient.movement_error = None
    FakeTonalClient.movements = {"m-crunch": CRUNCH}
    assert name() == "Kneeling Cable Crunch"


def test_a_movement_tonal_does_not_have_is_asked_for_once(client):
    sign_in(client)
    assert client.get("/movements/m-gone").status_code == 404
    assert client.get("/movements/m-gone").status_code == 404
    assert FakeTonalClient.movement_calls == ["m-gone"]


def test_a_members_own_movement_is_never_kept(client):
    FakeTonalClient.movements = {"m-own": {"id": "m-own", "name": "My Move", "customMovement": True}}
    sign_in(client)
    assert client.get("/movements/m-own").status_code == 200
    assert client.get("/movements/m-own").status_code == 200
    assert FakeTonalClient.movement_calls == ["m-own", "m-own"]


def test_history_names_a_movement_missing_from_tonals_list(client, monkeypatch):
    FakeTonalClient.movements = {"m-crunch": CRUNCH}
    done = FakeTonalClient().get_all_workout_activities()
    done[0]["workoutSetActivity"][0]["movementId"] = "m-crunch"
    monkeypatch.setattr(FakeTonalClient, "get_all_workout_activities", lambda self: done)
    sign_in(client)
    names = {m["id"]: m["name"] for m in client.get("/api/movement-history").json()["movements"]}
    assert names["m-crunch"] == "Kneeling Cable Crunch"
    assert 'href="/movements/m-crunch" data-no-add>Kneeling Cable Crunch' in client.get("/workouts/w-1").text
