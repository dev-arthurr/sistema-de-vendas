import os
from pathlib import Path
from dotenv import load_dotenv
from kombu import Queue

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-dev-key-trocar-em-producao",
)

DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.eventos",
    "apps.compras",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "ingressos_db"),
        "USER": os.getenv("POSTGRES_USER", "ingressos_user"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "ingressos_pass"),
        "HOST": os.getenv("POSTGRES_HOST", "db"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Celery e RabbitMQ
CELERY_BROKER_URL = os.getenv(
    "CELERY_BROKER_URL",
    f"amqp://{os.getenv('RABBITMQ_DEFAULT_USER', 'guest')}:"
    f"{os.getenv('RABBITMQ_DEFAULT_PASS', 'guest')}@"
    f"{os.getenv('RABBITMQ_HOST', 'rabbitmq')}:"
    f"{os.getenv('RABBITMQ_PORT', '5672')}//",
)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_MAX_RETRIES = 3
CELERY_RETRY_DELAY = int(os.getenv("CELERY_RETRY_DELAY", "5"))

CELERY_TASK_QUEUES = (
    Queue("pagamentos"),
    Queue("ingressos"),
    Queue("notificacoes"),
)

CELERY_TASK_ROUTES = {
    "apps.compras.tasks.processar_pagamento": {"queue": "pagamentos"},
    "apps.compras.tasks.emitir_ingressos": {"queue": "ingressos"},
    "apps.compras.tasks.enviar_notificacao": {"queue": "notificacoes"},
}

# Parâmetros da simulação assíncrona
PAGAMENTO_DELAY_MIN = float(os.getenv("PAGAMENTO_DELAY_MIN", "5"))
PAGAMENTO_DELAY_MAX = float(os.getenv("PAGAMENTO_DELAY_MAX", "10"))
EMISSAO_DELAY_MIN = float(os.getenv("EMISSAO_DELAY_MIN", "3"))
EMISSAO_DELAY_MAX = float(os.getenv("EMISSAO_DELAY_MAX", "5"))
NOTIFICACAO_DELAY_MIN = float(os.getenv("NOTIFICACAO_DELAY_MIN", "1"))
NOTIFICACAO_DELAY_MAX = float(os.getenv("NOTIFICACAO_DELAY_MAX", "2"))
PAGAMENTO_TAXA_APROVACAO = float(os.getenv("PAGAMENTO_TAXA_APROVACAO", "0.85"))
