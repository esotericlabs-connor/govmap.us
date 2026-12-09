# Red Hat's Python 3.13 image carries vendor backports for CPython security
# fixes not yet released in the upstream 3.13 image. Dependabot tracks the pin.
FROM registry.access.redhat.com/hi/python:3.13@sha256:f2be5a50723455e6df015e02205d0386d88765fdca958a050d6d54b95fedf31d AS python-base
USER 0:0

# Install into a virtual environment using the exact same interpreter and
# system libraries as the runtime. JSON-form RUN works without a shell.
FROM python-base AS dependencies
COPY requirements.txt /tmp/requirements.txt
RUN ["python3.13", "-m", "venv", "/opt/venv"]
RUN ["/opt/venv/bin/python", "-m", "pip", "install", "--no-cache-dir", "--require-hashes", "-r", "/tmp/requirements.txt"]
RUN ["/opt/venv/bin/python", "-m", "pip", "uninstall", "--no-cache-dir", "-y", "setuptools", "wheel", "pip"]

FROM python-base AS runtime
# Remove the vendor image's installed pip as well as the virtual environment's
# copy. Its python-pip-wheel RPM remains available to Python's ensurepip.
RUN ["python3.13", "-m", "pip", "uninstall", "--no-cache-dir", "--break-system-packages", "-y", "pip"]
COPY --from=dependencies /opt/venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY . .

ARG SOURCE_COMMIT=unknown
ENV APP_COMMIT_SHA=$SOURCE_COMMIT
RUN ["python", "-c", "import os, re; sha = os.environ['APP_COMMIT_SHA']; assert re.fullmatch(r'unknown|[a-f0-9]{40}', sha), 'SOURCE_COMMIT must be a full Git SHA or unknown'"]

# Preserve the old appuser's uid/gid so existing log and staging volumes stay
# writable. Only those runtime directories are owned by the unprivileged user.
RUN ["python", "-c", "import os; os.makedirs('/app/logs', exist_ok=True); os.makedirs('/app/data/staging', exist_ok=True); os.chown('/app/logs', 1000, 1000); os.chown('/app/data', 1000, 1000); os.chown('/app/data/staging', 1000, 1000)"]
USER 1000:1000

EXPOSE 8000

# Migrate before serving; the worker overrides this command and never migrates.
CMD ["python", "-m", "app.startup"]
