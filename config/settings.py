"""Configuración de ReWear. Todo lo sensible se lee de variables de entorno (.env)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(nombre, defecto=""):
    return os.environ.get(nombre, defecto)


def env_bool(nombre, defecto="0"):
    return env(nombre, defecto).strip().lower() in ("1", "true", "yes", "si", "sí")


SECRET_KEY = env("DJANGO_SECRET_KEY", "clave-solo-para-desarrollo-local")
DEBUG = env_bool("DJANGO_DEBUG", "0")
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "armario",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Base de datos principal (SQL): SQLite en un volumen de Docker -------------
DATA_DIR = Path(env("DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
    }
}

# --- Redis ---------------------------------------------------------------------
REDIS_HOST = env("REDIS_HOST", "redis")
REDIS_PORT = int(env("REDIS_PORT", "6379"))
REDIS_PASSWORD = env("REDIS_PASSWORD", "")
REDIS_URL = f"redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/0" if REDIS_PASSWORD else f"redis://{REDIS_HOST}:{REDIS_PORT}/0"

# Caché de Django en Redis (se usa para las sesiones). Las claves de OTP y de la
# caché de consultas se gestionan explícitamente en armario/services/redis_service.py.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
# Sesiones: Redis + respaldo en SQL (si Redis se reinicia, la sesión no se pierde).
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"

# --- MongoDB -------------------------------------------------------------------
MONGO_HOST = env("MONGO_HOST", "mongo")
MONGO_PORT = int(env("MONGO_PORT", "27017"))
MONGO_USER = env("MONGO_USER", "")
MONGO_PASSWORD = env("MONGO_PASSWORD", "")
MONGO_DB = env("MONGO_DB", "rewear")

# --- Neo4j ---------------------------------------------------------------------
NEO4J_URI = env("NEO4J_URI", "bolt://neo4j:7687")
NEO4J_USER = env("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = env("NEO4J_PASSWORD", "")

# --- Parámetros de la aplicación ----------------------------------------------
OTP_TTL_SEGUNDOS = int(env("OTP_TTL_SEGUNDOS", "120"))
OTP_MAX_INTENTOS = int(env("OTP_MAX_INTENTOS", "3"))
OTP_BLOQUEO_SEGUNDOS = int(env("OTP_BLOQUEO_SEGUNDOS", "300"))
OTP_MOSTRAR_EN_PANTALLA = env_bool("OTP_MOSTRAR_EN_PANTALLA", "1")
CACHE_CONSULTAS_TTL = int(env("CACHE_CONSULTAS_TTL", "60"))
CACHE_RECOMENDACIONES_TTL = int(env("CACHE_RECOMENDACIONES_TTL", "120"))
DEMO_PASSWORD = env("DEMO_PASSWORD", "rewear-demo-2026")

# Si es False, las señales no sincronizan con Redis/Mongo/Neo4j (lo usan los tests).
SINCRONIZACION_ACTIVA = True

# El código OTP se "envía" por consola (visible con `docker compose logs web`).
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-es"
TIME_ZONE = "Europe/Madrid"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inicio"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"armario": {"handlers": ["console"], "level": "INFO"}},
}
