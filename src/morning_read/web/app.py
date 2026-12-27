"""Routes. Pages are rendered on the server, from stored data and from what a visitor just sent.

Nothing is written or sent on. What a visitor types is held in memory (`visitors`) and never
reaches a log: an error raised near it is logged by its kind alone.
"""

from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractContextManager, asynccontextmanager, nullcontext
from dataclasses import replace
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlencode

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from morning_read.mornings import KNOWN_BIAS
from morning_read.web import (
    changes,
    discover,
    editing,
    evidence,
    explore,
    limits,
    morning,
    paste,
    trace,
    words,
)
from morning_read.web.answers import morning_json
from morning_read.web.demo import NEW, NO_MODEL, OLD, SECONDARY, SHIPPED, Demo, Week
from morning_read.web.names import metric_title, unit_words
from morning_read.web.report import BY_CODE, NOT_YET, SOURCES, Figure
from morning_read.web.visitors import (
    POSTS_A_MINUTE,
    Body,
    Clock,
    Limiter,
    Session,
    Sessions,
    TooLong,
    first,
    quiet_errors,
    read_body,
    wants_page,
)

HERE: Final = Path(__file__).resolve().parent
HEADERS: Final = {
    # The browser itself then refuses anything that is not served from here.
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self' data:; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


TOO_MANY: Final = "That was a lot in one minute. Wait a minute and try again."
NOT_READ: Final = "That text could not be read. Try other words."
NOT_WORKED: Final = "That did not work. Go back and try again."


def environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(HERE / "templates"), autoescape=True, undefined=StrictUndefined,
        trim_blocks=True, lstrip_blocks=True,
    )  # fmt: skip
    env.globals.update(
        words=words,
        by_code=BY_CODE,
        not_yet=NOT_YET,
        no_model=NO_MODEL,
        not_measured=evidence.NOT_MEASURED,
        controls=explore.CONTROLS,
        sources=SOURCES,
    )
    env.filters.update(
        day=words.day, full_day=words.full_day, metric_title=metric_title, unit=unit_words
    )
    return env


