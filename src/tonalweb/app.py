"""Tonal Planner web app: splash page, pass-through sign-in, and a signed-in landing page."""

import asyncio
import logging
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote
from xml.sax.saxutils import escape

import requests
from fastapi import BackgroundTasks, FastAPI, Form, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from pytonal_unofficial import TonalApiError, TonalAuthError, TonalClient, build_workout_sets

from . import __version__
from .config import Config
from .custom import DraftError, clean_title, draft_blocks
from .library import WorkoutLibrary, default_library_path
from .database import DatabaseUnavailable
from .feedback import KINDS, MAX_DETAILS, MAX_EMAIL, MAX_HEADLINE, MAX_PAGE, Feedback, clean_message
from .line import SIGN_IN_SECONDS, HOLD_SECONDS, NewUserLine, Place
from .librarydb import MAX_LOOKUPS, LibraryStore, default_library_database, fetch_movement
from .plan import plan_blocks
from .releases import RELEASES
from .upnext import planned_workouts
from .history import (DATA_VERSION, activity_mark, build_movement_history, builder_movement, format_clock, format_duration,
                      movement_details, workout_detail)
from .ratelimit import AttemptLimiter
from .session import COOKIE_NAME, Session, SessionCodec
from .usage import UsageLog, default_usage_database
from .users import MAX_NAME, PRIVACY_VERSION, Users, clean_name
from .strength_score import (HISTORY_COLUMNS, gender_label, shape_current, shape_distribution,
                             shape_history)

logger = logging.getLogger(__name__)
HERE = Path(__file__).parent

CONTACT_EMAIL = "caleb@tonalplanner.fit"

LINKS = {
    "pytonal_pypi": "https://pypi.org/project/pytonal-unofficial/",
    "pytonal_github": "https://github.com/PittCaleb/pytonal-unofficial",
    "tonalweb_github": "https://github.com/PittCaleb/TonalPlanner-unofficial",
    "tonal_mcp": "https://github.com/JeffOtano/tonal-mcp",
    "jeff": "https://github.com/JeffOtano",
    # The tip jar page (Ko-fi or Buy Me a Coffee), for help with hosting costs. Empty hides it everywhere.
    "tip_jar": "https://ko-fi.com/pittcaleb",
}

# How many people's whole histories are loaded at once; more wait their turn. Each takes a lot of memory while it's
# read and built, and Python keeps the most it ever needed, so overlapping loads would raise the server's use for good.
HISTORY_LOADS_AT_ONCE = 2

UPDATE_PAGE = 50     # workouts read when adding to a saved history; with this many or more new, it's all read again
SUMMARY_PAGE = 100

# Pages anyone can read, which search engines are told about.
PUBLIC_PAGES = ("/", "/overview", "/manual", "/about", "/releases", "/privacy")

