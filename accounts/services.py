"""Thao tác trên tài khoản, dùng chung cho trang Quản trị và trang Django admin."""

import secrets

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import transaction

from . import roles
from .models import User

PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def temp_password():
    """Mật khẩu tạm dễ đọc (bỏ các ký tự dễ nhầm 0/O, 1/l/I). Người dùng phải đổi khi đăng nhập."""
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(10))


def sync_admin_flags(user):
    """Vai trò Quản trị hệ thống = được vào trang Django admin."""
    is_admin = user.groups.filter(name=roles.ADMIN).exists()
    if (user.is_staff, user.is_superuser) != (is_admin, is_admin):
        user.is_staff = user.is_superuser = is_admin
        user.save(update_fields=["is_staff", "is_superuser"])


def check_account(actor, user, role_names, is_active):
    """Kiểm tra trước khi lưu; gọi trong form để lỗi hiện ngay trên form."""
    if is_active and not role_names:
        raise ValidationError("Chọn ít nhất một vai trò, hoặc khóa tài khoản.")
    if user is not None and user.pk == actor.pk:
        if roles.ADMIN not in role_names:
            raise ValidationError("Không thể tự bỏ vai trò Quản trị hệ thống của chính mình.")
        if not is_active:
            raise ValidationError("Không thể tự khóa tài khoản của chính mình.")


@transaction.atomic
def save_account(actor, *, employee=None, user=None, username, role_names, is_active=True):
    """Tạo hoặc cập nhật tài khoản. Trả về (user, mật khẩu tạm nếu vừa tạo)."""
    username = username.strip().lower()
    role_names = set(role_names)
    check_account(actor, user, role_names, is_active)
    if User.objects.filter(username=username).exclude(pk=user.pk if user else None).exists():
        raise ValidationError(f"Tên đăng nhập {username} đã thuộc tài khoản khác.")

    password = None
    if user is None:
        password = temp_password()
        user = User(username=username, email=username, must_change_password=True)
        user.set_password(password)
    user.username = username
    if "@" in username:
        user.email = username
    user.is_active = is_active
    user.save()
    user.groups.set(Group.objects.filter(name__in=role_names))
    sync_admin_flags(user)
    if employee is not None and employee.user_id != user.pk:
        employee.user = user
        employee.save(update_fields=["user"])
    return user, password


def reset_password(user):
    password = temp_password()
    user.set_password(password)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password"])
    return password
