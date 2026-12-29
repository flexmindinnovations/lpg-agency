"""Application configuration.

Settings are loaded from environment variables through Pydantic v2's
``BaseSettings``. This is the single place the application reads configuration:
``os.environ`` is never consulted elsewhere, so every knob is discoverable,
typed, and validated at startup rather than at first use.

Failing loudly at startup on missing or malformed configuration is deliberate.
A service that boots with a silently-defaulted database URL and only fails on
the first request is far harder to diagnose than one that refuses to start.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["local", "dev", "uat", "qa", "staging", "production"]


def _os_environ() -> dict[str, str]:
    """Indirection so the precedence rule above stays testable."""
    return dict(os.environ)


def generate_rs256_keypair() -> tuple[str, str]:
    """A new RS256 keypair as `(private_pem, public_pem)`; never logged.

    A `local` run with no keys configured uses one for the life of the
    process. Every other environment must supply its own, which
    `scripts/generate_jwt_keys.py` writes into an env file. 2048 bits matches
    the minimum RS256 key size PyJWT's `cryptography` backend expects.
    """
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public_pem = (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )
    return private_pem, public_pem


class Settings(BaseSettings):
    """Runtime configuration, sourced from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="LPG_",
        extra="ignore",
        case_sensitive=False,
    )

    # -- Application ------------------------------------------------------
    app_name: str = "LPG Agency Management Platform"
    app_version: str = "0.1.0"
    environment: Environment = "local"
    debug: bool = False

    # -- API --------------------------------------------------------------
    api_v1_prefix: str = "/api/v1"
    docs_enabled: bool = True

    # -- CORS -------------------------------------------------------------
    # Defaults cover the Nx dev server only. Production origins are supplied
    # by environment; a wildcard is rejected outright in non-local
    # environments (see model_post_init below).
    #
    # NoDecode is required: without it pydantic-settings tries to JSON-decode
    # any complex-typed field before validators run, so the natural
    # comma-separated form ("a,b") raises a parse error rather than reaching
    # the validator below.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:4200"]
    )
    cors_allow_credentials: bool = True
    #: Public origin of the Dashboard, used to build the absolute links in
    #: invite / set-password / reset-password emails.
    dashboard_url: str = "http://localhost:4200"

    # -- Database ---------------------------------------------------------
    # The application connects as a non-superuser role without BYPASSRLS, so
    # PostgreSQL Row-Level Security remains an effective tenant-isolation
    # backstop (ADR-017). Hosted on Supabase (ADR-027); local development uses
    # the docker compose PostgreSQL.
    #
    # No credential is ever hardcoded. The default below points at the local
    # docker compose stack whose password is worthless outside the container.
    # Two ways to configure the connection, in precedence order:
    #
    #   1. LPG_DATABASE_URL      — a complete DSN. Wins if set.
    #   2. LPG_DB_HOST/PORT/NAME/USER/PASSWORD — discrete parts, composed below.
    #
    # The discrete form exists because it is what a hosting provider hands you,
    # and because rotating a password should touch one variable rather than
    # require rewriting a whole DSN. Composition URL-encodes the password, so
    # characters Supabase happily issues — @ : / ? # — cannot silently corrupt
    # the connection string. Hand-assembling a DSN with such a password
    # produces a confusing "could not translate host name" rather than an
    # authentication error.
    database_url: PostgresDsn = Field(
        default=PostgresDsn(
            "postgresql+asyncpg://lpg_app:dev_only_not_a_real_secret@localhost:5433/lpg_dev"
        )
    )

    db_host: str | None = None
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "postgres"
    db_user: str | None = None
    # SecretStr so the value never appears in a repr, a log line, or a
    # validation error message.
    db_password: SecretStr | None = None

    # Alembic connects separately, for two reasons: migrations run as the
    # elevated role rather than the application role
    # (`06-database-architecture.md` §10), and they need a *direct* connection
    # rather than a transaction-mode pooler, which cannot support the
    # session-level state some DDL requires.
    #
    # Falls back to `database_url` when unset, which is correct for local
    # development where both are the same host.
    migration_database_url: PostgresDsn | None = None

    # asyncpg's `ssl` connect parameter (libpq-style: "require", "verify-full",
    # etc. — passed straight through as the DSN's `ssl` query param). Unset
    # locally, where the docker compose Postgres speaks plain TCP. Managed
    # providers that mandate TLS on the wire (e.g. DigitalOcean Managed
    # PostgreSQL) need this set; "require" encrypts the connection without
    # validating the server certificate against a CA bundle, which is enough
    # to satisfy that enforcement without also provisioning the CA cert.
    db_ssl_mode: str | None = None

    database_echo: bool = False
    database_pool_size: int = Field(default=10, ge=1, le=100)
    database_max_overflow: int = Field(default=5, ge=0, le=100)
    database_pool_timeout_seconds: int = Field(default=30, ge=1)

    # asyncpg caches prepared statements per connection. Behind a
    # transaction-mode pooler (Supabase's Supavisor, or PgBouncer) a connection
    # is handed to a different client between statements, so a cached prepared
    # statement is looked up on a backend that never prepared it — surfacing as
    # intermittent "prepared statement does not exist" errors under load, which
    # are miserable to diagnose because they do not reproduce at low traffic.
    #
    # Set to 0 when connecting through a transaction pooler. Left at the
    # default for direct connections, where caching is a genuine win.
    database_statement_cache_size: int = Field(default=100, ge=0)

    # -- Redis ------------------------------------------------------------
    # Serves cache, sessions, rate limiting, the job queue, and the real-time
    # Pub/Sub backplane (ADR-015). A critical dependency, monitored as one.
    redis_url: RedisDsn = Field(default=RedisDsn("redis://localhost:56379/0"))

    # -- File storage (ADR-068) --------------------------------------------
    # Uploads live on this server's disk: each agency has its own server, so no
    # object store or credentials are needed. In Docker the directory is a
    # persistent named volume (see infrastructure/deploy/docker-compose.prod.yml).
    storage_local_dir: str = "./data/uploads"
    # Origin that signed file links point at (the API is served under it). Falls
    # back to `dashboard_url`, which is the same origin in production.
    storage_public_base_url: str = ""
    # HMAC key for signed file links; falls back to `kyc_encryption_key`.
    storage_url_signing_key: SecretStr | None = None
    # Images are stored twice: the untouched original and a WebP copy whose
    # long edge is capped at `storage_image_max_px`.
    storage_image_max_px: int = Field(default=1600, ge=200, le=8000)
    storage_image_quality: int = Field(default=80, ge=30, le=100)
    # Readiness logs a warning when free disk drops below this percentage.
    storage_low_space_percent: int = Field(default=15, ge=1, le=90)

    # -- Push notifications (FCM, Phase 19) ------------------------------
    # Firebase Cloud Messaging HTTP v1. Left empty by default: the
    # notification job falls back to `StubPushChannel` (logs, sends
    # nothing), so every environment works without Firebase wired up.
    #
    # Supply the service-account key either as a filesystem path
    # (`fcm_credentials_path`, convenient in local dev — the downloaded
    # JSON file) or inline (`fcm_credentials_json`, the file's *contents*,
    # better for secret managers). Path wins if both are set.
    # `fcm_project_id` is read from the key JSON if not set explicitly.
    fcm_credentials_path: str = ""
    fcm_credentials_json: SecretStr = SecretStr("")
    fcm_project_id: str = ""

    # -- SMS (OTP + order updates) ----------------------------------------
    # `stub` (the default) logs and sends nothing, so every environment works
    # without a provider; OTPs then go through `LoggingOtpDelivery` as before.
    # `msg91` sends through MSG91's Flow API. Sender ID, DLT entity ID and
    # the DLT template each MSG91 template is bound to are configured on the
    # MSG91 side, so only the auth key and the MSG91 template IDs live here.
    #
    # DLT allows only registered templates, so every message needs an ID;
    # a message whose ID is unset fails (and is logged as failed) rather
    # than going out as free text. Template wording and variable names:
    # `planning/features/36-sms-gateway/PLAN.md`.
    sms_provider: Literal["stub", "msg91"] = "stub"
    sms_request_timeout_seconds: float = Field(default=10.0, gt=0)
    msg91_auth_key: SecretStr = SecretStr("")
    msg91_base_url: str = "https://control.msg91.com"
    sms_template_login_otp: str = ""
    sms_template_delivery_otp: str = ""
    sms_template_booking_confirmed: str = ""
    sms_template_out_for_delivery: str = ""
    sms_template_delivery_confirmed: str = ""

    # -- Observability ----------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = True
    correlation_id_header: str = "X-Correlation-ID"

    # -- Health -----------------------------------------------------------
    health_check_timeout_seconds: float = Field(default=3.0, gt=0)

    # -- Identity / Authentication (Phase 6, ADR-035) ----------------------
    # RS256 JWT signing. `jwt_private_key` is PEM, never logged (SecretStr).
    # Left unset by default: `model_post_init` generates an ephemeral,
    # process-lifetime keypair when `environment` is exactly `"local"`
    # (tokens stop verifying across a restart — acceptable there, nowhere
    # else). Every other environment (including `dev`/`uat`, which run
    # against the same local docker Postgres but are *not* `is_local`) must
    # supply real PEM values. No committed file carries any: the example files
    # leave them empty and `scripts/generate_jwt_keys.py` writes a pair into
    # the copied `.env`. A PEM's embedded newlines don't survive
    # a single-line env var, so both fields accept `\n`-escaped input and
    # unescape it — see the validator below.
    jwt_private_key: SecretStr | None = None
    jwt_public_key: str | None = None
    jwt_issuer: str = "lpg-agency-platform"
    jwt_access_token_ttl_seconds: int = Field(default=900, gt=0)  # 15 minutes, §1
    refresh_token_ttl_days: int = Field(default=30, gt=0)
    # How long after a refresh token is rotated the same token is still
    # answered with a fresh pair (a lost response, not theft). 0 turns it off.
    refresh_token_reuse_grace_seconds: int = Field(default=120, ge=0, le=900)

    # Argon2id cost parameters (`08-security-architecture.md` §1). Defaults
    # follow OWASP's current baseline recommendation for Argon2id (m=19 MiB,
    # t=2, p=1) — deliberately configurable per-environment rather than
    # hardcoded, since the right cost is a function of the host's CPU
    # budget, not a universal constant.
    password_argon2_time_cost: int = Field(default=2, ge=1)
    password_argon2_memory_cost_kib: int = Field(default=19_456, ge=8)
    password_argon2_parallelism: int = Field(default=1, ge=1)

    # NIST 800-63B-style policy: length-focused, no forced composition
    # rules. Unspecified in the SRS (`docs/srs/security.md` §1/§9 flag this
    # as "pending confirmation") — this is a reasonable, configurable
    # default, not a business decision baked into code.
    password_min_length: int = Field(default=12, ge=8)
    login_lockout_threshold: int = Field(default=5, ge=1)
    login_lockout_duration_minutes: int = Field(default=15, gt=0)

    otp_length: int = Field(default=6, ge=4, le=10)
    otp_ttl_seconds: int = Field(default=300, gt=0)  # 5 minutes, §1
    # The delivery OTP is issued when the driver departs and checked at the
    # doorstep, often hours later — the 5-minute login TTL expired it before
    # most drivers arrived. 24 hours covers a full delivery day.
    delivery_otp_ttl_seconds: int = Field(default=86400, gt=0)
    # The gas-leak emergency number the customer app shows when a tenant has
    # not configured its own (`emergency_helpline_number`): 1906, India's
    # national LPG emergency helpline.
    emergency_helpline_number: str = "1906"
    otp_request_rate_limit_per_hour: int = Field(default=5, ge=1)

    password_reset_token_ttl_seconds: int = Field(default=3600, gt=0)

    # One-time setup links a Super Admin issues (Create agency, Add admin, New
    # setup link). Much longer than a forgot-password link because they are
    # relayed by hand - there is no email provider yet - and the recipient may
    # not open them for hours. Still single-use.
    setup_link_ttl_seconds: int = Field(default=86_400, gt=0)

    # Dev-only: log the OTP code / reset link instead of sending it, since no
    # SMS/email provider exists in this codebase yet (Phase 14). Guarded
    # separately from `is_local` so it can never be flipped on by a
    # misconfigured non-local `.env` — see `model_post_init`.
    otp_delivery_dev_mode: bool = False

    # -- Field-level encryption at rest (Phase 8) ---------------------------
    # `customer.kyc_document.doc_reference` is documented as "app-layer
    # encrypted" (`03-database-schema.md`) — a Fernet key (32 url-safe-base64
    # bytes), used by `FernetFieldEncryptor`. Same unset-by-default pattern
    # as `jwt_private_key`: `model_post_init` generates an ephemeral,
    # process-lifetime key only when `environment` is exactly `"local"`
    # (encrypted values stop decrypting across a restart — acceptable there,
    # nowhere else). Every other environment must supply a real key.
    kyc_encryption_key: SecretStr | None = None

    # -- AI Model Gateway (Phase 21 substrate, ADR-045) ---------------------
    # `ai_provider` picks the adapter class in `infrastructure/ai/factory.py`
    # — this is the entire "provider configurable" story; a second provider
    # means a new adapter + a new branch there, nothing here changes except
    # this default. Left unset by default (`gemini_api_key`): every gateway
    # call degrades to a provider-error `None` rather than crashing at
    # import time, the same stub-fallback-on-unset-secret pattern as
    # `fcm_credentials_json`.
    ai_provider: str = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.6-flash"
    # `ai_provider="anthropic"` (ADR-055). `anthropic_effort` is the main
    # cost lever for chat traffic; a cheaper model is a one-variable change.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"

    # -- WhatsApp Cloud API (ADR-055) ---------------------------------------
    # Meta's credentials for the agency's WhatsApp Business number(s). One
    # Meta app can serve several agencies' numbers: each tenant maps its own
    # number with the `whatsapp_phone_number_id` Tenant Configuration key,
    # and the webhook routes inbound messages by that id. Unset by default:
    # the webhook then refuses every request (no verify token, no app secret
    # to check signatures with), and sending degrades to a logged no-op.
    whatsapp_access_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_graph_api_version: str = "v23.0"

    # -- OMC Rate Ingestion (AI Operational Intelligence, Horizon 1 Stage 3) --
    # `omc_rate_provider` picks the adapter class in
    # `infrastructure/pricing/factory.py`, same "provider configurable"
    # story as `ai_provider` above. Defaults to `"none"` —
    # `NullOmcRateSource`, the documented placeholder — because no
    # scrapeable public OMC source was found (see `infrastructure/pricing/
    # omc_scraper.py`'s module docstring for what was actually tried).
    omc_rate_provider: str = "none"

    # -- Map search and road paths (feature 82, ADR-083) --------------------
    # LocationIQ, free plan: 5,000 requests a day, 2 a second, shared with the
    # driver and customer apps, which use the same key. Read from the
    # environment only (`LPG_LOCATIONIQ_API_KEY`); never committed, never sent
    # to a browser. Unset = place search answers "unavailable" and the admin
    # types a route's start and end by hand.
    locationiq_api_key: SecretStr | None = None
    locationiq_base_url: str = "https://api.locationiq.com/v1"
    locationiq_timeout_seconds: float = Field(default=4.0, gt=0)
    #: The free plan lets answers be kept at most 48 hours; stay well inside.
    place_search_cache_ttl_seconds: int = Field(default=24 * 3600, ge=0, le=48 * 3600)

    # -- Online payments (Razorpay, ADR-053) -------------------------------
    # `payments_provider` picks the adapter in `infrastructure/payments/
    # factory.py`. Credentials are unset by default: payment endpoints then
    # answer 503 rather than calling Razorpay unauthenticated. Use the test
    # key pair (`rzp_test_…`) everywhere except production; production
    # refuses a test key (see `model_post_init`). The webhook secret is the
    # one entered when creating the webhook in the Razorpay dashboard.
    payments_provider: str = "razorpay"
    #: Explicit opt-in for `payments_provider="mock"` in production (demo
    #: before real Razorpay keys exist). Ignored by every other provider.
    payments_allow_mock: bool = False
    #: Explicit opt-in to run `rzp_test_…` keys in production (Razorpay test
    #: mode before go-live: payment links work, no real money moves). Switch
    #: it off, and use `rzp_live_…` keys, to take real payments.
    payments_allow_test_keys: bool = False
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr | None = None
    razorpay_webhook_secret: SecretStr | None = None
    razorpay_api_base_url: str = "https://api.razorpay.com/v1"
    razorpay_timeout_seconds: float = Field(default=10.0, gt=0)
    # Razorpay requires a link to live at least 15 minutes.
    payment_link_ttl_minutes: int = Field(default=1440, ge=16)
    # Page the customer's browser returns to after paying. Leave blank to use
    # `<dashboard_url>/payment-result` (see `payment_return_url`).
    payment_link_callback_url: str = ""

    @property
    def payment_return_url(self) -> str:
        """Where Razorpay sends the customer's browser after the hosted page
        (feature 88): the explicit `payment_link_callback_url` if one is set,
        else the dashboard's public result page. A dashboard that is not on
        https (a local run) gets none, so the customer simply stays on
        Razorpay's page, as before.
        """
        if self.payment_link_callback_url:
            return self.payment_link_callback_url
        origin = self.dashboard_url.rstrip("/")
        return f"{origin}/payment-result" if origin.startswith("https://") else ""

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        """Accept a comma-separated string, since that is how env vars arrive.

        Also tolerates a JSON array, so both ``a,b`` and ``["a","b"]`` work —
        deployment tooling produces one or the other depending on the platform,
        and neither should be a configuration trap.
        """
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                return [str(origin).strip() for origin in parsed]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator(
        "anthropic_api_key",
        "whatsapp_access_token",
        "whatsapp_app_secret",
        "whatsapp_verify_token",
        "storage_url_signing_key",
        "jwt_private_key",
        "jwt_public_key",
        mode="before",
    )
    @classmethod
    def _blank_secret_is_unset(cls, value: object) -> object:
        """`LPG_WHATSAPP_APP_SECRET=` (as in the env templates) means unset,
        not an empty secret: an empty HMAC key or verify token would accept
        anything anyone sends."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("jwt_private_key", "jwt_public_key", mode="before")
    @classmethod
    def _unescape_pem_newlines(cls, value: object) -> object:
        """A PEM's real newlines don't survive a single-line env var — accept
        the literal two-character sequence ``\\n`` and turn it back into an
        actual newline, so `.env.dev.example`/`.env.uat.example` can carry a
        working keypair as an ordinary `KEY=value` line.
        """
        if isinstance(value, str):
            return value.replace("\\n", "\n")
        return value

    @staticmethod
    def _compose_dsn(
        *,
        host: str,
        port: int,
        name: str,
        user: str,
        password: str | None,
        ssl_mode: str | None,
    ) -> str:
        """Build an asyncpg DSN from discrete parts, encoding the credentials."""
        from urllib.parse import quote

        # `safe=""` so every reserved character is encoded. A password
        # containing "@" would otherwise be read as the host separator.
        credentials = quote(user, safe="")
        if password:
            credentials += f":{quote(password, safe='')}"
        dsn = f"postgresql+asyncpg://{credentials}@{host}:{port}/{name}"
        if ssl_mode:
            dsn += f"?ssl={quote(ssl_mode, safe='')}"
        return dsn

    @property
    def effective_database_url(self) -> str:
        """Connection string the application should use.

        An explicit ``LPG_DATABASE_URL`` wins; otherwise the discrete
        ``LPG_DB_*`` parts are composed. Falls back to the local default.
        """
        if self.db_host and self.db_user and "LPG_DATABASE_URL" not in _os_environ():
            return self._compose_dsn(
                host=self.db_host,
                port=self.db_port,
                name=self.db_name,
                user=self.db_user,
                password=self.db_password.get_secret_value() if self.db_password else None,
                ssl_mode=self.db_ssl_mode,
            )
        return str(self.database_url)

    @property
    def effective_migration_url(self) -> str:
        """Connection string Alembic should use.

        Falls back to the application URL when no separate migration URL is
        configured — correct locally, where both are the same host.
        """
        return str(self.migration_database_url or self.effective_database_url)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_local(self) -> bool:
        return self.environment == "local"

    def model_post_init(self, __context: object) -> None:
        """Reject configurations that are unsafe outside local development."""
        if not self.is_local:
            if "*" in self.cors_origins:
                msg = f"Wildcard CORS origin is not permitted in environment {self.environment!r}"
                raise ValueError(msg)
            if self.debug:
                msg = f"debug must be disabled in environment {self.environment!r}"
                raise ValueError(msg)
            if self.otp_delivery_dev_mode:
                msg = f"otp_delivery_dev_mode must be disabled in environment {self.environment!r}"
                raise ValueError(msg)
        if self.is_production and self.payments_provider == "mock" and not self.payments_allow_mock:
            msg = (
                "The mock payments provider needs LPG_PAYMENTS_ALLOW_MOCK=true in production, "
                "because staff can mark its links paid without any money moving"
            )
            raise ValueError(msg)
        if (
            self.is_production
            and self.razorpay_key_id.startswith("rzp_test_")
            and not self.payments_allow_test_keys
        ):
            msg = (
                "A Razorpay test key (rzp_test_…) needs LPG_PAYMENTS_ALLOW_TEST_KEYS=true "
                "in production"
            )
            raise ValueError(msg)

        # Matches `db_password`'s existing precedent: an unset secret isn't
        # hard-validated at Settings-construction (that would make every
        # narrow, non-JWT-related test in this suite need a real keypair) —
        # it fails later, at actual use (`PyJwtSigner` raises if constructed
        # with `None` keys), the same place a missing `db_password` fails at
        # connection time rather than here.
        if self.jwt_private_key is None and self.jwt_public_key is None and self.is_local:
            private_pem, public_pem = generate_rs256_keypair()
            self.jwt_private_key = SecretStr(private_pem)
            self.jwt_public_key = public_pem

        if self.kyc_encryption_key is None and self.is_local:
            from cryptography.fernet import Fernet

            self.kyc_encryption_key = SecretStr(Fernet.generate_key().decode("ascii"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings instance.

    Cached because configuration is immutable for the process lifetime, and
    because re-reading and re-validating on every dependency resolution would
    be pure overhead. Tests clear the cache via ``get_settings.cache_clear()``.
    """
    return Settings()
