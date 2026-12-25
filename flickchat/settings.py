import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-me")
DEBUG = os.environ.get("DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "*").split(",")
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]
if not DEBUG:
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
INSTALLED_APPS = ["daphne", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.staticfiles", "django.contrib.sitemaps", "chat"]
MIDDLEWARE = ["django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware", "django.middleware.http.ConditionalGetMiddleware"]
if not DEBUG: MIDDLEWARE.insert(0, "whitenoise.middleware.WhiteNoiseMiddleware")  # dev serves fresh files straight from app folders
ROOT_URLCONF = "flickchat.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request"]}}]
ASGI_APPLICATION = "flickchat.asgi.application"
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}  # swap for Redis when scaling
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.environ.get("DB_PATH", BASE_DIR / "db.sqlite3")}}  # guests never touch it
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TURNSTILE_SITE = os.environ.get("TURNSTILE_SITE", "")
TURNSTILE_SECRET = os.environ.get("TURNSTILE_SECRET", "")
RAZORPAY_KEY = os.environ.get("RAZORPAY_KEY", "")
RAZORPAY_SECRET = os.environ.get("RAZORPAY_SECRET", "")
VIP_PLANS = {int(d): int(p) for d, p in (x.split(":") for x in os.environ.get("VIP_PLANS", "30:99,90:249").split(","))}  # days:rupees
GSC_VERIFICATION = os.environ.get("GSC_VERIFICATION", "")
