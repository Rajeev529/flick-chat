"""Which database runs where.

  * Your own machine (default)  -> SQLite file, even if a DATABASE_URL happens to be set.
  * Production (Render)         -> Supabase Postgres from DATABASE_URL. If it is missing the app refuses to start
                                   instead of silently falling back to an ephemeral SQLite file.

Production is detected from RENDER=true (Render sets it), DEBUG=0 or ENVIRONMENT=production.
To test Supabase from your laptop on purpose, set FORCE_DATABASE_URL=1.
"""
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit
from django.core.exceptions import ImproperlyConfigured


def is_production(env):
    return env.get("ENVIRONMENT") == "production" or env.get("RENDER") == "true" or env.get("DEBUG", "1") == "0"


def build_database(env, base_dir):
    """Return (DATABASES['default'], human readable label)."""
    prod = is_production(env)
    if prod or env.get("FORCE_DATABASE_URL") == "1":
        url = (env.get("DATABASE_URL") or "").strip()
        if not url:
            raise ImproperlyConfigured(
                "DATABASE_URL is not set. In production FlickChat needs your Supabase connection string "
                "(Supabase > Connect > Session pooler). See README > Deploy.")
        u = urlsplit(url)
        if u.scheme not in ("postgres", "postgresql"):
            raise ImproperlyConfigured("DATABASE_URL must start with postgresql:// (the Supabase connection string).")
        query = dict(parse_qsl(u.query))
        query.pop("pgbouncer", None)                      # Prisma-style flag, psycopg would reject it
        options = {"sslmode": query.pop("sslmode", "require"), "prepare_threshold": None}   # Supabase needs SSL; poolers dislike prepared statements
        options.update(query)
        pool = int(env.get("DB_POOL_MAX", "10"))     # Django's built-in pool: reuses TLS connections but never opens more than this many to Supabase
        if pool > 0: options["pool"] = {"min_size": 1, "max_size": pool, "timeout": 15}
        cfg = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(u.path.lstrip("/")) or "postgres",
            "USER": unquote(u.username or ""), "PASSWORD": unquote(u.password or ""),
            "HOST": u.hostname or "", "PORT": str(u.port or 5432),
            "CONN_MAX_AGE": 0 if pool > 0 else int(env.get("DB_CONN_MAX_AGE", "0")),   # Django requires 0 when its pool is on
            "CONN_HEALTH_CHECKS": True,
            "DISABLE_SERVER_SIDE_CURSORS": True,                    # required by the transaction pooler (port 6543), harmless elsewhere
            "OPTIONS": options,
        }
        return cfg, f"Supabase/Postgres {cfg['HOST']}:{cfg['PORT']} ({'production' if prod else 'forced locally'})"
    path = Path(env.get("DB_PATH") or (Path(base_dir) / "db.sqlite3"))
    return {"ENGINE": "django.db.backends.sqlite3", "NAME": path}, f"SQLite (local) {path}"