SECURITY_HEADERS = {
    # Everything is served from this site: no third-party scripts, fonts, analytics or trackers.
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class CatalogCache:
    """Keeps Tonal's movement catalog in memory for a while.

    The catalog is Tonal's public list of movements, the same for everyone, so holding it
    stores nothing about any user. It just saves re-downloading it on every page.
    """

    def __init__(self, ttl_seconds: int = 6 * 3600):
        self.ttl_seconds = ttl_seconds
        self.library_db: Optional[LibraryStore] = None   # where movements missing from the list are kept
        self._missing: Dict[str, Optional[Dict[str, Any]]] = {}   # looked up one by one; None if Tonal has no such one
        self._lock = threading.Lock()
        self._movements: Optional[list] = None
        self._loaded_at = 0.0

    def get(self, client: TonalClient) -> list:
        with self._lock:
            if self._movements is None or time.monotonic() - self._loaded_at > self.ttl_seconds:
                movements = client.get_movement_catalog()
                self._movements = [m for m in movements if isinstance(m, dict)] if isinstance(movements, list) else []
                self._loaded_at = time.monotonic()
                self._missing = {}
            return self._movements

    def find(self, client: TonalClient, movement_ids: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
        """These movements' records, keyed by id.

        Tonal's list leaves out some movements its workouts use: archived ones, and ones for another Tonal model.
        Those are looked up one by one, then kept. Any that can't be had are left out of the result.
        """
        wanted = {m for m in movement_ids if isinstance(m, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", m)}
        found = {m["id"]: m for m in self.get(client) if m.get("id") in wanted}
        missing = sorted(wanted - set(found))
        if not missing:
            return found
        with self._lock:
            known = {m: self._missing[m] for m in missing if m in self._missing}
        unknown = [m for m in missing if m not in known]
        if unknown:
            looked_up = self._look_up(client, unknown)
            with self._lock:
                # A movement a member made is theirs alone, so it's used for this request but not kept.
                self._missing.update({k: r for k, r in looked_up.items() if not (r and r.get("customMovement"))})
            known.update(looked_up)
        found.update({k: dict(r, unlisted=True) for k, r in known.items() if r})
        return found

    def with_missing(self, client: TonalClient, movement_ids: Iterable[Any]) -> list:
        """Tonal's list, plus any of these movements it leaves out."""
        listed = self.get(client)
        have = {m.get("id") for m in listed}
        return listed + [m for k, m in self.find(client, movement_ids).items() if k not in have]

    def _look_up(self, client: TonalClient, movement_ids: List[str]) -> Dict[str, Optional[Dict[str, Any]]]:
        found: Dict[str, Optional[Dict[str, Any]]] = {}
        try:
            if self.library_db:
                found.update(self.library_db.saved_movements(movement_ids))
        except DatabaseUnavailable as error:
            logger.warning("Saved movements can't be read: %s", error)
        for movement_id in [m for m in movement_ids if m not in found][:MAX_LOOKUPS]:
            try:
                record = found[movement_id] = fetch_movement(client, movement_id)
                if record and self.library_db:
                    self.library_db.save_movement(record)
            except TonalApiError as error:
                if error.status in (400, 403, 404):
                    found[movement_id] = None
                    continue
                logger.warning("A movement could not be looked up: %s", error.status)
                break   # Tonal is having trouble: the page goes on without these names, and they're tried again later
            except (requests.RequestException, ValueError) as error:
                logger.warning("A movement could not be looked up: %s", type(error).__name__)
                break
            except DatabaseUnavailable as error:
                logger.warning("A movement can't be saved: %s", error)
        return found


def create_app(
        secret_key: Optional[str] = None,
        client_id: Optional[str] = None,
        limiter: Optional[AttemptLimiter] = None,
        catalog: Optional[CatalogCache] = None,
        library: Optional[WorkoutLibrary] = None,
        usage: Optional[UsageLog] = None,
        send_limiter: Optional[AttemptLimiter] = None,
        library_db: Optional[LibraryStore] = None,
) -> FastAPI:
    app = FastAPI(title="TonalPlanner-unofficial", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    def asset(path: str) -> str:
        """A static file's URL tagged with when it last changed, so browsers fetch a new copy after every change."""
        try:
            stamp = int((HERE / "static" / path.lstrip("/")).stat().st_mtime)
        except OSError:
            stamp = 0
        return f"/static/{path.lstrip('/')}?v={stamp:x}"

    templates.env.globals["asset"] = asset
    templates.env.globals["time_left"] = time_left
    codec = SessionCodec(secret_key)
    limiter = limiter or AttemptLimiter()
    # Each send makes a new workout on the user's Tonal account; this stops a stuck button or script from piling up.
    send_limiter = send_limiter or AttemptLimiter(max_attempts=20, window_seconds=600)
    tonal_client_id = client_id if client_id is not None else os.getenv("TONAL_CLIENT_ID")
    catalog = catalog or CatalogCache()
    library = library or WorkoutLibrary(path=default_library_path())
    if usage is None:
        usage_database = default_usage_database()
        usage = UsageLog(usage_database) if usage_database else None
    users = Users(usage) if usage else None
    config = Config(usage.database if usage else None)
    feedback = Feedback(usage.database) if usage else None
    # The Feedback page works signed out (being unable to sign in is worth reporting), so spam is held down by address
    # and, in case it comes from many, for the whole site.
    feedback_limiter = AttemptLimiter(max_attempts=5, window_seconds=600)
    all_feedback_limiter = AttemptLimiter(max_attempts=200, window_seconds=86400)
    line = NewUserLine()
    line_limiter = AttemptLimiter(max_attempts=30, window_seconds=600)   # per address, so nobody can fill the line
    if library_db is None:
        library_database = default_library_database()
        library_db = LibraryStore(library_database) if library_database else None
    catalog.library_db = library_db

    @app.exception_handler(DatabaseUnavailable)
    def database_unavailable(request: Request, error: DatabaseUnavailable):
        """Pages that need the saved library say so; everything read live from Tonal carries on without it."""
        logger.warning("%s", error)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": "library_unavailable"}, status_code=503)
        return error_page(request, 503, "The library isn't available",
                          "The workout library isn't available right now. Please try again in a few minutes.")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        """A page for people who follow a bad link; scripts and files get the plain answer."""
        if error.status_code != 404 or request.url.path.startswith(("/api/", "/static/")):
            return await http_exception_handler(request, error)
        return error_page(request, 404, "Page not found",
                          "There's nothing at this address. The link may be old, or have a typo in it.")

    @app.exception_handler(Exception)
    def server_error(request: Request, error: Exception):
        """Anything unexpected. The error itself still goes to the server's log, never to the page."""
        if request.url.path.startswith("/api/"):
            response = JSONResponse({"error": "server_error"}, status_code=500)
        else:
            response = error_page(request, 500, "Something went wrong",
                                  "That's a problem on our side, not yours. Please try again in a minute.")
        # This answer is sent from outside the middleware that adds these to every other one.
        for name, value in {**SECURITY_HEADERS, "Cache-Control": "no-store"}.items():
            response.headers.setdefault(name, value)
        return response

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/static"):
            response.headers.setdefault("Cache-Control", "no-cache")  # revalidate (a cheap 304) before reuse
        elif request.url.path not in (*PUBLIC_PAGES, "/robots.txt", "/sitemap.xml"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    def current_session(request: Request) -> Optional[Session]:
        return codec.decode(request.cookies.get(COOKIE_NAME))

    def render(request: Request, name: str, status_code: int = 200, **context: Any) -> HTMLResponse:
        context.setdefault("session", current_session(request))
        context.update(links=LINKS, version=__version__, data_version=DATA_VERSION, contact_email=CONTACT_EMAIL)
        return templates.TemplateResponse(request, name, context, status_code=status_code)

    def error_page(request: Request, code: int, heading: str, message: str) -> HTMLResponse:
        return render(request, "error.html", status_code=code, code=code, heading=heading, message=message)

    def set_session_cookie(request: Request, response: Response, session: Session) -> None:
        response.set_cookie(
            COOKIE_NAME,
            codec.encode(session),
            max_age=session.seconds_left,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="lax",
            path="/",
        )

    @app.get("/", response_class=HTMLResponse)
    def splash(request: Request):
        return render(request, "index.html")

    @app.get("/privacy", response_class=HTMLResponse)
    def privacy(request: Request):
        return render(request, "privacy.html")

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        return render(request, "about.html", merged_on=last_merged())

    @app.get("/overview", response_class=HTMLResponse)
    def overview(request: Request):
        return render(request, "overview.html")

    @app.get("/manual", response_class=HTMLResponse)
    def manual(request: Request):
        return render(request, "manual.html")

    @app.get("/releases", response_class=HTMLResponse)
    def release_history(request: Request):
        return render(request, "releases.html", releases=RELEASES)

    @app.get("/tip")
    def tip():
        """On to the tip jar. The links come through here so the server's access log can count them."""
        return RedirectResponse(LINKS["tip_jar"] or "/about", status_code=302)

    # Browsers and iPhones ask for these at the site's root on their own, whatever the page's <link> tags say.
    icons = HERE / "static" / "icons"
    root_icons = {"/favicon.ico": ("favicon.ico", "image/x-icon"),
                  "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
                  "/apple-touch-icon-precomposed.png": ("apple-touch-icon.png", "image/png")}

    def icon_route(name: str, media_type: str):
        def serve():
            return FileResponse(icons / name, media_type=media_type, headers={"Cache-Control": "public, max-age=604800"})
        return serve

    for path, (name, media_type) in root_icons.items():
        app.add_api_route(path, icon_route(name, media_type), methods=["GET"], include_in_schema=False)

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots(request: Request):
        # The public pages may be indexed; everything behind sign-in is no use to a crawler.
        allowed = (*PUBLIC_PAGES, "/login", "/feedback", "/sitemap.xml", "/static/")
        lines = ["User-agent: *"] + ["Allow: " + path + ("$" if path == "/" else "") for path in allowed]
        return "\n".join(lines + ["Disallow: /", "", f"Sitemap: {request.base_url}sitemap.xml", ""])

    @app.get("/sitemap.xml")
    def sitemap(request: Request):
        site = escape(str(request.base_url).rstrip("/"))
        pages = "".join(f"<url><loc>{site}{path}</loc></url>" for path in PUBLIC_PAGES)
        return Response('<?xml version="1.0" encoding="UTF-8"?>\n'
                        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{pages}</urlset>\n',
                        media_type="application/xml")

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request):
        if current_session(request):
            return RedirectResponse("/dashboard", status_code=303)
        return render(request, "login.html", configured=bool(tonal_client_id))

    async def line_limit() -> int:
        if config.due():
            await run_in_threadpool(config.refresh)
        return config.number("new_user_line_at")

    def ask_to_sign_in(email: str, limit: int) -> Tuple[Optional[str], Place]:
        """(their id, let in or a place in line). Only people new to Tonal Planner wait, and only when it's busy. If
        there's no way to tell who's new, everyone's let in."""
        who, known = users.find(email) if users else (None, False)
        return who, Place() if known or not who else line.ask(who, limit)

    @app.post("/api/line")
    async def line_api(request: Request):
        """The sign-in page asks this before it sends the password. {"email"} asks to sign in; {"ticket"} checks on a
        place in line; {"leave"} gives it up. Answers {"go": true}, {"ticket", "ahead"} to wait and check again, or
        {"gone": true} if the place was lost. Async, so a long line doesn't use up the server's request threads."""
        refused = not_from_this_site(request)
        if refused:
            return refused
        try:
            asked = await request.json()
        except ValueError:
            asked = None
        if not isinstance(asked, dict):
            return JSONResponse({"error": "bad_request"}, status_code=400)
        if isinstance(asked.get("leave"), str):
            line.leave(asked["leave"])
            return JSONResponse({"gone": True})
        if isinstance(asked.get("ticket"), str):
            place = line.check(asked["ticket"], await line_limit())
            if place is None:
                return JSONResponse({"gone": True})
        elif isinstance(asked.get("email"), str) and asked["email"].strip():
            if not line_limiter.allow(request.client.host if request.client else "unknown"):
                return JSONResponse({"error": "too_many"}, status_code=429)
            _, place = await run_in_threadpool(ask_to_sign_in, asked["email"], await line_limit())
        else:
            return JSONResponse({"error": "bad_request"}, status_code=400)
        return JSONResponse({"go": True} if place.let_in else {"ticket": place.ticket, "ahead": place.ahead})

    @app.post("/login", response_class=HTMLResponse)
    def login(request: Request, background: BackgroundTasks, email: str = Form(...), password: str = Form(...)):
        email = email.strip()

        def fail(message: str, status_code: int) -> HTMLResponse:
            # The password is never sent back to the page; only the email is refilled.
            return render(request, "login.html", status_code=status_code, error=message, email=email,
                          configured=bool(tonal_client_id))

        if not tonal_client_id:
            return fail("This Tonal Planner server isn't set up for sign-in yet (TONAL_CLIENT_ID is missing).", 503)
        if not limiter.allow(request.client.host if request.client else "unknown"):
            return fail("Too many sign-in attempts. Please wait a few minutes and try again.", 429)

        # The page has normally asked already and waited its turn. This is for one that couldn't (no JavaScript, say).
        if config.due():
            config.refresh()
        who, place = ask_to_sign_in(email, config.number("new_user_line_at"))
        if not place.let_in:
            return fail("We're seeing a lot of new users today, so we're letting people in only a few at a time. "
                        "Please try again in a minute.", 503)
        if who:
            line.hold(who, SIGN_IN_SECONDS)   # kept if this fails, so a mistyped password doesn't mean waiting again

        # The password goes to Tonal's sign-in and nowhere else. offline_access=False means
        # Tonal sends back only a short-lived ID token, never a long-lived refresh token.
        client = TonalClient(email=email, password=password, client_id=tonal_client_id, offline_access=False)
        try:
            client.login()
            profile = client.get_profile()
            session = Session(
                token=client.id_token,
                user_id=client.user_id,
                first_name=str(profile.get("firstName") or "").strip() or "there",
                expires_at=client.token_expires_at,
            )
        except TonalAuthError:
            return fail("Tonal didn't accept that email and password.", 401)
        except requests.RequestException as error:
            logger.warning("Sign-in could not reach Tonal: %s", type(error).__name__)
            return fail("We couldn't reach Tonal just now. Please try again in a minute.", 502)
        finally:
            client.password = None
            client.close()
            del password

        user = users.signed_in(email, session.first_name) if users else None
        if user:
            session.email_hash, session.display_name = user.email_hash, user.display_name
            session.save_local_history = user.save_local_history
            session.privacy_notice = user.privacy_seen < PRIVACY_VERSION

        if who:
            line.hold(who, HOLD_SECONDS)   # until the dashboard asks for their history

        response = RedirectResponse("/dashboard", status_code=303)
        set_session_cookie(request, response, session)
        if usage:
            background.add_task(log_sign_in, session, email)
        if library_db:
            # The day's first sign-in lends its session to refreshing the shared workout library.
            try:
                library_db.daily_sync(lambda: client_for(session))
            except DatabaseUnavailable as error:
                logger.warning("Signed in without refreshing the library: %s", error)
        return response

    def log_sign_in(session: Session, email: str) -> None:
        """Runs after the redirect is sent, so sign-in isn't slowed by the extra Tonal read."""
        workouts = None
        client = client_for(session)
        try:
            statistics = client.get_statistics()
            workouts = ((statistics or {}).get("workouts") or {}).get("total") if isinstance(statistics, dict) else None
        except (TonalAuthError, requests.RequestException, TonalApiError, ValueError) as error:
            logger.info("Sign-in logged without a workout count: %s", type(error).__name__)
        finally:
            client.close()
        usage.record(email, workouts)

    @app.post("/logout")
    def logout():
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)

        client = client_for(session)
        stats: Dict[str, Any] = {}
        try:
            stats = summarize(client.get_statistics(), client.get_current_streak())
            daily = optional_list(client.get_daily_metrics, "Daily totals", PREDICTION_DAYS)
            stats["last_volume"] = last_day_volume(daily)
            stats["prediction"] = predict_milestone(stats.get("volume"), daily, date.today())
            stats["reached"] = milestone_reached(stats.get("volume"), daily, date.today())
        except TonalAuthError:
            return signed_out()
        except requests.RequestException as error:
            logger.warning("Dashboard could not load stats: %s", type(error).__name__)
        finally:
            client.close()

        return render(request, "dashboard.html", session=session, stats=stats, duration=format_duration,
                      latest_release=RELEASES[0])

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "settings.html", session=session, available=bool(users), max_name=MAX_NAME)

    def not_from_this_site(request: Request) -> Optional[JSONResponse]:
        """Only this site's own pages may change things: a JSON body plus a same-origin check (the cookie is
        SameSite=Lax too)."""
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"error": "bad_origin"}, status_code=403)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"error": "json_only"}, status_code=415)
        return None

    @app.get("/feedback", response_class=HTMLResponse)
    def feedback_page(request: Request):
        """The links here say which page they were on (?from=/library), to fill in the form's page link."""
        path = request.query_params.get("from", "")
        ours = path.startswith("/") and not path.startswith("//") and path != "/feedback"
        page = (str(request.base_url).rstrip("/") + path)[:MAX_PAGE] if ours else ""
        return render(request, "feedback.html", available=bool(feedback), kinds=KINDS, page=page,
                      max_headline=MAX_HEADLINE, max_details=MAX_DETAILS, max_page=MAX_PAGE, max_email=MAX_EMAIL)

    @app.post("/api/feedback")
    async def send_feedback(request: Request):
        refused = not_from_this_site(request)
        if refused:
            return refused
        instead = f"Please try again in a few minutes, or email {CONTACT_EMAIL}."
        if not feedback:
            return JSONResponse({"error": "unavailable", "message": f"This form isn't available here. Please email "
                                 f"{CONTACT_EMAIL} instead."}, status_code=503)
        try:
            sent = await request.json()
            if not isinstance(sent, dict):
                raise ValueError("That message couldn't be read. Reload the page and try again.")
            if sent.get("website"):   # the hidden box only spam scripts fill in; don't tell them it didn't work
                return JSONResponse({"sent": True})
            message = clean_message(sent)
        except ValueError as error:
            text = str(error) if type(error) is ValueError else "That message couldn't be read."
            return JSONResponse({"error": "bad_message", "message": text}, status_code=400)
        if not (feedback_limiter.allow(request.client.host if request.client else "unknown")
                and all_feedback_limiter.allow("everyone")):
            return JSONResponse({"error": "too_many", "message": f"That's a lot of messages at once. {instead}"},
                                status_code=429)
        try:
            await run_in_threadpool(feedback.save, message)
        except feedback.database.errors as error:
            logger.warning("Feedback could not be saved to %s: %s", feedback.database, error)
            return JSONResponse({"error": "unavailable", "message": f"Your message couldn't be saved. {instead}"},
                                status_code=503)
        return JSONResponse({"sent": True})

    def save_user(request: Request, session: Session, save, *args) -> Response:
        """Saves to the user's row, then sends the cookie again so this browser's pages follow it at once."""
        try:
            save(session.email_hash, *args)
        except users.database.errors as error:
            logger.warning("Settings could not be saved to %s: %s", users.database, error)
            return JSONResponse({"error": "unavailable", "message": "Your settings couldn't be saved just now. "
                                 "Please try again in a few minutes."}, status_code=503)
        response = JSONResponse({"displayName": session.name, "saveLocalHistory": session.save_local_history})
        set_session_cookie(request, response, session)
        return response

    @app.post("/api/settings")
    async def save_settings(request: Request):
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        refused = not_from_this_site(request)
        if refused:
            return refused
        if not users or not session.email_hash:
            return JSONResponse({"error": "unavailable", "message": "Settings aren't available for this sign-in. "
                                 "Sign out and in again, then try once more."}, status_code=503)
        try:
            wanted = await request.json()
            if not isinstance(wanted, dict) or not isinstance(wanted.get("saveLocalHistory"), bool):
                raise ValueError("Those settings couldn't be read. Reload the page and try again.")
            # An empty name goes back to the one Tonal has.
            session.display_name = clean_name(wanted.get("displayName")) or session.first_name
        except ValueError as error:
            message = str(error) if type(error) is ValueError else "Those settings couldn't be read."
            return JSONResponse({"error": "bad_settings", "message": message}, status_code=400)
        session.save_local_history = wanted["saveLocalHistory"]
        return await run_in_threadpool(save_user, request, session, users.save, session.display_name,
                                       session.save_local_history)

    @app.post("/api/privacy-notice-seen")
    def privacy_notice_seen(request: Request):
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        refused = not_from_this_site(request)
        if refused:
            return refused
        session.privacy_notice = False
        if not users or not session.email_hash:
            return JSONResponse({"error": "unavailable"}, status_code=503)
        return save_user(request, session, users.privacy_notice_seen)

    def signed_out() -> RedirectResponse:
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    def client_for(session: Session) -> TonalClient:
        return TonalClient.from_token(session.token, user_id=session.user_id, client_id=tonal_client_id)

    @app.get("/movements", response_class=HTMLResponse)
    def movements_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "movements.html", session=session)

    @app.get("/movements/{movement_id}", response_class=HTMLResponse)
    def movement_page(request: Request, movement_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)

        client = client_for(session)
        movement: Optional[Dict[str, Any]] = None
        load_error = False
        try:
            found = catalog.find(client, [movement_id]).get(movement_id)
            movement = movement_details(found) if found else None
        except TonalAuthError:
            return signed_out()
        except requests.RequestException as error:
            logger.warning("Movement page could not load the catalog: %s", type(error).__name__)
            load_error = True
        finally:
            client.close()

        if movement is None and not load_error:
            return render(request, "movement.html", status_code=404, session=session, movement=None,
                          movement_id=movement_id, load_error=False)
        return render(request, "movement.html", session=session, movement=movement,
                      movement_id=movement_id, load_error=load_error)

    @app.get("/api/strength-score")
    def strength_score(request: Request):
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)

        client = client_for(session)

        def optional(label, call):
            try:
                return call()
            except TonalAuthError:
                raise
            except (requests.RequestException, TonalApiError, ValueError) as error:
                logger.warning("%s could not load: %s", label, type(error).__name__)
                return None

        try:
            history = client.get_strength_history()   # pytonal asks for the whole history by default
            current = optional("Current strength score", client.get_strength_scores)
            user = optional("Profile", client.get_user) or {}
            benchmarks = {"all": shape_distribution(optional("Benchmark", client.get_strength_distribution))}
            for gender in ("Male", "Female"):
                benchmarks[gender] = shape_distribution(optional(
                    gender + " benchmark", lambda g=gender: client.get_strength_distribution(gender=g)))
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except (requests.RequestException, TonalApiError) as error:
            logger.warning("Strength score could not reach Tonal: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
        finally:
            client.close()

        return {
            "columns": HISTORY_COLUMNS,
            "history": shape_history(history if isinstance(history, list) else []),
            "current": shape_current(current if isinstance(current, list) else []),
            "benchmarks": benchmarks,
            "gender": gender_label(user.get("gender")),
        }

    history_slots = asyncio.BoundedSemaphore(HISTORY_LOADS_AT_ONCE)
    history_build_lock = threading.Lock()

    @app.get("/api/movement-history")
    async def movement_history(request: Request):
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        # Async, so people waiting their turn don't hold any of the server's 40 request threads: with those used up,
        # every page stops for everyone.
        with line.loading(session.email_hash or session.user_id):
            async with history_slots:
                return await run_in_threadpool(load_history, session)

    def reading_tonal(session: Session, how_many: int, what: str, read) -> Any:
        """read(clients)'s result, or the error response to send. Each independent read gets its own client (its own
        connection pool) so they can run at once."""
        clients = [client_for(session) for _ in range(how_many)]
        try:
            return read(clients)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except requests.RequestException as error:
            logger.warning("%s could not reach Tonal: %s", what, type(error).__name__)
            return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
        finally:
            for each in clients:
                each.close()

    def load_history(session: Session) -> Response:
        missed: List[str] = []

        def read(clients):
            # Only the program and coach names wait, since they need the workouts first.
            with ThreadPoolExecutor(max_workers=len(clients)) as pool:
                movements_job = pool.submit(catalog.get, clients[0])
                activities_job = pool.submit(all_workout_activities, clients[1])
                summaries_job = pool.submit(all_workout_summaries, clients[2], missed=missed)
                # get_all_activities is newer than some pytonal installs; without it, names just stay off.
                feed_job = pool.submit(optional_list, getattr(clients[3], "get_all_activities", list),
                                       "Program and coach names", missed=missed)
                custom_job = pool.submit(optional_list, all_custom_workouts, "Custom workouts", clients[4], missed=missed)
                movements_job.result()   # kept by the catalog, for with_missing below
                activities = activities_job.result()
                summaries, feed = summaries_job.result(), feed_job.result()
                custom_ids = [w.get("id") for w in custom_job.result()]
            movements = catalog.with_missing(clients[0], movements_done(activities))
            names = library.labels(clients[0], guided_workout_ids(activities, summaries, custom_ids))
            return activities, movements, summaries, feed, custom_ids, names

        found = reading_tonal(session, 5, "Movement history", read)
        if isinstance(found, Response):
            return found
        # One build at a time: it's all processor work, so overlapping ones would finish no sooner and need more memory.
        with history_build_lock:
            history = build_movement_history(*found)
            history["userId"] = session.user_id
            # For the browser's copy and /api/history-update. Left out if something's missing, so that copy isn't kept.
            activities = found[0]
            if not missed:
                history["check"] = {"count": len(activities), "last": activity_mark(activities[-1]) if activities else ""}
            # Made into a response here because FastAPI would first copy the whole history, piece by piece.
            return JSONResponse(history)

    @app.get("/api/history-update")
    def history_update(request: Request, count: int, last: str = ""):
        """What a saved history (its "check" values) is missing: {"current": true} for nothing, the new workouts to
        add to it ("added" says how many), or {"full": true} when it can't just be added to and has to be read again.

        Tonal lists workouts oldest first, so the list from the last one saved has that one, then any new ones. If
        something else is there, a workout earlier in the list was added, deleted or changed.
        """
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        missed: List[str] = []

        def read(clients):
            activities = _entries(clients[0].get_workout_activities(offset=max(0, count - 1), limit=UPDATE_PAGE))
            if count <= 0:
                return {"full": True} if activities else {"current": True}
            if not activities or activity_mark(activities[0]) != last or len(activities) >= UPDATE_PAGE:
                return {"full": True}
            new = activities[1:]
            if not new:
                return {"current": True}
            # The newest page of each list is enough: there are fewer new workouts than that.
            with ThreadPoolExecutor(max_workers=len(clients)) as pool:
                movements_job = pool.submit(catalog.get, clients[0])
                summaries_job = pool.submit(optional_list, clients[1].get_workout_summaries, "Workout names",
                                            0, SUMMARY_PAGE, missed=missed)
                feed_job = pool.submit(optional_list, getattr(clients[2], "get_activities", list),
                                       "Program and coach names", missed=missed)
                custom_job = pool.submit(optional_list, all_custom_workouts, "Custom workouts", clients[3], missed=missed)
                movements_job.result()   # kept by the catalog, for with_missing below
                summaries, feed = summaries_job.result(), feed_job.result()
                custom_ids = [w.get("id") for w in custom_job.result()]
            movements = catalog.with_missing(clients[0], movements_done(new))
            names = library.labels(clients[0], guided_workout_ids(new, summaries, custom_ids))
            update = build_movement_history(new, movements, summaries, feed, custom_ids, names, only_new=True)
            update.update(userId=session.user_id, added=len(new))
            if not missed:
                update["check"] = {"count": count + len(new), "last": activity_mark(new[-1])}
            return update

        found = reading_tonal(session, 4, "The check for new workouts", read)
        return found if isinstance(found, Response) else JSONResponse(found)

    @app.get("/workouts", response_class=HTMLResponse)
    def workouts_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "workouts.html", session=session)

    @app.get("/library", response_class=HTMLResponse)
    def library_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "library.html", session=session)

    library_json: Dict[str, Any] = {"version": None, "body": b""}
    library_json_lock = threading.Lock()

    @app.get("/api/library")
    def library_api(request: Request):
        """Tonal's whole workout library from the saved copy: no Tonal calls.

        It's about 4 MB and the same for everyone, so it's built once and kept until the library changes.
        """
        if not current_session(request):
            return JSONResponse({"error": "signed_out"}, status_code=401)
        if not library_db:
            return {"workouts": [], "status": None}
        with library_json_lock:
            version = library_db.version   # read first: a change during the build means building again next time
            if library_json["version"] != version:
                body = JSONResponse({"workouts": library_db.browse(), "status": library_db.status(),
                                     "movementNames": library_db.movement_names()}).body
                library_json.update(version=version, body=body)
            return Response(library_json["body"], media_type="application/json")

    @app.get("/api/library-movement-counts")
    def library_movement_counts_api(request: Request):
        """How many library workouts (and programs) use each movement, from the saved copy: no Tonal calls."""
        if not current_session(request):
            return JSONResponse({"error": "signed_out"}, status_code=401)
        return {"counts": library_db.movement_counts() if library_db else {}}

    # ---- Daily Lift: Tonal's workout built for you each day ----
    # Tonal rebuilds it every day under the same workout ID, so it's never saved in the library: it's read from Tonal
    # when needed and kept in memory for a few minutes, so the dashboard and its plan page share one request.
    daily_lifts: Dict[Any, Any] = {}
    daily_lifts_lock = threading.Lock()

    def daily_lift_record(client: TonalClient, user_id: str, workout_id: str) -> Optional[Dict[str, Any]]:
        """Today's Daily Lift record (with its sets), or None if that ID isn't this user's Daily Lift."""
        key = (user_id, workout_id)
        now = time.monotonic()
        with daily_lifts_lock:
            for k in [k for k, (at, _) in daily_lifts.items() if now - at > DAILY_LIFT_SECONDS]:
                del daily_lifts[k]
            if key in daily_lifts:
                return daily_lifts[key][1]
        record = client.get_library_workout(workout_id)
        if not isinstance(record, dict) or record.get("type") != "DailyLift":
            return None
        with daily_lifts_lock:
            daily_lifts[key] = (now, record)
        return record

    def daily_lift_info(record: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": record.get("id"), "title": record.get("title") or "Daily Lift", "program": None,
                "programId": None, "week": None, "day": None, "coach": "Built for you by Tonal",
                "level": (record.get("level") or "").title() or None, "duration": record.get("duration"),
                "type": "Daily Lift", "targetArea": record.get("targetArea"), "dailyLift": True}

    @app.get("/daily-lift/{workout_id}", response_class=HTMLResponse)
    def daily_lift_page(request: Request, workout_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        placeholder = {"title": "Daily Lift", "coach": "Built for you by Tonal", "type": "Daily Lift", "dailyLift": True}
        return render(request, "library_workout.html", session=session, workout=placeholder, workout_id=workout_id,
                      back=plan_back_link(request.query_params.get("from"), None, request.query_params.get("activity")),
                      plan_api="/api/daily-lift/" + quote(workout_id, safe=""))

    @app.get("/api/daily-lift/{workout_id}")
    def daily_lift_api(request: Request, workout_id: str):
        """Today's Daily Lift, shaped like a library workout for Plan Workout (one request, shared with Up next)."""
        session = current_session(request)

        def load(client):
            try:
                record = daily_lift_record(client, session.user_id if session else "", workout_id)
            except (requests.RequestException, TonalApiError) as error:
                logger.warning("Daily Lift could not be read: %s", type(error).__name__)
                return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
            if record is None:
                return JSONResponse({"error": "not_found"}, status_code=404)
            sets = [s for s in record.get("sets") or [] if isinstance(s, dict)]
            wanted = {s.get("movementId") for s in sets}
            movements = {k: builder_movement(m) for k, m in catalog.find(client, wanted).items()}
            return {"workout": daily_lift_info(record), "blocks": plan_blocks(sets, movements)}
        return catalog_json(request, load)

    # ---- Your custom workouts: read from Tonal (they're yours alone, so never saved in the shared library) ----
    customs_cache: Dict[str, Any] = {}
    customs_lock = threading.Lock()

    def customs_for(client: TonalClient, user_id: str) -> List[Dict[str, Any]]:
        """Every custom workout of this user, kept in memory for a few minutes (one request per 100 customs)."""
        now = time.monotonic()
        with customs_lock:
            hit = customs_cache.get(user_id)
            if hit and now - hit[0] < CUSTOMS_SECONDS:
                return hit[1]
        customs = [c for c in all_custom_workouts(client) if isinstance(c, dict) and c.get("id")]
        with customs_lock:
            customs_cache[user_id] = (now, customs)
        return customs

    def forget_customs(user_id: str) -> None:
        with customs_lock:
            customs_cache.pop(user_id, None)

    def custom_row(c: Dict[str, Any]) -> Dict[str, Any]:
        """A custom, shaped like a library row."""
        return {"id": c["id"], "title": c.get("title") or "Custom", "program": None, "programId": None,
                "week": None, "day": None, "coachId": None, "coach": None, "level": None, "type": "Custom",
                "duration": c.get("duration"), "released": str(c.get("createdAt") or "")[:10] or None,
                "targetArea": c.get("targetArea"), "custom": True,
                "movements": [m for m in c.get("movementIds") or [] if isinstance(m, str)]}

    @app.get("/api/customs")
    def customs_api(request: Request):
        """The user's custom workouts as library rows, for the Library's "Your customs"."""
        session = current_session(request)

        def load(client):
            try:
                customs = customs_for(client, session.user_id if session else "")
            except (requests.RequestException, TonalApiError) as error:
                logger.warning("Customs could not be read: %s", type(error).__name__)
                return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
            return {"workouts": [custom_row(c) for c in customs]}
        return catalog_json(request, load)

    @app.get("/customs/{workout_id}", response_class=HTMLResponse)
    def custom_plan_page(request: Request, workout_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        placeholder = {"title": "Your custom", "coach": "Your custom", "custom": True}
        return render(request, "library_workout.html", session=session, workout=placeholder, workout_id=workout_id,
                      back=plan_back_link(request.query_params.get("from"), None, request.query_params.get("activity")),
                      plan_api="/api/customs/" + quote(workout_id, safe=""))

    @app.get("/api/customs/{workout_id}")
    def custom_plan_api(request: Request, workout_id: str):
        """One of the user's customs with its sets, shaped like a library workout for Plan Workout (one request)."""
        session = current_session(request)

        def load(client):
            try:
                record = client.get_custom_workout(workout_id)
            except TonalApiError as error:
                if error.status in (400, 403, 404):
                    return JSONResponse({"error": "not_found"}, status_code=404)
                logger.warning("Custom could not be read: %s", error.status)
                return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
            except requests.RequestException as error:
                logger.warning("Custom could not be read: %s", type(error).__name__)
                return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
            if not isinstance(record, dict) or record.get("userId") != (session.user_id if session else None):
                return JSONResponse({"error": "not_found"}, status_code=404)
            sets = [s for s in record.get("sets") or [] if isinstance(s, dict)]
            wanted = {s.get("movementId") for s in sets}
            movements = {k: builder_movement(m) for k, m in catalog.find(client, wanted).items()}
            info = {"id": record.get("id"), "title": record.get("title") or "Custom", "program": None,
                    "programId": None, "week": None, "day": None, "coach": "Your custom", "level": None,
                    "duration": record.get("duration"), "type": None, "targetArea": record.get("targetArea"),
                    "custom": True}
            return {"workout": info, "blocks": plan_blocks(sets, movements)}
        return catalog_json(request, load)

    @app.post("/api/customs/{workout_id}/delete")
    async def delete_custom(request: Request, workout_id: str):
        """Permanently deletes one of the user's customs from Tonal (their workout history keeps what they did)."""
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"error": "bad_origin"}, status_code=403)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"error": "json_only"}, status_code=415)
        if not send_limiter.allow(session.user_id):
            return JSONResponse({"error": "too_many", "message": "That's a lot of changes in a few minutes. "
                                 "Wait a bit and try again."}, status_code=429)
        client = client_for(session)
        try:
            # Only a custom in this user's own list (read fresh), never anything else by ID.
            forget_customs(session.user_id)
            if not any(c["id"] == workout_id for c in customs_for(client, session.user_id)):
                return JSONResponse({"error": "not_found", "message": "That custom isn't in your Custom Workouts "
                                     "on Tonal."}, status_code=404)
            client.delete_custom_workout(workout_id)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except TonalApiError as error:
            logger.warning("Tonal refused to delete a custom: %s", error.status)
            return JSONResponse({"error": "tonal_refused", "message": "Tonal didn't delete it (" + str(error.status) +
                                 "). It's still in your Custom Workouts."}, status_code=502)
        except requests.RequestException as error:
            logger.warning("Custom delete could not reach Tonal: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unreachable", "message": "We couldn't reach Tonal. Check your "
                                 "Custom Workouts on Tonal before trying again."}, status_code=502)
        finally:
            forget_customs(session.user_id)
            client.close()
        logger.info("Custom workout deleted")
        return {"status": "deleted"}

    @app.post("/api/customs/delete")
    async def delete_customs(request: Request):
        """Deletes several of the user's customs from Tonal at once (Library, Your customs): {ids: [...]}.

        Tonal has no batch delete, so it's one request per custom, a moment apart. Only IDs in the user's own list
        (read fresh) are deleted; the answer says which were deleted and which weren't, and why.
        """
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"error": "bad_origin"}, status_code=403)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"error": "json_only"}, status_code=415)
        try:
            body = await request.json()
        except ValueError:
            body = None
        ids = body.get("ids") if isinstance(body, dict) else None
        if (not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids)):
            return JSONResponse({"error": "bad_request", "message": "Pick the customs to delete."}, status_code=400)
        ids = list(dict.fromkeys(ids))
        if len(ids) > MAX_BATCH_DELETE:
            return JSONResponse({"error": "too_many_ids", "message": "Delete up to " + str(MAX_BATCH_DELETE) +
                                 " customs at a time."}, status_code=400)
        if not send_limiter.allow(session.user_id):
            return JSONResponse({"error": "too_many", "message": "That's a lot of changes in a few minutes. "
                                 "Wait a bit and try again."}, status_code=429)

        def work():
            client = client_for(session)
            deleted, failed = [], []
            try:
                forget_customs(session.user_id)
                mine = {c["id"]: c for c in customs_for(client, session.user_id)}
                for n, workout_id in enumerate(ids):
                    title = (mine.get(workout_id) or {}).get("title") or "A custom"
                    if workout_id not in mine:
                        failed.append({"id": workout_id, "title": title, "message": "not in your Custom Workouts"})
                        continue
                    if n:
                        batch_pause(BATCH_DELETE_PAUSE)
                    try:
                        client.delete_custom_workout(workout_id)
                        deleted.append(workout_id)
                    except TonalApiError as error:
                        failed.append({"id": workout_id, "title": title, "message": "Tonal refused (" + str(error.status) + ")"})
                    except requests.RequestException:
                        failed.append({"id": workout_id, "title": title, "message": "couldn't reach Tonal"})
            finally:
                forget_customs(session.user_id)
                client.close()
            return deleted, failed

        try:
            deleted, failed = await run_in_threadpool(work)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except (requests.RequestException, TonalApiError) as error:
            logger.warning("Batch delete could not read customs: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unreachable", "message": "We couldn't reach Tonal, so nothing was "
                                 "deleted. Try again in a minute."}, status_code=502)
        logger.info("Customs deleted in a batch: %d, %d not", len(deleted), len(failed))
        return {"deleted": deleted, "failed": failed}

    @app.get("/library/{workout_id}", response_class=HTMLResponse)
    def library_workout_page(request: Request, workout_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        info = library_db.workout(workout_id) if library_db else None
        back = plan_back_link(request.query_params.get("from"), info, request.query_params.get("activity"))
        if not info:
            return render(request, "library_workout.html", status_code=404, session=session, workout=None,
                          workout_id=workout_id, back=back)
        return render(request, "library_workout.html", session=session, workout=info, workout_id=workout_id,
                      back=back)

    @app.get("/api/library/{workout_id}")
    def library_workout_api(request: Request, workout_id: str):
        """A library workout's blocks and sets for Plan Workout. Its sets come from Tonal the first time (one call)."""
        info = library_db.workout(workout_id) if library_db else None

        def load(client):
            if not info:
                return JSONResponse({"error": "not_found"}, status_code=404)
            sets = library_db.sets_for(client, workout_id)
            if sets is None:
                return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
            wanted = {s.get("movementId") for s in sets if isinstance(s, dict)}
            movements = {k: builder_movement(m) for k, m in catalog.find(client, wanted).items()}
            fresh = library_db.workout(workout_id) or info   # the sets fetch can fill in its title and time
            return {"workout": fresh, "blocks": plan_blocks(sets, movements)}
        return catalog_json(request, load)

    @app.get("/strength", response_class=HTMLResponse)
    def strength_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "strength.html", session=session)

    @app.get("/balance", response_class=HTMLResponse)
    def balance_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "balance.html", session=session)

    @app.get("/volume", response_class=HTMLResponse)
    def volume_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "volume.html", session=session)

    @app.get("/api/volume-total")
    def volume_total(request: Request):
        """Tonal's lifetime volume and the projection to the next milestone (two quick requests)."""
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)

        client = client_for(session)
        try:
            statistics = client.get_statistics()
            daily = optional_list(client.get_daily_metrics, "Daily totals", PREDICTION_DAYS)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except (requests.RequestException, TonalApiError) as error:
            logger.warning("Volume total could not reach Tonal: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unavailable"}, status_code=502)
        finally:
            client.close()

        total = summarize(statistics, {}).get("volume")
        if not isinstance(total, (int, float)) or total < 0:
            return {"total": None, "step": None, "prediction": None}
        step = milestone_step(total)
        prediction = predict_milestone(total, daily, date.today(), step=step)
        if prediction and prediction.get("date"):
            prediction["date"] = prediction["date"].isoformat()
        return {"total": round(total), "step": step, "prediction": prediction}

    @app.get("/calendar", response_class=HTMLResponse)
    def calendar_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "calendar.html", session=session)

    @app.get("/coaches", response_class=HTMLResponse)
    def coaches_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "coaches.html", session=session)

    @app.get("/coaches/{coach_id}", response_class=HTMLResponse)
    def coach_page(request: Request, coach_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        client = client_for(session)
        try:
            coach = library.coaches(client).get(coach_id)
        except TonalAuthError:
            return signed_out()
        finally:
            client.close()
        return render(request, "coach.html", status_code=200 if coach else 404, session=session,
                      coach=coach, coach_id=coach_id)

    @app.get("/programs", response_class=HTMLResponse)
    def programs_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "programs.html", session=session)

    @app.get("/programs/{program_id}", response_class=HTMLResponse)
    def program_page(request: Request, program_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        client = client_for(session)
        try:
            program = library.programs(client, [program_id]).get(program_id)
            coaches = library.coaches(client) if program else {}
        except TonalAuthError:
            return signed_out()
        finally:
            client.close()
        program_coaches = [coaches[c] for c in (program or {}).get("coachIds", []) if c in coaches]
        return render(request, "program.html", status_code=200 if program else 404, session=session,
                      program=program, program_id=program_id, coaches=program_coaches)

    def catalog_json(request: Request, load):
        """Tonal catalog records as JSON, for pages that join them with the history in the browser."""
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        client = client_for(session)
        try:
            return load(client)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        finally:
            client.close()

    @app.get("/api/up-next")
    def up_next_api(request: Request, today: str = ""):
        """The next planned workouts on the user's Tonal calendar (one calendar call), with library details."""
        try:
            start = date.fromisoformat(today)   # the browser's own date, so "today" is the user's today
        except ValueError:
            start = date.today()

        session = current_session(request)

        def load(client):
            try:
                calendar = client.get_calendar(start, start + timedelta(days=UP_NEXT_DAYS))
            except (requests.RequestException, TonalApiError) as error:
                logger.warning("Up next could not read the calendar: %s", type(error).__name__)
                return JSONResponse({"error": "calendar"}, status_code=502)
            planned = planned_workouts(calendar, start.isoformat(), limit=UP_NEXT_COUNT)
            try:
                details = library_db.cards(p["workoutId"] for p in planned) if library_db else {}
            except DatabaseUnavailable as error:
                logger.warning("Up next is shown without library details: %s", error)
                details = {}
            for item in planned:
                if item["dailyLift"]:
                    try:
                        record = daily_lift_record(client, session.user_id if session else "", item["workoutId"])
                    except (requests.RequestException, TonalApiError) as error:
                        logger.warning("Up next could not read the Daily Lift: %s", type(error).__name__)
                        record = None
                    if record:
                        info = daily_lift_info(record)
                        details[item["workoutId"]] = {
                            "coach": info["coach"], "level": info["level"], "type": info["type"],
                            "description": record.get("shortDescription") or record.get("description") or None,
                            "week": None, "day": None, "program": None, "duration": info["duration"],
                            "targetArea": info["targetArea"],
                            "movementIds": [m for m in record.get("movementIds") or [] if isinstance(m, str)],
                            "href": "/daily-lift/" + quote(item["workoutId"], safe="") + "?from=dashboard"}
            if any(item["custom"] for item in planned):
                try:
                    mine = {c["id"]: c for c in customs_for(client, session.user_id if session else "")}
                except (requests.RequestException, TonalApiError) as error:
                    logger.warning("Up next could not read customs: %s", type(error).__name__)
                    mine = {}
                for item in planned:
                    c = mine.get(item["workoutId"]) if item["custom"] else None
                    if c:
                        row = custom_row(c)
                        details[item["workoutId"]] = {
                            "coach": None, "level": None, "type": "Custom", "description": None, "week": None,
                            "day": None, "program": None, "duration": row["duration"], "targetArea": row["targetArea"],
                            "movementIds": row["movements"],
                            "href": "/customs/" + quote(item["workoutId"], safe="") + "?from=dashboard"}
            wanted = {m for d in details.values() for m in d["movementIds"]}
            names = {k: m.get("name") for k, m in catalog.find(client, wanted).items()} if wanted else {}
            for item in planned:
                info = details.get(item["workoutId"])
                item["inLibrary"] = bool(info) and not item["dailyLift"] and not item["custom"]
                if info:
                    item["href"] = info.get("href") or "/library/" + quote(item["workoutId"], safe="") + "?from=dashboard"
                    item.update({k: info[k] for k in ("coach", "level", "type", "description", "week", "day")})
                    item["program"] = item["program"] or info["program"]
                    item["duration"] = item["duration"] or info["duration"]
                    item["targetArea"] = item["targetArea"] or info["targetArea"]
                    item["movements"] = [names[m] for m in info["movementIds"] if names.get(m)]
            return {"workouts": planned}

        return catalog_json(request, load)

    @app.get("/api/coaches")
    def coaches_api(request: Request):
        return catalog_json(request, lambda client: {"coaches": library.coaches(client)})

    @app.get("/api/programs")
    def programs_api(request: Request, ids: str = ""):
        wanted = [i for i in ids.split(",") if i][:MAX_PROGRAMS_PER_REQUEST]
        return catalog_json(request, lambda client: {"programs": library.programs(client, wanted)})

    @app.get("/custom", response_class=HTMLResponse)
    def custom_page(request: Request):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)
        return render(request, "custom.html", session=session)

    @app.get("/api/movement-catalog")
    def movement_catalog_api(request: Request):
        def load(client: TonalClient) -> dict:
            movements = [builder_movement(m) for m in catalog.get(client) if m.get("id")]
            return {"movements": sorted(movements, key=lambda m: m["name"].casefold())}
        try:
            return catalog_json(request, load)
        except requests.RequestException as error:
            logger.warning("Movement catalog could not reach Tonal: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unreachable"}, status_code=502)

    @app.post("/api/custom/send")
    async def send_custom(request: Request):
        """Saves the builder's draft to the user's Tonal account: a new custom, or over one of theirs (replaceId)."""
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        refused = not_from_this_site(request)
        if refused:
            return refused
        try:
            draft = await request.json()
        except ValueError:
            return JSONResponse({"error": "bad_draft", "message": "That custom couldn't be read."}, status_code=400)

        client = client_for(session)
        replace_id = None
        try:
            title = clean_title(draft.get("title") if isinstance(draft, dict) else None)
            blocks = draft_blocks(draft, catalog.get(client))
            sets = build_workout_sets(blocks, catalog.get(client))
            if not send_limiter.allow(session.user_id):
                return JSONResponse({"error": "too_many", "message": "That's a lot of sends in a few minutes. "
                                     "Wait a bit and try again."}, status_code=429)
            replace_id = draft.get("replaceId") if isinstance(draft, dict) else None
            if replace_id is not None and (not isinstance(replace_id, str) or not replace_id.strip()):
                raise DraftError("That custom couldn't be read. Reload the page and try again.")
            if replace_id:
                # Keeps its ID, so it stays on the calendar. pytonal checks it's one of this user's customs.
                client.update_custom_workout(replace_id, sets, title=title)
                created = {"id": replace_id}
            else:
                created = client.create_custom_workout(title, sets)
            forget_customs(session.user_id)
        except ValueError as error:
            if replace_id and not isinstance(error, DraftError) and "No custom workout" in str(error):
                return JSONResponse({"error": "not_yours", "message": "That custom isn't in your Custom Workouts "
                                     "on Tonal any more. Save it as a new custom instead."}, status_code=400)
            return JSONResponse({"error": "bad_draft", "message": str(error)}, status_code=400)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except TonalApiError as error:
            logger.warning("Tonal refused a custom workout: %s %s", error.status, (error.body or "")[:300])
            return JSONResponse({"error": "tonal_refused", "status": error.status, "detail": (error.body or "")[:300],
                                 "message": "Tonal didn't accept this custom (" + str(error.status) + ")."},
                                status_code=502)
        except requests.RequestException as error:
            logger.warning("Custom workout could not reach Tonal: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unreachable", "message": "We couldn't reach Tonal. "
                                 "Nothing was sent; try again in a minute."}, status_code=502)
        finally:
            client.close()

        workout_id = created.get("id") if isinstance(created, dict) else None
        logger.info("Custom workout sent: %d sets", len(sets))
        return {"id": workout_id, "title": title, "sets": len(sets), "updated": bool(replace_id)}

    @app.post("/api/calendar/schedule")
    async def schedule_on_calendar(request: Request):
        """Puts a workout (e.g. a custom just sent) on the user's Tonal calendar for one of the next few days."""
        session = current_session(request)
        if not session:
            return JSONResponse({"error": "signed_out"}, status_code=401)
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"error": "bad_origin"}, status_code=403)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"error": "json_only"}, status_code=415)
        try:
            body = await request.json()
            workout_id = str(body.get("workoutId") or "").strip()
            day = date.fromisoformat(str(body.get("date") or ""))
        except (ValueError, AttributeError):
            return JSONResponse({"error": "bad_request", "message": "That day couldn't be read."}, status_code=400)
        # The picker offers today and the next 6 days (in the user's own time zone): allow a day either side.
        if not workout_id or len(workout_id) > 64 or not (
                date.today() - timedelta(days=1) <= day <= date.today() + timedelta(days=SCHEDULE_DAYS_AHEAD + 1)):
            return JSONResponse({"error": "bad_request", "message": "Pick one of the next 7 days."}, status_code=400)
        if not send_limiter.allow(session.user_id):
            return JSONResponse({"error": "too_many", "message": "That's a lot in a few minutes. "
                                 "Wait a bit and try again."}, status_code=429)
        client = client_for(session)
        try:
            result = client.schedule_workout(workout_id, day)
        except ValueError:   # before Tonal's calendar day: Tonal's calendar follows UTC dates
            return JSONResponse({"error": "too_early", "message": "Tonal's calendar has already moved past that "
                                 "day (it follows UTC). Pick a later day."}, status_code=400)
        except TonalAuthError:
            response = JSONResponse({"error": "signed_out"}, status_code=401)
            response.delete_cookie(COOKIE_NAME, path="/")
            return response
        except TonalApiError as error:
            logger.warning("Tonal refused to schedule a workout: %s %s", error.status, (error.body or "")[:300])
            return JSONResponse({"error": "tonal_refused", "message": "Tonal didn't put it on your calendar ("
                                 + str(error.status) + ")."}, status_code=502)
        except RuntimeError:
            # Tonal accepted it, but pytonal's read-back (the scheduled-workouts list) didn't show it. That list
            # comes back empty for some accounts even when the workout is on the calendar, so trust Tonal's yes.
            logger.info("Scheduled a workout; Tonal accepted it but the read-back didn't list it")
            return {"status": "scheduled", "date": day.isoformat()}
        except requests.RequestException as error:
            logger.warning("Scheduling a workout failed: %s", type(error).__name__)
            return JSONResponse({"error": "tonal_unreachable", "message": "We couldn't reach Tonal to put it on "
                                 "your calendar. Check Tonal before trying again."}, status_code=502)
        finally:
            client.close()
        return {"status": result.get("status"), "date": result.get("date")}

    @app.get("/workouts/{activity_id}", response_class=HTMLResponse)
    def workout_page(request: Request, activity_id: str):
        session = current_session(request)
        if not session:
            return RedirectResponse("/login", status_code=303)

        client = client_for(session)
        try:
            activity = client.get_workout_detail(activity_id)
            workout = None
            if isinstance(activity, dict):
                names = library.labels(client, [activity.get("workoutId")])
                movements = catalog.with_missing(client, movements_done([activity]))
                workout = workout_detail(activity, movements, library=names.get(activity.get("workoutId")))
        except TonalAuthError:
            return signed_out()
        except TonalApiError as error:
            if error.status in (400, 404):
                return render(request, "workout.html", status_code=404, session=session, workout=None,
                              activity_id=activity_id, load_error=False)
            logger.warning("Workout page got an error from Tonal: %s", error.status)
            workout = None
        except requests.RequestException as error:
            logger.warning("Workout page could not reach Tonal: %s", type(error).__name__)
            workout = None
        finally:
            client.close()

        return render(request, "workout.html", status_code=200 if workout else 502, session=session,
                      workout=workout, activity_id=activity_id, load_error=workout is None,
                      duration=format_duration, clock=format_clock, plan_href=workout_plan_href(workout, activity_id, library_db))

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    return app


