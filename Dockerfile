# The drawspec MCP server, for registries that build a server to run it (Glama).
# It speaks MCP over stdio: `docker run -i --rm drawspec-mcp`.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY schema ./schema
RUN pip install --no-cache-dir '.[mcp]' \
    && useradd --create-home --shell /usr/sbin/nologin drawspec

USER drawspec

CMD ["drawspec-mcp"]