def create_app(
    demo: Demo, *, posts_a_minute: int = POSTS_A_MINUTE, clock: Clock = time.monotonic
) -> FastAPI:
    """`clock` counts seconds. It decides when a session is over and how often someone may post."""
    sessions = Sessions(clock)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """What visitors typed, and the timer that forgets it, end with the app."""
        yield
        sessions.close()

    # No generated API pages: they would load scripts from another host.
    app = FastAPI(
        title="morning-read", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    env = environment()
    demo.warm()
    limiter = Limiter(posts_a_minute, clock)
    app.state.sessions = sessions
    first_person = _first_person(demo)
    strip = words.INVENTED_POSTINGS if demo.corpus_kind == "invented" else words.ALWAYS
    if changes.judged(demo.report):
        strip = strip.replace(*words.BY_MODEL)
    shared: dict[str, Any] = {
        "always": strip.format(labels=_of(changes.own_line(demo.report, "human_labels"))),
        "capture_date": demo.capture_date,
        "dates": demo.corpus.dates,
        "first_person": first_person,
        "measured": evidence.measurements(demo.evidence),
    }

    def page(name: str, status: int = 200, **given: Any) -> HTMLResponse:
        text = env.get_template(name).render(**{**shared, "visit": "", **given})
        return HTMLResponse(text, status_code=status)

    def failed(request: Request, status: int, message: str, nav: str = "") -> Response:
        if wants_page(request) or not request.url.path.startswith("/api/"):
            return page("error.html", status, nav=nav, message=message)
        return JSONResponse({"message": message}, status)

    @app.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        client = request.client.host if request.client else ""
        sessions.forget()
        if request.method == "POST" and not limiter.allows(client):
            response = failed(request, HTTPStatus.TOO_MANY_REQUESTS, TOO_MANY)
        else:
            response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers[name] = value
        if request.method == "POST":
            # What answers a visitor's words, refusals included, is kept by no cache.
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def refused(request: Request, error: HTTPException) -> Response:
        ours = error.detail != HTTPStatus(error.status_code).phrase
        known = {404: "There is no page at this address."}.get(error.status_code, NOT_WORKED)
        return failed(request, error.status_code, error.detail if ours else known)

    @app.exception_handler(TooLong)
    async def too_long(request: Request, error: TooLong) -> Response:
        message = f"That is too long. Paste at most {paste.LIMIT:,} characters."
        return failed(request, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, message)

    @app.exception_handler(Exception)
    async def broken(request: Request, error: Exception) -> HTMLResponse:
        message = "Something went wrong on our side. Nothing you did is lost or saved."
        response = page("error.html", 500, nav="", message=message)
        response.headers.update(HEADERS)
        return response

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        """`commit` is set when the image is built."""
        return JSONResponse(
            {"status": "ok", "build": demo.build_hash, "commit": os.environ.get("MR_COMMIT")}
        )

    @app.get("/discover/evidence", response_class=HTMLResponse)
    def discovery_evidence() -> HTMLResponse:
        return page("transfer.html", nav="discover", external_evidence=True, **discover.evidence())

    @app.api_route("/discover", methods=["GET", "POST"], response_class=HTMLResponse)
    @app.api_route("/discover/{slug}", methods=["GET", "POST"], response_class=HTMLResponse)
    async def discovery_page(request: Request) -> HTMLResponse:
        # Resolve the choice from the URL path alone. A query string never supplies form facts.
        slug = str(request.path_params.get("slug", ""))
        lab = discover.LABS.get(slug)
        if slug and lab is None:
            raise HTTPException(404)
        body: Body | None = None
        if request.method == "POST":
            kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
            body = await read_body(request) if kind == "application/x-www-form-urlencoded" else {}
        with quiet_errors(NOT_WORKED, 500):
            try:
                state = discover.exercise(lab, body) if lab else discover.search(body)
            except ValueError as exc:
                reason = (
                    str(exc)
                    if isinstance(exc, discover.FormError)
                    else (
                        "Check both shifts. Use 24-hour times and end each shift after its start on the same day."
                    )
                )
                response = page(
                    "discovery_error.html", 422, nav="discover", slug=slug, lab=lab, reason=reason
                )
            else:
                response = page(
                    "lab.html" if lab else "discover.html",
                    nav="discover",
                    labs=discover.LABS,
                    lab=lab,
                    slug=slug,
                    **state,
                )
            response.headers["Cache-Control"] = "no-store"
            return response

    def session_of(visit: str, person_id: str, request: Request) -> Session | None:
        """The visitor's session for this address. None for a clean start."""
        if not visit or person_id not in demo.people:
            return None
        kept = {k: v for k, v in request.query_params.items() if k != "visit"}
        with sessions.lock:
            return sessions.visit(visit, person_id, f"{request.url.path}?{urlencode(kept)}")

    @app.get("/", response_class=HTMLResponse)
    def trace_page(
        request: Request, person: str | None = None, opening: str | None = None,
        day: str | None = None, rule: str = NEW, visit: str = "",
    ) -> HTMLResponse:  # fmt: skip
        example = demo.opening_example
        opened_by_default = person is None and opening is None
        if opened_by_default:
            if example is None:
                message = "No job here is read differently by the two rules."
                return page("error.html", nav="trace", message=message)
            person, opening, day = example.person_id, example.opening_id, str(example.morning)
        new = NEW if rule == OLD else _rule(rule)
        week = _week(demo, person or "", new)
        o = demo.corpus.index_of.get(opening or "")
        if o is None:
            raise HTTPException(404, "There is no such job in this copy.")
        number = trace.usual_morning(week, o) if day is None else _morning(demo, day)
        session = session_of(visit, person or "", request)
        with quiet_errors(NOT_WORKED, 500), held(session):
            if session is not None:
                week, new = editing.current(demo, session), NEW
            ranked = week.ruled[OLD].run is not None
            unchanged = (
                ranked and opened_by_default and example is not None
                and not example.decision_changed
            )  # fmt: skip
            return page(
                "trace.html", nav="trace", trace=trace.build(week, o, number, new), old=OLD,
                new=new, unchanged=unchanged, ranked=ranked, by_default=opened_by_default,
                sighted=words.SIGHTED.get(
                    demo.sightings.get(demo.corpus.opening_ids[o], ""), words.NOT_CHECKED
                ),
                numbers=changes.four_numbers(demo.report),
                clean=bool(visit) and session is None,
                visit=sessions.token(session) if session else "",
            )  # fmt: skip

    def _view(week: Week, session: Session | None, rule: str, number: int) -> morning.MorningView:
        """The morning, and in a session the memory of what it asks."""
        view = morning.build(week, rule, number, session.asked if session else None)
        if session is not None and view.ask and view.ask.aloud:
            session.asked.setdefault(view.ask.key, number)
        return view

    @app.get("/morning")
    def pick_person(person: str | None = None) -> RedirectResponse:
        """The person picker, which works without a script."""
        chosen = _week(demo, person or first_person).person.person_id
        return RedirectResponse(f"/morning/{chosen}", status_code=303)

    @app.get("/morning/{person_id}", response_class=HTMLResponse)
    def morning_page(
        request: Request, person_id: str, day: str = "1", rule: str = OLD, visit: str = ""
    ) -> HTMLResponse:
        week, number = _week(demo, person_id, _rule(rule)), _morning(demo, day)
        session = session_of(visit, person_id, request)
        with quiet_errors(NOT_WORKED, 500), held(session):
            reply = None
            if session is not None:
                week, reply, session.reply = editing.current(demo, session), session.reply, None
                rule = rule if rule in week.ruled else OLD
            answer = page(
                "morning.html", nav="morning", view=_view(week, session, rule, number),
                old=OLD, new=NEW, bias=KNOWN_BIAS, reply=reply,
                clean=bool(visit) and session is None,
                visit=sessions.token(session) if session else "",
                can_undo=session is not None and session.steps > 0,
                examples=editing.offered(demo, session), form=editing.answers(week.state),
                choices=editing.CHOICES,
                people=sorted(demo.people.values(), key=lambda p: (p.name, p.person_id)),
            )  # fmt: skip
        if session is not None:
            answer.headers["Cache-Control"] = "no-store"
        return answer

    @app.get("/changes", response_class=HTMLResponse)
    def changes_page(sort: str = "size", source: str = "") -> HTMLResponse:
        return _change(NEW, sort, source)

    def _change(policy: str, sort: str, source: str) -> HTMLResponse:
        sort = sort if sort in changes.SORTS else "size"
        return page(
            "changes.html", nav="changes", view=changes.result(demo, sort, policy, source),
            numbers=changes.four_numbers(demo.report), sorts=changes.SORTS, old=OLD, new=policy,
            removed=changes.own_line(demo.report, "removed_after_scoring"),
            primary=policy == NEW, here=explore.page_of(policy),
            secondary=changes.secondary(demo),
            chosen=explore.TODAY, ranked=demo.ruled[OLD].run is not None,
        )  # fmt: skip

    @app.get("/changes/mornings", response_class=HTMLResponse)
    def mornings_page(rule: str = OLD) -> HTMLResponse:
        rules = dict.fromkeys((OLD, NEW, _rule(rule)))
        return page(
            "mornings.html", nav="changes", rule=rule, rules=list(rules),
            people=changes.mornings(demo, rule),
        )  # fmt: skip

    @app.get("/changes/explore", response_class=HTMLResponse)
    def explore_page(request: Request) -> HTMLResponse:
        found, wrong, chosen = None, None, dict(explore.TODAY)
        ranked = demo.ruled[OLD].run is not None
        try:
            chosen = explore.settings_of(request.query_params)
            found = explore.explore(demo, chosen) if ranked else None
        except explore.NotAChoice as error:
            wrong = str(error)
        return page(
            "explore.html", nav="changes", found=found, wrong=wrong, chosen=chosen, ranked=ranked,
            label=explore.LABEL, not_covered=explore.NOT_COVERED, page_of=explore.page_of, old=OLD,
        )  # fmt: skip

    @app.get("/changes/{policy}", response_class=HTMLResponse)
    def one_change(policy: str, sort: str = "size", source: str = "") -> Response:
        if policy == NEW:
            return RedirectResponse("/changes", status_code=303)
        if policy not in SECONDARY:
            raise HTTPException(404, "There is no such change in this copy.")
        return _change(policy, sort, source)

    @app.get("/try", response_class=HTMLResponse)
    def try_page(person: str = "") -> HTMLResponse:
        return _try_page(person if person in demo.people else first_person)

    def _try_page(
        person_id: str, text: str = "", found: paste.Pasted | None = None,
        problem: str | None = None,
    ) -> HTMLResponse:  # fmt: skip
        return page(
            "try.html", nav="try", text=text, person_id=person_id, old=OLD, new=NEW,
            people=sorted(demo.people.values(), key=lambda p: (p.name, p.person_id)),
            ranked=demo.ruled[OLD].run is not None, limit=paste.LIMIT,
            found=found, problem=problem,
        )  # fmt: skip

    @app.get("/limits", response_class=HTMLResponse)
    def limits_page() -> HTMLResponse:
        figures = changes.all_figures(demo.report)
        return page(
            "limits.html", nav="limits", has_report=demo.report is not None,
            recordings=[f for f in figures if f.row.id.startswith("judge.recordings.")],
            missed=[f for f in figures if f.row.status == "missed"],
            conflict=changes.conflict(demo.report), cards=limits.cards(demo), simulated=limits.simulated(demo.evidence),
            sections=limits.SECTIONS, stress=limits.stress(demo.report),
        )  # fmt: skip

    @app.get("/limits/figures", response_class=HTMLResponse)
    def figures_page() -> HTMLResponse:
        figures = changes.all_figures(demo.report)
        return page(
            "figures.html", nav="limits", figures=[f for f in figures if f.value],
            waiting=[f for f in figures if not f.value],
        )  # fmt: skip

    # --- what a visitor sends ---

    @app.get("/api/changes/{policy}")
    def results(policy: str) -> JSONResponse:
        """The comparisons of the report with this change, as the report has them."""
        if policy not in (NEW, *SECONDARY):
            raise HTTPException(404, "There is no such change in this copy.")
        rows = demo.report.comparisons if demo.report else []
        found = [row.model_dump(mode="json") for row in rows if row.new == policy]
        status = "ok" if found else NOT_YET
        return JSONResponse({"policy": policy, "comparisons": found, "status": status})

    @app.post("/api/replay")
    async def replayed(request: Request) -> Response:
        body = await read_body(request)
        given = {name: first(body, name) for name in explore.CONTROLS if name in body}
        try:
            chosen = explore.settings_of(given)
        except explore.NotAChoice as error:
            return failed(request, 422, str(error))
        if wants_page(request):
            return RedirectResponse(f"/changes/explore?{urlencode(chosen)}", status_code=303)
        if demo.ruled[OLD].run is None:
            return JSONResponse({"message": NO_MODEL}, 503)
        found = await run_in_threadpool(explore.explore, demo, chosen)
        return JSONResponse(explore.as_json(found))

    @app.get("/api/morning/{person_id}/{step}")
    def back_to_the_morning(person_id: str, step: str) -> RedirectResponse:
        """Someone asks for the address of a form."""
        return RedirectResponse(f"/morning/{_week(demo, person_id).person.person_id}", 303)

    @app.post("/api/morning/{person_id}/edit")
    async def edit(request: Request, person_id: str) -> Response:
        return await run_in_threadpool(_step, request, person_id, await read_body(request), False)

    @app.post("/api/morning/{person_id}/undo")
    async def undo(request: Request, person_id: str) -> Response:
        return await run_in_threadpool(_step, request, person_id, await read_body(request), True)

    def _step(request: Request, person_id: str, body: Body, back: bool) -> Response:
        """One edit, answer or undo, and the morning as it is after it."""
        _week(demo, person_id)
        rule = first(body, "rule") if first(body, "rule") in (OLD, NEW) else OLD
        number = _morning(demo, first(body, "day") or "1")
        visit = first(body, "visit")
        # The shared lock only finds the session. Its own lock is held while it is worked on, so
        # that other visitors, and every other request, are not held up.
        with sessions.lock:
            session, twice = sessions.change(visit, person_id)
            lost = bool(visit) and session is None
            if session is None:
                session = sessions.start(person_id, demo.preferences.events(person_id))
        with session.lock:
            status = 200
            if not twice:
                try:
                    with quiet_errors(NOT_READ):
                        session.reply = _changed(session, body, back, lost, rule, number)
                except HTTPException as error:
                    session.reply, status = editing.Reply(note=error.detail), error.status_code
            with quiet_errors(NOT_WORKED, 500):
                token = sessions.token(session)
                if wants_page(request):
                    query = urlencode({"day": number, "rule": rule, "visit": token})
                    return RedirectResponse(f"/morning/{person_id}?{query}#reply", 303)
                week = editing.current(demo, session)
                reply, session.reply = session.reply or editing.Reply(), None
                view = _view(week, session, rule, number)
                return JSONResponse({**morning_json(view, reply), "visit": token}, status)

    def _changed(
        session: Session, body: Body, back: bool, lost: bool, rule: str, number: int
    ) -> editing.Reply:
        if back:
            reply = editing.undo(demo, session, rule, number)
        elif "answer" in body:
            settled = editing.settle(
                demo, session, first(body, "event"), first(body, "answer") == "yes", rule, number
            )
            reply = settled or editing.Reply(note="That question is no longer open.")
        elif "form" in body:
            reply = editing.read_form(demo, session, body, rule, number)
        else:
            reply = editing.read_message(demo, session, body, rule, number)
        return replace(reply, note=words.CLEAN_START) if lost else reply

    @app.get("/api/try")
    def back_to_the_form() -> RedirectResponse:
        return RedirectResponse("/try", status_code=303)

    @app.post("/api/try")
    async def tried(request: Request) -> Response:
        return await run_in_threadpool(_try, request, await read_body(request))

    def _try(request: Request, body: Body) -> Response:
        text, person_id = first(body, "text"), first(body, "person") or first_person
        _week(demo, person_id)
        found, wrong = None, None
        try:
            with quiet_errors(NOT_READ):
                wrong = paste.problem(text)
                found = None if wrong else paste.read(demo, person_id, text)
        except HTTPException as error:
            wrong = error.detail
        with quiet_errors(NOT_WORKED, 500):
            if wants_page(request):
                shown = text if len(text) <= paste.LIMIT else ""
                answer = _try_page(person_id, shown, found=found, problem=wrong)
                answer.headers["Cache-Control"] = "no-store"
                return answer
            if found is None:
                return JSONResponse({"message": wrong}, 422)
            return JSONResponse(paste.as_json(found))

    return app


def held(session: Session | None) -> AbstractContextManager[object]:
    """The session's own lock while its page is made. Nothing to hold for a clean start."""
    return nullcontext() if session is None else session.lock


def _of(found: Figure | None) -> str:
    """ "0 of 240", from the report once there is one."""
    if found is None or found.value is None or found.n is None:
        return words.NO_LABELS
    return f"{found.value.text} of {found.n.text}"


def _first_person(demo: Demo) -> str:
    example = demo.opening_example
    return example.person_id if example else min(demo.people)


def _week(demo: Demo, person_id: str, rule: str = NEW) -> Week:
    if person_id not in demo.people:
        raise HTTPException(404, "There is no such person in this copy.")
    return demo.week(person_id, rule)


def _rule(rule: str) -> str:
    if rule not in SHIPPED:
        raise HTTPException(404, "There is no such rule in this copy.")
    return rule


def _morning(demo: Demo, number: str) -> int:
    if number not in {str(n) for n in range(1, len(demo.corpus.dates) + 1)}:
        raise HTTPException(404, "There are five mornings, numbered 1 to 5.")
    return int(number)