def _entries(payload: Any) -> list:
    if isinstance(payload, dict):
        payload = payload.get("data") or payload.get("entries") or []
    return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []


def time_left(seconds: float) -> str:
    """How long a session has left, like "9 hours", or "45 minutes" once it's under an hour and a half."""
    minutes = max(1, round(seconds / 60))
    if minutes >= 90:
        return f"{round(minutes / 60)} hours"
    return f"{minutes} minute" + ("" if minutes == 1 else "s")


def last_merged() -> str:
    """When the running version was merged, like "December 25, 2026". Set when the image is built; empty elsewhere."""
    try:
        day = date.fromisoformat(os.environ.get("TONALWEB_MERGED_ON", ""))
    except ValueError:
        return ""
    return f"{day:%B} {day.day}, {day.year}"


def fetch_pages(fetch_page, page_size: int, workers: int = 6, max_pages: int = 400) -> list:
    """Every item of a paged list, asking for `workers` pages at a time until one comes back short.

    Items are kept in page order and de-duplicated by id, in case a new workout shifts a page mid-load.
    """
    items: list = []
    seen: set = set()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for first in range(0, max_pages, workers):
            pages = list(pool.map(lambda n: _entries(fetch_page(n * page_size)), range(first, first + workers)))
            for page in pages:
                for item in page:
                    key = item.get("id")
                    if key is None or key not in seen:
                        seen.add(key)
                        items.append(item)
                if len(page) < page_size:
                    return items
    return items


