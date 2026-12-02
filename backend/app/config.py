from ipaddress import IPv4Network, IPv6Network, ip_network
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://govmap:govmap@localhost:5432/govmap"
    cors_origins: str = "http://localhost:3000"
    scheduler_enabled: bool = True
    # Interactive API docs (/docs, /redoc) and the OpenAPI schema map every
    # route, so they stay off unless explicitly enabled (e.g. for local work).
    api_docs_enabled: bool = False
    app_commit_sha: str = Field(default="unknown", pattern=r"^(unknown|[a-f0-9]{40})$")
    trusted_proxy_cidrs: str = ""
    upstream_max_concurrent_requests: int = Field(default=4, ge=1, le=32)
    congress_requests_per_hour: int = Field(default=4500, ge=1)
    fec_requests_per_hour: int = Field(default=900, ge=1)
    govinfo_requests_per_hour: int = Field(default=600, ge=1)
    upstream_budget_scope: Literal["shared", "api", "worker"] = "shared"
    total_congress_requests_per_hour: int = Field(default=4500, ge=1)
    total_fec_requests_per_hour: int = Field(default=900, ge=1)
    total_govinfo_requests_per_hour: int = Field(default=600, ge=1)

    # Credentials for the /internal/* ops endpoints. Left empty by default,
    # which keeps those endpoints locked (every request 401s) until real
    # values are set — secure by default. See app/routers/pipeline_status.py.
    internal_user: str = ""
    internal_password: str = ""

    # Optional: POST target for pipeline-failure alerts (e.g. an ntfy.sh or
    # Slack incoming webhook). Unset = failures are logged only.
    alert_webhook_url: str = ""

    # Congress.gov API key — required for the bills/votes pipelines (Increment 3).
    congress_gov_api_key: str = ""
    # The Congress being tracked. Bump to 120 in Jan 2027 (env-overridable so a
    # redeploy, not a code change, rolls the number over).
    congress_number: int = 119
    # Per-run cap on how many most-recently-updated bills to pull+enrich. Keeps
    # each refresh well under the 5,000 req/hr key limit; raise to widen
    # coverage toward the full corpus.
    congress_gov_bill_limit: int = 250
    # Wall-clock budget for one bills pull. Stays under the 30-min scheduler
    # interval and the deploy's 15-min refresh cap, so a slow Congress.gov ends
    # the run as 'partial' instead of stalling the deploy for hours.
    congress_gov_bills_max_seconds: int = Field(default=600, ge=60, le=1500)
    # Consecutive timeouts / connection failures / exhausted 429-5xx retries
    # after which a Congress.gov batch loop stops early (source is down).
    congress_max_consecutive_failures: int = Field(default=5, ge=1, le=50)
    # Rolling backfill: how many not-yet-enriched "stub" bills to enrich per
    # scheduled run (each bill ≈ 5 Congress.gov calls). Marches through the ~17k
    # sponsored-legislation stubs over successive runs, well under the hourly cap.
    bills_backfill_per_run: int = 200
    # Which session of the Congress (1 = first year, 2 = second) — builds the
    # House Clerk / Senate LIS roll-call URLs. 119th: 1=2025, 2=2026.
    congress_session: int = 2
    # Per-chamber count of most-recent roll-call votes re-pulled every run so
    # late corrections land. Votes of the session not yet stored are always
    # pulled in addition, so coverage never depends on when the DB was created.
    votes_limit: int = 100
    # Senate fallback (Voteview CSVs, used only when senate.gov refuses the
    # official LIS pull): reuse an already-staged Voteview pull younger than
    # this many hours instead of re-downloading ~3 MB from a free academic
    # service every 30-min run. Reuse never certifies official-feed freshness.
    # 0 = always re-download.
    voteview_min_refetch_hours: int = Field(default=6, ge=0, le=24)
    # Per-chamber cap on how many most-recently-updated committee meetings to
    # pull detail for (each meeting = 1 detail call). Covers recent + upcoming
    # activity across all committees; well under the hourly key limit.
    committee_meetings_limit: int = 300
    # Civilian nominations whose detail (detail + actions + single-nominee
    # positions, about 3 calls each) is fetched per run. Unchanged nominations
    # are skipped by updateDate, so the backlog clears over successive runs.
    nominations_detail_per_run: int = Field(default=150, ge=1, le=1000)
    # Detail batches one nominations refresh may run back-to-back while a
    # backlog remains, so a new database catches up in hours instead of days.
    nominations_max_batches_per_run: int = Field(default=4, ge=1, le=50)

    # GovInfo (api.data.gov) key for the Compilation of Presidential Documents
    # listing. Free key from https://api.data.gov/signup/. Empty = the GovInfo
    # pipeline records an explicit "not configured" error and is not retried.
    # Sent as the X-Api-Key header, never a URL param.
    govinfo_api_key: str = ""

    # OpenFEC (api.data.gov) key for campaign-finance totals (Increment 4).
    # Free key from https://api.data.gov/signup/. Empty = the finance pipeline
    # is skipped and records a non-fatal error, exactly like the bills pipeline
    # without a Congress.gov key. Sent as the X-Api-Key header, never a URL param.
    fec_api_key: str = ""
    # The FEC 2-year election cycle to pull totals for (even year). 119th
    # Congress → 2026; bump to 2028 in Jan 2027 (env-overridable, like
    # congress_number). Pulled in bulk per chamber, so it's a handful of calls.
    fec_cycle: int = 2026

    # HUD USPS ZIP→Congressional District crosswalk (huduser.gov) — the
    # authoritative ZIP→CD source (Census publishes no ZCTA↔CD relationship
    # file). Free token from https://www.huduser.gov/portal/dataset/uspszip-api.html.
    # Empty = the zip_crosswalk pipeline is skipped (non-fatal), like the others.
    hud_api_token: str = ""

    # Operator logs are stored on the persistent govmap-logs Docker volume.
    # See app/logging_setup.py and app/routers/report.py.
    log_dir: str = "/app/logs"

    # Coolify loads its whole .env into every Compose service, so a service can
    # receive a variable its own environment block never sets. Treat an empty
    # value as unset (matching Compose's ${VAR:-default}) instead of failing
    # to parse it; a non-empty invalid value still fails startup.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    @model_validator(mode="after")
    def validate_request_budget_shares(self) -> Self:
        for source in ("congress", "fec", "govinfo"):
            if getattr(self, f"{source}_requests_per_hour") > getattr(
                self, f"total_{source}_requests_per_hour"
            ):
                raise ValueError(f"{source} request share cannot exceed its total hourly budget")
        return self

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def validate_trusted_proxy_cidrs(cls, value: str) -> str:
        for cidr in value.split(","):
            if cidr.strip():
                network = ip_network(cidr.strip(), strict=False)
                if network.prefixlen == 0:
                    raise ValueError("trusted proxy CIDRs must not trust the entire internet")
        return value

    @property
    def trusted_proxy_networks(self) -> tuple[IPv4Network | IPv6Network, ...]:
        return tuple(
            ip_network(cidr.strip(), strict=False)
            for cidr in self.trusted_proxy_cidrs.split(",")
            if cidr.strip()
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
