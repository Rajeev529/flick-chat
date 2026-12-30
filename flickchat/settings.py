import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from .dbconf import build_database, is_production
BASE_DIR = Path(__file__).resolve().parent.parent

def _load_dotenv(path):  # tiny .env reader for local development (real environment variables always win)
    if path.is_file():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
_load_dotenv(BASE_DIR / ".env")

PRODUCTION = is_production(os.environ)
DEBUG = os.environ.get("DEBUG", "0" if PRODUCTION else "1") == "1"
SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    if PRODUCTION: raise ImproperlyConfigured("SECRET_KEY must be set in production (render.yaml generates one).")
    SECRET_KEY = "dev-only-insecure-key"
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")          # e.g. flickchat.onrender.com (set by Render)
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "" if PRODUCTION else "*").split(",") if h] + ([_render_host] if _render_host else [])
if PRODUCTION and not ALLOWED_HOSTS: raise ImproperlyConfigured("Set ALLOWED_HOSTS (or deploy on Render, which provides RENDER_EXTERNAL_HOSTNAME).")
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o] + ([f"https://{_render_host}"] if _render_host else [])
if PRODUCTION:   # Render terminates TLS in front of daphne
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = int(os.environ.get("HSTS_SECONDS", "0"))   # set 31536000 once HTTPS is confirmed working
INSTALLED_APPS = ["daphne", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.staticfiles", "django.contrib.sitemaps", "chat"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware", "django.middleware.http.ConditionalGetMiddleware"]
if not DEBUG: MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")   # right after SecurityMiddleware  # dev serves fresh files straight from app folders
ROOT_URLCONF = "flickchat.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request"]}}]
ASGI_APPLICATION = "flickchat.asgi.application"
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}  # swap for Redis when scaling
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
if PRODUCTION: STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"}}
DATABASES = {"default": {}}
DATABASES["default"], DB_LABEL = build_database(os.environ, BASE_DIR)   # local -> SQLite, production -> Supabase Postgres (see dbconf.py)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TURNSTILE_SITE = os.environ.get("TURNSTILE_SITE", "")
TURNSTILE_SECRET = os.environ.get("TURNSTILE_SECRET", "")
RAZORPAY_KEY = os.environ.get("RAZORPAY_KEY", "")
RAZORPAY_SECRET = os.environ.get("RAZORPAY_SECRET", "")
VIP_PLANS = {int(d): int(p) for d, p in (x.split(":") for x in os.environ.get("VIP_PLANS", "30:99,90:249").split(","))}  # days:rupees
GSC_VERIFICATION = os.environ.get("GSC_VERIFICATION", "")