def all_workout_activities(client: TonalClient, page_size: int = 50, workers: int = 4) -> list:
    """Every workout activity with its sets, several pages at a time (one by one took ~5s for 700 workouts)."""
    return fetch_pages(lambda offset: client.get_workout_activities(offset=offset, limit=page_size), page_size, workers)


def all_workout_summaries(client: TonalClient, page_size: int = 100, missed: Optional[list] = None) -> list:
    """Every workout summary (names, types, target areas). Optional: on an error, returns what it has and adds to `missed`."""
    summaries: list = []
    try:
        summaries = fetch_pages(lambda offset: client.get_workout_summaries(offset=offset, limit=page_size),
                                page_size, workers=4)
    except TonalAuthError:
        raise
    except requests.RequestException as error:
        logger.warning("Workout names could not be loaded: %s", type(error).__name__)
        if missed is not None:
            missed.append("Workout names")
    return summaries


def optional_list(fetch, what: str, *args, missed: Optional[list] = None) -> list:
    """Calls fetch, but a failure only leaves that extra detail out, and adds it to `missed`."""
    try:
        result = fetch(*args)
    except TonalAuthError:
        raise
    except requests.RequestException as error:
        logger.warning("%s could not be loaded: %s", what, type(error).__name__)
        if missed is not None:
            missed.append(what)
        return []
    return [item for item in result if isinstance(item, dict)] if isinstance(result, list) else []


