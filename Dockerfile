# The demo in one image. It needs no key and no network once it is built:
#   docker build --build-arg MR_COMMIT=$(git rev-parse HEAD) -t morning-read .
#   docker run --rm -p 8000:8000 morning-read
FROM python:3.12-slim AS build
WORKDIR /app
RUN pip install --no-cache-dir "uv==0.11.32"
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY data ./data
COPY evals ./evals
COPY fixtures ./fixtures
COPY policies ./policies
COPY prompts ./prompts
COPY reports ./reports
COPY experiments ./experiments
RUN uv sync --frozen --no-dev
RUN .venv/bin/mr build-db && .venv/bin/python -m evals.build_labels && .venv/bin/python -m evals.build_judge_labels

# What is served. The test code and the sealed descriptions of the people stay behind.
FROM python:3.12-slim
WORKDIR /app
COPY NOTICE ./NOTICE
COPY --from=build /app/.venv ./.venv
COPY --from=build /app/src ./src
COPY --from=build /app/data/cities.yaml /app/data/skills.yaml /app/data/title_families.yaml /app/data/refetch_status.jsonl ./data/
COPY --from=build /app/data/build/morning.sqlite ./data/build/morning.sqlite
COPY --from=build /app/policies ./policies
COPY --from=build /app/reports ./reports
COPY --from=build /app/experiments/discovery/reports/report.json ./experiments/discovery/reports/report.json
ARG MR_COMMIT=""
ENV MR_COMMIT=$MR_COMMIT PYTHONDONTWRITEBYTECODE=1
USER nobody
EXPOSE 8000
CMD [".venv/bin/python", "-m", "morning_read.web", "--host", "0.0.0.0", "--port", "8000"]
