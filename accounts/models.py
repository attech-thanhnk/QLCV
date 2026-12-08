"""Tổ chức và tài khoản, tổ chức giống Odoo (mục 2.1–2.2, 5 tài liệu thiết kế).

Department ~ hr.department · JobPosition ~ hr.job · Employee ~ hr.employee · User ~ res.users
"""

from functools import cached_property

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ObjectDoesNotExist
from django.db import models

from . import roles


class Department(models.Model):
    """Đơn vị, dạng cây không giới hạn cấp. Gốc là công ty (không lưu thành đơn vị, giống Odoo)."""

    code = models.CharField("Mã đơn vị", max_length=20, unique=True, help_text="Dùng làm tiền tố mã CV, VD: NCPT")
    name = models.CharField("Tên đơn vị", max_length=255)
    sequence = models.PositiveIntegerField("Thứ tự", default=100)
    parent = models.ForeignKey("self", verbose_name="Đơn vị cấp trên", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    manager = models.ForeignKey("Employee", verbose_name="Trưởng đơn vị", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    receives_tasks = models.BooleanField("Nhận việc", default=False, help_text="Bật để đơn vị xuất hiện trong ô Đơn vị chủ trì khi giao việc")
    task_seq = models.PositiveIntegerField("Số thứ tự mã CV đã cấp", default=0)
    is_active = models.BooleanField("Đang hoạt động", default=True)
    odoo_id = models.IntegerField("ID trong Odoo", null=True, blank=True, help_text="Để trống cho đến khi tích hợp ERP")

    class Meta:
        ordering = ["sequence", "code"]
        verbose_name = "Đơn vị"
        verbose_name_plural = "Đơn vị"

    def __str__(self):
        return self.name

    @property
    def level(self):
        n, node = 1, self
        while node.parent_id:
            n, node = n + 1, node.parent
        return n

    def descendant_ids(self, include_self=True):
        """Id của đơn vị này và mọi đơn vị cấp dưới. Cây nhỏ (< vài trăm nút) nên duyệt từng tầng là đủ."""
        ids = [self.pk] if include_self else []
        frontier = [self.pk]
        while frontier:
            frontier = list(Department.objects.filter(parent_id__in=frontier).values_list("pk", flat=True))
            ids += frontier
        return ids


class JobPosition(models.Model):
    """Danh mục chức danh chuẩn (hr.job)."""

    name = models.CharField("Chức danh", max_length=255, unique=True)
    is_active = models.BooleanField("Đang dùng", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Chức danh"
        verbose_name_plural = "Danh mục chức danh"

    def __str__(self):
        return self.name


class Employee(models.Model):
    """Hồ sơ nhân viên (hr.employee). Có hồ sơ chưa chắc có tài khoản."""

    class Type(models.TextChoices):
        OFFICIAL = "official", "Nhân viên chính thức"
        PROBATION = "probation", "Nhân viên thử việc"
        CONTRACTOR = "contractor", "Nhân viên khoán"
        OTHER = "other", "Khác"

    qlns_id = models.CharField("UserID QLNS", max_length=50, unique=True, null=True, blank=True, help_text="Khóa đồng bộ với QLNS")
    code = models.CharField("Mã nhân viên", max_length=30, unique=True, null=True, blank=True)
    full_name = models.CharField("Họ tên", max_length=255)
    department = models.ForeignKey(Department, verbose_name="Đơn vị", on_delete=models.PROTECT, related_name="employees")
    job = models.ForeignKey(JobPosition, verbose_name="Chức danh (danh mục)", null=True, blank=True, on_delete=models.SET_NULL, related_name="employees")
    job_title = models.CharField("Chức danh hiển thị", max_length=255, blank=True)
    employee_type = models.CharField("Loại nhân viên", max_length=20, choices=Type.choices, default=Type.OFFICIAL)
    work_email = models.EmailField("Email công việc", blank=True)
    manager = models.ForeignKey("self", verbose_name="Người quản lý trực tiếp", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    is_active = models.BooleanField("Đang làm việc", default=True)
    odoo_id = models.IntegerField("ID trong Odoo", null=True, blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="Tài khoản", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="employee",
    )

    class Meta:
        ordering = ["department__sequence", "full_name"]
        verbose_name = "Nhân viên"
        verbose_name_plural = "Nhân viên"

    def __str__(self):
        return f"{self.full_name} ({self.department.code})"


class User(AbstractUser):
    """Tài khoản đăng nhập (res.users). Tên đăng nhập = email công ty."""

    must_change_password = models.BooleanField("Bắt buộc đổi mật khẩu", default=False)

    class Meta:
        verbose_name = "Tài khoản"
        verbose_name_plural = "Tài khoản"

    @cached_property
    def role_names(self):
        return set(self.groups.values_list("name", flat=True))

    @property
    def role_list(self):
        """Vai trò theo thứ tự cố định, để hiển thị."""
        return [r for r in roles.ALL_ROLES if r in self.role_names]

    @property
    def employee_or_none(self):
        try:
            return self.employee
        except ObjectDoesNotExist:
            return None

    @property
    def department(self):
        emp = self.employee_or_none
        return emp.department if emp else None

    @property
    def display_name(self):
        emp = self.employee_or_none
        return emp.full_name if emp else (self.get_full_name() or self.username)

    @property
    def is_admin_role(self):
        return self.is_superuser or roles.ADMIN in self.role_names

    @property
    def is_leader(self):
        return roles.LEADER in self.role_names

    @property
    def is_office(self):
        return roles.OFFICE in self.role_names

    @property
    def sees_all_tasks(self):
        return self.is_admin_role or self.is_leader or self.is_office

    @property
    def is_unit(self):
        return roles.UNIT in self.role_names and self.department is not None

    @property
    def is_staff_member(self):
        return roles.STAFF in self.role_names and self.employee_or_none is not None