MAX_PROGRAMS_PER_REQUEST = 100
UP_NEXT_COUNT = 4      # planned workouts on the dashboard: about a week of a 4-a-week program
UP_NEXT_DAYS = 21      # how far ahead to look for them
SCHEDULE_DAYS_AHEAD = 6   # after sending a custom: today and the next 6 days


DAILY_LIFT_SECONDS = 600   # how long a Daily Lift read from Tonal is reused
def batch_pause(seconds: float) -> None:
    time.sleep(seconds)


MAX_BATCH_DELETE = 50      # customs deleted in one go from the Library
BATCH_DELETE_PAUSE = 0.25  # seconds between Tonal deletes in a batch, to go easy on Tonal
CUSTOMS_SECONDS = 300      # how long a user's list of customs is reused (forgotten when they send one)


def movements_done(activities: Iterable[Any]) -> set:
    """The ids of every movement in these workouts."""
    return {row.get("movementId") for a in activities if isinstance(a, dict)
            for row in a.get("workoutSetActivity") or [] if isinstance(row, dict)}


def workout_plan_href(workout: Optional[Dict[str, Any]], activity_id: str, library_db: Any) -> Optional[str]:
    """The plan page for the workout behind a finished one: its library page, or your custom's.

    None when there's nowhere to go: free lift, or a workout no longer in the library and not one of your customs.
    """
    workout_id = (workout or {}).get("workoutId")
    if not workout_id:
        return None
    back = "?from=workout&activity=" + quote(activity_id, safe="")
    try:
        in_library = bool(library_db and library_db.workout(workout_id))
    except DatabaseUnavailable as error:
        logger.warning("The plan link is left out: %s", error)
        in_library = False
    if in_library:
        return "/library/" + quote(workout_id, safe="") + back
    if (workout or {}).get("source") == "Custom":
        return "/customs/" + quote(workout_id, safe="") + back
    return None


