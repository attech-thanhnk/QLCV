"""Trang Quản trị (Django admin): đơn vị, chức danh, nhân viên + tài khoản, nhập QLNS."""

import os
import uuid
from pathlib import Path
from zipfile import BadZipFile

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path

from . import roles, services
from .forms import ImportForm, normalize_username
from .models import Department, Employee, JobPosition, User
from .qlns_import import import_qlns

admin.site.unregister(Group)  # vai trò chọn ngay trong form nhân viên / tài khoản
admin.ModelAdmin.show_facets = admin.ShowFacets.NEVER  # bỏ "Show counts" trong bộ lọc

ROLE_CHOICES = [(r, r) for r in roles.ALL_ROLES]
IMPORT_DIR = Path(settings.MEDIA_ROOT) / "imports"
IMPORT_SESSION_KEY = "qlns_import_file"


# ---------- Bộ lọc ----------

class LevelFilter(admin.SimpleListFilter):
    title = "cấp"
    parameter_name = "cap"

    def lookups(self, request, model_admin):
        return [("1", "Phòng ban / Trung tâm"), ("2", "Tổ / Đội / Đài")]

    def queryset(self, request, qs):
        if self.value() == "1":
            return qs.filter(parent__isnull=True)
        if self.value() == "2":
            return qs.filter(parent__isnull=False)
        return qs


class TopDepartmentFilter(admin.SimpleListFilter):
    """Lọc nhân viên theo phòng ban/trung tâm (gồm cả tổ/đài trực thuộc), thay vì liệt kê mọi tổ."""

    title = "phòng ban / trung tâm"
    parameter_name = "phong"

    def lookups(self, request, model_admin):
        return [(d.pk, d.name) for d in Department.objects.filter(parent__isnull=True)]

    def queryset(self, request, qs):
        if self.value():
            dept = Department.objects.filter(pk=self.value()).first()
            return qs.filter(department__in=dept.descendant_ids()) if dept else qs.none()
        return qs


class AccountFilter(admin.SimpleListFilter):
    title = "tài khoản"
    parameter_name = "tk"

    def lookups(self, request, model_admin):
        return [("co", "Đang dùng"), ("chua", "Chưa có"), ("khoa", "Đã khóa")]

    def queryset(self, request, qs):
        return {
            "co": lambda: qs.filter(user__is_active=True),
            "chua": lambda: qs.filter(user__isnull=True),
            "khoa": lambda: qs.filter(user__is_active=False),
        }.get(self.value(), lambda: qs)()


# ---------- Đơn vị, chức danh ----------

class ChildInline(admin.TabularInline):
    model = Department
    fk_name = "parent"
    fields = ("code", "name", "receives_tasks", "is_active")
    extra = 0
    show_change_link = True
    verbose_name_plural = "Tổ / Đội / Đài trực thuộc"


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "parent", "manager", "receives_tasks")
    list_editable = ("receives_tasks",)
    list_filter = (LevelFilter, "receives_tasks")
    search_fields = ("code", "name")
    autocomplete_fields = ("parent", "manager")
    readonly_fields = ("task_seq",)
    fieldsets = (
        (None, {"fields": ("code", "name", "parent", "manager", "receives_tasks", "is_active")}),
        ("Khác", {"classes": ("collapse",), "fields": ("sequence", "task_seq", "odoo_id")}),
    )
    inlines = [ChildInline]


@admin.register(JobPosition)
class JobPositionAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")
    search_fields = ("name",)


# ---------- Nhân viên + tài khoản ----------

