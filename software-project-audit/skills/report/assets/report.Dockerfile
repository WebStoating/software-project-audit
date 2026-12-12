# Pinned PDF renderer for the software-project-audit report skill. Every value is supplied by
# `--build-arg` from assets/tool-versions.json (see reportlib/docker.py); nothing has a default.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG PY_REQUIREMENTS
ARG PY_WEASYPRINT_VERSION
ARG PY_PYPDFIUM2_VERSION

ARG FONT_INTER_URL
ARG FONT_INTER_SHA256
ARG FONT_INTER_FILES

ARG FONT_PLUS_JAKARTA_SANS_URL
ARG FONT_PLUS_JAKARTA_SANS_SHA256
ARG FONT_PLUS_JAKARTA_SANS_FILES

LABEL org.opencontainers.image.title="software-project-audit-report" \
      report.weasyprint="${PY_WEASYPRINT_VERSION}" \
      report.pypdfium2="${PY_PYPDFIUM2_VERSION}"

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

# Pango and HarfBuzz for WeasyPrint; curl and unzip only to fetch the pinned fonts.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl unzip fontconfig \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
 && rm -rf /var/lib/apt/lists/*

# Brand fonts (OFL-1.1), each release archive verified with sha256sum -c before anything is extracted.
RUN set -eu; \
    fetch() { name="$1"; url="$2"; sha="$3"; files="$4"; \
      curl -fsSL -o /tmp/font.zip "$url"; \
      echo "$sha  /tmp/font.zip" | sha256sum -c -; \
      mkdir -p "/usr/share/fonts/truetype/$name"; \
      for f in $files; do unzip -j -o -q /tmp/font.zip "$f" -d "/usr/share/fonts/truetype/$name"; done; \
      rm /tmp/font.zip; }; \
    fetch inter "$FONT_INTER_URL" "$FONT_INTER_SHA256" "$FONT_INTER_FILES"; \
    fetch plus-jakarta-sans "$FONT_PLUS_JAKARTA_SANS_URL" "$FONT_PLUS_JAKARTA_SANS_SHA256" "$FONT_PLUS_JAKARTA_SANS_FILES"; \
    fc-cache -f

# PY_REQUIREMENTS lists every package, transitive ones included, as name==version plus the SHA-256 of
# each accepted wheel. pip installs exactly that list: nothing is resolved and nothing is built from source.
RUN python -m venv /opt/report \
 && printf '%s\n' "$PY_REQUIREMENTS" > /tmp/requirements.txt \
 && /opt/report/bin/pip install --require-hashes --no-deps --only-binary=:all: -r /tmp/requirements.txt \
 && /opt/report/bin/pip check \
 && rm /tmp/requirements.txt

COPY render_pdf.py /opt/report/render_pdf.py

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin reporter \
 && mkdir -p /work && chown reporter /work

WORKDIR /work
USER 10001
ENTRYPOINT ["/opt/report/bin/python", "/opt/report/render_pdf.py"]
