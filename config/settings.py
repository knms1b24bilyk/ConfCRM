import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("CRM_SECRET_KEY", "insecure-local-demo-only-not-for-deployment")
DEBUG = os.environ.get("CRM_DEBUG", "1") == "1"
if not DEBUG and not os.environ.get("CRM_SECRET_KEY"):
    raise RuntimeError("CRM_SECRET_KEY is required outside local demo mode")
ALLOWED_HOSTS = os.environ.get("CRM_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
                  "django.contrib.messages", "django.contrib.staticfiles", "events"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
              "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
              "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware",
              "django.middleware.clickjacking.XFrameOptionsMiddleware"]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND":"django.template.backends.django.DjangoTemplates","APP_DIRS":True,
              "OPTIONS":{"context_processors":["django.template.context_processors.request",
                   "django.contrib.auth.context_processors.auth","django.contrib.messages.context_processors.messages"]}}]
DATABASES = {"default":{"ENGINE":"django.db.backends.sqlite3","NAME":os.environ.get("CRM_SQLITE_PATH",BASE_DIR/"db.sqlite3")}}
if os.environ.get("CRM_DB_NAME"):
    DATABASES["default"] = {"ENGINE":"django.db.backends.postgresql","NAME":os.environ["CRM_DB_NAME"],
          **{k:os.environ.get("CRM_DB_"+k,"") for k in ("HOST","PORT","USER","PASSWORD")}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
LANGUAGE_CODE = "uk"
TIME_ZONE = "Europe/Kyiv"
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "home"
