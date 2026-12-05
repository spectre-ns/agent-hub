# Nova: the standard library and pymongo (its database is MongoDB), so the image is Python and the source.
FROM python:3.12-slim

# the tz database: the practice's "now" and "today" are in its own time zone ([practice] timezone, via zoneinfo), not
# the container's (UTC). Nova refuses to open without it rather than date notes in the wrong day.
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/* \
    && python -c "import zoneinfo; zoneinfo.ZoneInfo('America/Halifax')"
RUN useradd --create-home --uid 10001 hub
WORKDIR /app
COPY pyproject.toml ./
COPY nova ./nova
COPY packs ./packs
COPY overlays ./overlays
COPY modules ./modules
COPY connectors ./connectors
COPY base ./base
RUN pip install --no-cache-dir . && mkdir -p /state /anchors && chown hub /state /anchors

USER hub
# the anchors live on their own volume: a copy of the state volume alone cannot hide that events were removed
ENV NOVA_DATABASE=mongodb://mongo:27017/nova?replicaSet=rs0&directConnection=true \
    NOVA_STATE=/state NOVA_PACKS=/app/packs NOVA_OVERLAYS=/app/overlays NOVA_MODULES=/app/modules NOVA_CONNECTORS=/app/connectors NOVA_BASE=/app/base NOVA_ANCHORS=/anchors/track.anchors
VOLUME /state /anchors
EXPOSE 8200
# set up once with: docker compose run --rm hub init --pack general-practice
ENTRYPOINT ["nova"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8200"]