def plan_back_link(source: Optional[str], workout: Optional[Dict[str, Any]],
                   activity: Optional[str] = None) -> Dict[str, str]:
    """Where the plan page's back link goes: the page that linked to it (from=...), else the library."""
    if source == "workout" and activity:
        return {"href": "/workouts/" + quote(activity, safe=""), "label": "Your workout"}
    if source == "program" and workout and workout.get("programId"):
        return {"href": "/programs/" + quote(workout["programId"], safe=""), "label": workout.get("program") or "Program"}
    if source == "dashboard":
        return {"href": "/dashboard", "label": "Dashboard"}
    return {"href": "/library", "label": "Library"}


def guided_workout_ids(activities: list, summaries: list, custom_ids: list) -> set:
    """The workout IDs worth looking up for a program and coach: everything but your own custom workouts."""
    custom = {i for i in custom_ids if i}
    custom_activities = {
        s.get("id") for s in summaries
        if isinstance(s, dict) and "custom" in str(s.get("workoutType") or "").lower()
    }
    return {
        a.get("workoutId") for a in activities
        if isinstance(a, dict) and a.get("workoutId") and a.get("workoutId") not in custom
        and a.get("id") not in custom_activities
    }


def all_custom_workouts(client: TonalClient, page_size: int = 100) -> list:
    """Every custom workout the user has saved."""
    workouts: list = []
    for _ in range(50):
        page = client.get_custom_workouts(offset=len(workouts), limit=page_size)
        page = page if isinstance(page, list) else []
        workouts.extend(page)
        if len(page) < page_size:
            break
    return workouts


