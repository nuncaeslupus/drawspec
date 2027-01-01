# The drawspec MCP server, for registries that build a server to run it (Glama).
# It speaks MCP over stdio: `docker run -i --rm drawspec-mcp`.
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY schema ./schema
RUN pip install --no-cache-dir '.[mcp]' \
    && useradd --create-home --shell /usr/sbin/nologin drawspec

USER drawspec

CMD ["drawspec-mcp"]
