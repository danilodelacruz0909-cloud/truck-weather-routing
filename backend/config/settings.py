"""Django settings. The app is stateless: no database, only an in-memory cache."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", BASE_DIR.parent / "frontend" / "dist"))

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-not-for-production")
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "corsheaders",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "OPTIONS": {"MAX_ENTRIES": 20000},
    }
}

# The built React app is served by WhiteNoise from the site root.
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None
WHITENOISE_INDEX_FILE = True
# Vite puts content-hashed files in /assets/, so browsers may cache them for good.
WHITENOISE_IMMUTABLE_FILE_TEST = lambda path, url: url.startswith("/assets/")

# In development the Vite dev server (port 5173) proxies /api, so CORS is only
# needed when the frontend is hosted on a different origin.
CORS_ALLOWED_ORIGINS = [o for o in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",") if o]

DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024  # relayed forecasts, 100 locations per request

USE_TZ = True
TIME_ZONE = "UTC"

# --- Third-party services -------------------------------------------------
OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")
OPEN_METEO_URL = os.environ.get("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
PHOTON_URL = os.environ.get("PHOTON_URL", "https://photon.komoot.io/api/")
HTTP_USER_AGENT = "truck-weather-routing/1.0"

# --- Trip model -----------------------------------------------------------
TRUCK_MAX_SPEED_MPH = float(os.environ.get("TRUCK_MAX_SPEED_MPH", "65"))
ALLOWED_INTERVALS_MI = (10, 25, 50)
# Open-Meteo's free tier allows about 600 locations per minute. A trip uses up
# to 300 checkpoints plus 220 heatmap nodes, which fits with some headroom.
MAX_WEATHER_POINTS = 300
MAX_HEATMAP_NODES = 220
OPEN_METEO_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "")  # optional paid plan
FORECAST_HORIZON_DAYS = 15

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