PREDICTION_DAYS = 90
MILESTONE_STEP = 1_000_000
SMALL_MILESTONE_STEP = 500_000
SMALL_MILESTONES_UNTIL = 3_000_000


def milestone_step(total_volume: float) -> int:
    """Milestones come every 500k lbs up to 3 million, then every million."""
    return SMALL_MILESTONE_STEP if total_volume < SMALL_MILESTONES_UNTIL else MILESTONE_STEP


def predict_milestone(total_volume: Any, daily: list, today: date, days: int = PREDICTION_DAYS,
                      step: int = MILESTONE_STEP) -> Optional[Dict[str, Any]]:
    """When lifetime volume reaches the next multiple of `step`, at the pace of the last `days` days.

    Volume per day is the window's volume over the whole window, rest days included, and
    workouts per day the same, so the prediction assumes the recent mix of training and rest
    carries on. Returns None without a total or without any volume in the window.
    """
    if not isinstance(total_volume, (int, float)) or total_volume < 0:
        return None
    start = today - timedelta(days=days - 1)
    volume = workouts = 0.0
    for day in daily:
        try:
            when = date.fromisoformat(str(day.get("date"))[:10])
        except ValueError:
            continue
        if start <= when <= today:
            volume += day.get("totalVolume") or 0
            workouts += day.get("totalWorkouts") or 0
    target = (int(total_volume) // step + 1) * step
    if volume <= 0:
        return {"target": target, "days": days, "date": None}
    per_day = volume / days
    days_away = math.ceil((target - total_volume) / per_day)
    per_workout = volume / workouts if workouts else None
    return {
        "target": target,
        "days": days,
        "date": today + timedelta(days=days_away),
        "days_away": days_away,
        "remaining": round(target - total_volume),
        "volume_per_day": round(per_day),
        "workouts_per_week": round(workouts / days * 7, 1),
        "more_workouts": math.ceil((target - total_volume) / per_workout) if per_workout else None,
        "volume_per_workout": round(per_workout) if per_workout else None,
    }


CELEBRATE_DAYS = 30


def milestone_reached(total_volume: Any, daily: list, today: date, days: int = CELEBRATE_DAYS) -> Optional[Dict[str, Any]]:
    """The newest milestone and the day it was reached, if that was in the last `days` days, or None.

    Works back from the lifetime total, taking off each day's volume until what's left is under the milestone.
    """
    if not isinstance(total_volume, (int, float)):
        return None
    step = milestone_step(total_volume)
    target = int(total_volume // step) * step
    if target <= 0:
        return None
    lifted = []
    for day in daily:
        try:
            when = date.fromisoformat(str(day.get("date"))[:10])
        except ValueError:
            continue
        if when > today - timedelta(days=days) and isinstance(day.get("totalVolume"), (int, float)):
            lifted.append((when, day["totalVolume"]))
    before = total_volume
    for when, volume in sorted(lifted, reverse=True):
        before -= volume
        if before < target:
            return {"target": target, "step": step, "next": target + milestone_step(target), "date": when}
    return None


def last_day_volume(daily: list) -> int:
    """The volume lifted on the most recent day with any, for the dashboard to count up from the total before it."""
    lifted = [(str(day.get("date")), day["totalVolume"]) for day in daily
              if isinstance(day.get("totalVolume"), (int, float)) and day["totalVolume"] > 0]
    return round(max(lifted)[1]) if lifted else 0


def summarize(statistics: Any, streak: Any) -> Dict[str, Any]:
    """Picks the headline numbers out of Tonal's statistics and streak payloads."""
    statistics = statistics if isinstance(statistics, dict) else {}
    streak = streak if isinstance(streak, dict) else {}
    workouts = statistics.get("workouts") or {}
    volume = statistics.get("volume") or {}
    movements = statistics.get("movements") or {}
    total_seconds = workouts.get("totalDuration")
    count = workouts.get("total")
    counted = isinstance(count, (int, float)) and count > 0

    def per_workout(total: Any) -> Optional[float]:
        return total / count if counted and isinstance(total, (int, float)) else None

    return {
        "workouts": count,
        "avg_minutes": round(per_workout(total_seconds) / 60) if per_workout(total_seconds) is not None else None,
        "avg_volume": round(per_workout(volume.get("total"))) if per_workout(volume.get("total")) is not None else None,
        "hours": round(total_seconds / 3600) if isinstance(total_seconds, (int, float)) else None,
        "volume": volume.get("total"),
        "movements": movements.get("total"),
        "streak_weeks": streak.get("currentStreak"),
        "longest_streak_weeks": streak.get("maxStreak"),
    }


app = create_app()
