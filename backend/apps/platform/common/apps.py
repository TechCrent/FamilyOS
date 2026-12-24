from django.apps import AppConfig

# The apps whose rows the remembered answers are built from (request_cache.py): permissions,
# memberships, people and accounts, and finance access. Deletes are watched only on these, because
# a delete listener on a model turns off Django's fast (single-statement) delete for it.
REMEMBERED_FROM_APPS = ("authz", "authn", "identity", "families", "finance")


class CommonConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.platform.common"
    label = "common"

    def ready(self):
        from django.apps import apps
        from django.db.models.signals import m2m_changed, post_delete, post_save

        from .request_cache import forget

        # Any save forgets what this request remembered, so no answer is ever stale.
        post_save.connect(forget, dispatch_uid="request_cache_forget_save")
        for label in REMEMBERED_FROM_APPS:
            for model in apps.get_app_config(label).get_models():
                post_delete.connect(forget, sender=model, dispatch_uid=f"request_cache_forget_delete_{model._meta.label}")
                for field in model._meta.local_many_to_many:
                    through = field.remote_field.through
                    m2m_changed.connect(forget, sender=through, dispatch_uid=f"request_cache_forget_m2m_{through._meta.label}")
