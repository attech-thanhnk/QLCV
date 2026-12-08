from django.apps import AppConfig
from django.db.models.signals import post_migrate, post_save


def ensure_role_groups(sender, **kwargs):
    from django.contrib.auth.models import Group

    from .roles import ALL_ROLES, RENAMED

    for old, new in RENAMED.items():
        if not Group.objects.filter(name=new).exists():
            Group.objects.filter(name=old).update(name=new)
    for name in ALL_ROLES:
        Group.objects.get_or_create(name=name)


def superuser_has_admin_role(sender, instance, **kwargs):
    """Tài khoản tạo bằng createsuperuser cũng mang vai trò Quản trị, để form tài khoản hiển thị đúng."""
    if instance.is_superuser:
        from django.contrib.auth.models import Group

        from .roles import ADMIN

        group, _ = Group.objects.get_or_create(name=ADMIN)
        instance.groups.add(group)


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Tổ chức và tài khoản"

    def ready(self):
        post_migrate.connect(ensure_role_groups, sender=self)
        post_save.connect(superuser_has_admin_role, sender="accounts.User")