class EmployeeForm(forms.ModelForm):
    """Hồ sơ nhân viên kèm phần tài khoản: tích vai trò là cấp tài khoản."""

    acc_username = forms.CharField(
        label="Tên đăng nhập", required=False,
        help_text="Email công ty. Gõ tên ngắn (VD: thanhnn) sẽ tự thêm đuôi email.",
    )
    acc_roles = forms.MultipleChoiceField(
        label="Vai trò", required=False, choices=ROLE_CHOICES, widget=forms.CheckboxSelectMultiple,
        help_text="Tích vai trò để cấp tài khoản; hệ thống tạo mật khẩu tạm và hiện sau khi lưu.",
    )
    acc_active = forms.BooleanField(label="Cho phép đăng nhập", required=False, initial=True)

    request_user = None  # gán trong EmployeeAdmin.get_form

    class Meta:
        model = Employee
        exclude = ["user"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        if user:
            self.fields["acc_username"].initial = user.username
            self.fields["acc_roles"].initial = user.role_list
            self.fields["acc_active"].initial = user.is_active
        else:
            self.fields["acc_username"].initial = self.instance.work_email

    def clean(self):
        data = super().clean()
        user = self.instance.user
        role_names = set(data.get("acc_roles") or [])
        username = normalize_username(data.get("acc_username"))
        data["acc_username"] = username
        data["wants_account"] = bool(user or role_names)
        if not data["wants_account"]:
            return data
        if not username:
            self.add_error("acc_username", "Nhập tên đăng nhập để cấp tài khoản.")
        elif User.objects.filter(username=username).exclude(pk=user.pk if user else None).exists():
            self.add_error("acc_username", f"{username} đã là tài khoản của người khác.")
        try:
            services.check_account(self.request_user, user, role_names, data.get("acc_active"))
        except ValidationError as exc:
            self.add_error("acc_roles", exc)
        return data


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    form = EmployeeForm
    list_display = ("full_name", "code", "department", "job_title", "account", "role_list")
    list_filter = (TopDepartmentFilter, AccountFilter, "is_active")
    list_select_related = ("department", "user")
    search_fields = ("full_name", "code", "work_email", "user__username")
    autocomplete_fields = ("department", "job", "manager")
    fieldsets = (
        (None, {"fields": ("full_name", "code", "department", "job_title", "job", "work_email", "manager", "is_active")}),
        ("Tài khoản đăng nhập", {"fields": ("acc_username", "acc_roles", "acc_active")}),
        ("Khác", {"classes": ("collapse",), "fields": ("employee_type", "qlns_id", "odoo_id")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("user__groups")

    @admin.display(description="Tài khoản", ordering="user__username")
    def account(self, emp):
        if not emp.user:
            return "—"
        return emp.user.username if emp.user.is_active else f"{emp.user.username} (đã khóa)"

    @admin.display(description="Vai trò")
    def role_list(self, emp):
        return ", ".join(emp.user.role_list) if emp.user else ""

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.request_user = request.user
        return form

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        d = form.cleaned_data
        if not d.get("wants_account"):
            return
        user, password = services.save_account(
            request.user, employee=obj, user=obj.user, username=d["acc_username"],
            role_names=d["acc_roles"], is_active=d["acc_active"],
        )
        if password:
            messages.success(request, f"Đã cấp tài khoản {user.username}. Mật khẩu tạm: {password} "
                                      "(người dùng phải đổi khi đăng nhập lần đầu).")

    # --- Đặt lại mật khẩu, nhập QLNS ---

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path("nhap-qlns/", view(self.import_view), name="accounts_employee_import"),
            path("<int:pk>/dat-lai-mat-khau/", view(self.reset_password_view), name="accounts_employee_reset_password"),
        ] + super().get_urls()

    def reset_password_view(self, request, pk):
        emp = get_object_or_404(Employee.objects.select_related("user"), pk=pk)
        if request.method != "POST" or not self.has_change_permission(request, emp):
            raise PermissionDenied
        if emp.user:
            password = services.reset_password(emp.user)
            messages.success(request, f"Mật khẩu tạm mới của {emp.user.username}: {password} "
                                      "(người dùng phải đổi khi đăng nhập lần đầu).")
        return redirect("admin:accounts_employee_change", emp.pk)

    def _discard_upload(self, request):
        name = request.session.pop(IMPORT_SESSION_KEY, None)
        if name:
            (IMPORT_DIR / name).unlink(missing_ok=True)

    def import_view(self, request):
        """Bước 1: tải file lên và xem trước (không lưu gì). Bước 2: xác nhận thì mới nhập."""
        if not self.has_change_permission(request):
            raise PermissionDenied
        context = {**self.admin_site.each_context(request), "opts": self.model._meta,
                   "title": "Nhập từ QLNS", "step": "upload", "form": ImportForm()}
        step = request.POST.get("step") if request.method == "POST" else None

        if step == "preview":
            form = ImportForm(request.POST, request.FILES)
            context["form"] = form
            if form.is_valid():
                self._discard_upload(request)
                IMPORT_DIR.mkdir(parents=True, exist_ok=True)
                name = f"{uuid.uuid4().hex}.xlsx"
                with open(IMPORT_DIR / name, "wb") as out:
                    for chunk in form.cleaned_data["file"].chunks():
                        out.write(chunk)
                try:
                    result = import_qlns(IMPORT_DIR / name, dry_run=True)
                except (ValueError, KeyError, BadZipFile) as exc:
                    (IMPORT_DIR / name).unlink(missing_ok=True)
                    form.add_error("file", f"Không đọc được file: {exc}")
                else:
                    request.session[IMPORT_SESSION_KEY] = name
                    context.update(step="preview", result=result, file_name=form.cleaned_data["file"].name,
                                   plan=[p for p in result.account_plan if p[4] == "Sẽ tạo"])

        elif step == "confirm":
            name = request.session.get(IMPORT_SESSION_KEY)
            if not name or not (IMPORT_DIR / name).exists():
                messages.error(request, "Phiên nhập đã hết hạn, vui lòng tải file lên lại.")
                return redirect("admin:accounts_employee_import")
            env_password = os.environ.get("QLCV_INITIAL_PASSWORD")
            password = env_password or services.temp_password()
            result = import_qlns(IMPORT_DIR / name, create_accounts=request.POST.get("accounts") == "on",
                                 initial_password=password)
            self._discard_upload(request)
            context.update(step="done", result=result, password=None if env_password else password,
                           plan=[p for p in result.account_plan if p[4] == "Đã tạo"])

        elif step == "cancel":
            self._discard_upload(request)
            return redirect("admin:accounts_employee_import")

        return TemplateResponse(request, "admin/accounts/employee/qlns_import.html", context)


# ---------- Tài khoản (gồm cả tài khoản không gắn nhân viên, VD: admin) ----------

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "display_name", "department", "role_list", "is_active")
    list_filter = ("groups", "is_active")
    search_fields = ("username", "employee__full_name")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Vai trò", {"fields": ("groups", "is_active", "must_change_password")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("username", "password1", "password2", "groups")}),
    )
    filter_horizontal = ()

    @admin.display(description="Vai trò")
    def role_list(self, user):
        return ", ".join(user.role_list)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "groups":
            kwargs["widget"] = forms.CheckboxSelectMultiple
            kwargs["queryset"] = Group.objects.filter(name__in=roles.ALL_ROLES)
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == "groups":
            field.label = "Vai trò"
            field.help_text = "Quản trị hệ thống được vào trang Quản trị này."
        return field

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        user = form.instance
        if user.pk == request.user.pk and not user.groups.filter(name=roles.ADMIN).exists():
            user.groups.add(Group.objects.get(name=roles.ADMIN))
            messages.warning(request, "Không thể tự bỏ vai trò Quản trị của chính mình.")
        services.sync_admin_flags(user)
