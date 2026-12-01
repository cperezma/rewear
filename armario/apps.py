from django.apps import AppConfig


class ArmarioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "armario"

    def ready(self):
        from . import signals  # noqa: F401
