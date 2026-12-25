"""Routes. Pages are rendered on the server, from stored data only. Nothing is written or sent."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from starlette.exceptions import HTTPException

from morning_read.mornings import KNOWN_BIAS
from morning_read.web import changes, evidence, limits, morning, trace, words
from morning_read.web.demo import NEW, NO_MODEL, OLD, Demo, Week
from morning_read.web.names import metric_title
from morning_read.web.report import BY_CODE, NOT_YET, Figure

HERE: Final = Path(__file__).resolve().parent
HEADERS: Final = {
    # The browser itself then refuses anything that is not served from here.
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self' data:; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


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
    )
    env.filters.update(day=words.day, full_day=words.full_day, metric_title=metric_title)
    return env


def create_app(demo: Demo) -> FastAPI:
    # No generated API pages: they would load scripts from another host.
    app = FastAPI(title="morning-read", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    env = environment()
    demo.warm()
    first_person = _first_person(demo)
    strip = words.INVENTED_POSTINGS if demo.corpus_kind == "invented" else words.ALWAYS
    shared: dict[str, Any] = {
        "always": strip.format(labels=_of(changes.own_line(demo.report, "human_labels"))),
        "capture_date": demo.capture_date,
        "dates": demo.corpus.dates,
        "first_person": first_person,
        "measured": evidence.measurements(demo.evidence),
    }

    def page(name: str, status: int = 200, **given: Any) -> HTMLResponse:
        text = env.get_template(name).render(**shared, **given)
        return HTMLResponse(text, status_code=status)

    @app.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers[name] = value
        return response

    @app.exception_handler(HTTPException)
    async def refused(request: Request, error: HTTPException) -> HTMLResponse:
        text = error.detail if error.status_code == HTTPStatus.NOT_FOUND else "That did not work."
        known = text if text != "Not Found" else "There is no page at this address."
        return page("error.html", error.status_code, nav="", message=known)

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

    @app.get("/", response_class=HTMLResponse)
    def trace_page(
        person: str | None = None, opening: str | None = None, day: str | None = None
    ) -> HTMLResponse:
        example = demo.opening_example
        opened_by_default = person is None and opening is None
        if opened_by_default:
            if example is None:
                message = "No job here is read differently by the two rules."
                return page("error.html", nav="trace", message=message)
            person, opening, day = example.person_id, example.opening_id, str(example.morning)
        week = _week(demo, person or "")
        o = demo.corpus.index_of.get(opening or "")
        if o is None:
            raise HTTPException(404, "There is no such job in this copy.")
        number = trace.usual_morning(week, o) if day is None else _morning(demo, day)
        ranked = week.ruled[OLD].run is not None
        unchanged = (
            ranked and opened_by_default and example is not None and not example.decision_changed
        )
        return page(
            "trace.html", nav="trace", trace=trace.build(week, o, number), old=OLD, new=NEW,
            unchanged=unchanged, ranked=ranked,
            numbers=changes.four_numbers(demo.report),
        )  # fmt: skip

    @app.get("/morning")
    def pick_person(person: str | None = None) -> RedirectResponse:
        """The person picker, which works without a script."""
        chosen = _week(demo, person or first_person).person.person_id
        return RedirectResponse(f"/morning/{chosen}", status_code=303)

    @app.get("/morning/{person_id}", response_class=HTMLResponse)
    def morning_page(person_id: str, day: str = "1", rule: str = OLD) -> HTMLResponse:
        week = _week(demo, person_id)
        number = _morning(demo, day)
        return page(
            "morning.html", nav="morning", view=morning.build(week, _rule(rule), number),
            old=OLD, new=NEW, bias=KNOWN_BIAS,
            people=sorted(demo.people.values(), key=lambda p: (p.name, p.person_id)),
        )  # fmt: skip

    @app.get("/changes", response_class=HTMLResponse)
    def changes_page(sort: str = "size") -> HTMLResponse:
        sort = sort if sort in changes.SORTS else "size"
        return page(
            "changes.html", nav="changes", view=changes.result(demo, sort),
            numbers=changes.four_numbers(demo.report), sorts=changes.SORTS, old=OLD, new=NEW,
        )  # fmt: skip

    @app.get("/changes/mornings", response_class=HTMLResponse)
    def mornings_page(rule: str = OLD) -> HTMLResponse:
        return page(
            "mornings.html", nav="changes", rule=_rule(rule), old=OLD, new=NEW,
            people=changes.mornings(demo, _rule(rule)),
        )  # fmt: skip

    @app.get("/limits", response_class=HTMLResponse)
    def limits_page() -> HTMLResponse:
        figures = changes.all_figures(demo.report)
        return page(
            "limits.html", nav="limits", has_report=demo.report is not None,
            missed=[f for f in figures if f.row.status == "missed"],
            counted={
                title: found
                for title, name in limits.COUNTED.items()
                if (found := changes.own_line(demo.report, name)) and found.value and found.n
            },
            cards=limits.STATUS, sections=limits.SECTIONS,
        )  # fmt: skip

    @app.get("/limits/figures", response_class=HTMLResponse)
    def figures_page() -> HTMLResponse:
        figures = changes.all_figures(demo.report)
        return page(
            "figures.html", nav="limits", figures=[f for f in figures if f.value],
            waiting=[f for f in figures if not f.value],
        )  # fmt: skip

    return app


def _of(found: Figure | None) -> str:
    """ "0 of 240", from the report once there is one."""
    if found is None or found.value is None or found.n is None:
        return words.NO_LABELS
    return f"{found.value.text} of {found.n.text}"


def _first_person(demo: Demo) -> str:
    example = demo.opening_example
    return example.person_id if example else min(demo.people)


def _week(demo: Demo, person_id: str) -> Week:
    if person_id not in demo.people:
        raise HTTPException(404, "There is no such person in this copy.")
    return demo.week(person_id)


def _rule(rule: str) -> str:
    if rule not in (OLD, NEW):
        raise HTTPException(404, "There is no such rule in this copy.")
    return rule


def _morning(demo: Demo, number: str) -> int:
    if number not in {str(n) for n in range(1, len(demo.corpus.dates) + 1)}:
        raise HTTPException(404, "There are five mornings, numbered 1 to 5.")
    return int(number)
