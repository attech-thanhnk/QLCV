import tempfile
from pathlib import Path

import openpyxl
from django.contrib.auth import authenticate
from django.test import TestCase
from django.urls import reverse

from . import roles
from .models import Department, Employee, JobPosition, User
from .qlns_import import import_qlns, job_key

HEADER = ["STT", "Mã NV", "Họ và tên", "Ngày sinh", "Giới tính", "Bộ phận", "Tổ/nhóm", "Chức danh",
          "Loại nhân viên", "Di động", "Email", "BGĐ", "Trưởng bộ phận", "Người quản lý", "UserID QLNS"]

BGD, VP, TT = "01. Ban Giám đốc - Quản lý", "03. Văn phòng", "09. Trung tâm Bảo đảm kỹ thuật"
ROWS = [
    # mã, tên, bộ phận, tổ, chức danh, loại, email, bgđ, trưởng bp, quản lý, uid
    ("ld1", "Chủ Tịch", BGD, "Chưa thuộc tổ nhóm nào", "Chủ tịch Công ty", "Nhân viên chính thức", "ct@attech.com.vn", "x", "x", None, "1"),
    ("ld2", "Giám Đốc", BGD, "Chưa thuộc tổ nhóm nào", "Giám đốc Công ty", "Nhân viên chính thức", "gd@attech.com.vn", "x", "x", "Chủ Tịch", "2"),
    ("vp1", "Chánh VP", VP, "Lãnh đạo Văn phòng", "Chánh văn phòng", "Nhân viên chính thức", "cvp@attech.com.vn", None, "x", "Giám Đốc", "3"),
    ("vp2", "Nguyễn Văn A", VP, "Tổ Pháp lý - Tổng hợp", "Văn thư, Lưu trữ", "Nhân viên thử việc", "a1@attech.com.vn", None, None, "Chánh VP", "4"),
    ("dv1", "Phó Trung Tâm", TT, "Lãnh đạo", "Phó trưởng Trung tâm Bảo đảm kỹ thuật", "Nhân viên chính thức", "pt@attech.com.vn", None, "x", "Giám Đốc", "5"),
    ("dv2", "Nguyễn Văn A", TT, "Đài DVOR/DME Cà Mau", "Văn thư - Lưu trữ", "Nhân viên khoán", "a2@attech.com.vn", None, None, "Phó Trung Tâm", "6"),
    (None, "Trần Thị B", TT, "Đài DVOR/DME Cà Mau", "Đài Trưởng Đài dẫn đường", "Nhân viên chính thức", "b@attech.com.vn", None, None, "Nguyễn Văn A", "7"),
]


def write_xlsx(rows, folder):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEADER)
    for i, (code, name, dept, team, job, typ, email, bgd, head, mgr, uid) in enumerate(rows, 1):
        ws.append([i, code, name, "01/01/1980", "Nam", dept, team, job, typ, "0900000000", email, bgd, head, mgr, uid])
    path = Path(folder) / "qlns.xlsx"
    wb.save(path)
    return path


class ImportTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = write_xlsx(ROWS, self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_structure(self):
        res = import_qlns(self.path)
        self.assertEqual(res.rows, 7)
        bgd, vp, tt = (Department.objects.get(code=c) for c in ("BGD", "VP", "TTBDKT"))
        self.assertEqual(vp.name, "Văn phòng")
        self.assertFalse(bgd.receives_tasks)
        self.assertTrue(vp.receives_tasks)
        # "Lãnh đạo…", "Chưa thuộc tổ…" không thành tổ; tổ thật thành đơn vị cấp 2, chưa nhận việc.
        self.assertEqual(set(tt.children.values_list("name", flat=True)), {"Đài DVOR/DME Cà Mau"})
        dai = tt.children.get()
        self.assertEqual(dai.code, "TTBDKT.01")
        self.assertFalse(dai.receives_tasks)
        self.assertEqual(Employee.objects.get(qlns_id="5").department, tt)
        self.assertEqual(Employee.objects.get(qlns_id="7").department, dai)

    def test_jobs_merged_by_spelling(self):
        import_qlns(self.path)
        self.assertEqual(job_key("Văn thư, Lưu trữ"), job_key("Văn thư - Lưu trữ"))
        a1, a2 = Employee.objects.get(qlns_id="4"), Employee.objects.get(qlns_id="6")
        self.assertEqual(a1.job, a2.job)
        self.assertNotEqual(a1.job_title, a2.job_title)  # chức danh hiển thị giữ nguyên
        self.assertEqual(JobPosition.objects.count(), 6)

    def test_managers_and_heads(self):
        res = import_qlns(self.path)
        b = Employee.objects.get(qlns_id="7")
        # Trùng tên "Nguyễn Văn A": chọn người cùng trung tâm.
        self.assertEqual(b.manager.qlns_id, "6")
        self.assertEqual(Department.objects.get(code="BGD").manager.qlns_id, "1")
        self.assertTrue(any("Phó trưởng Trung tâm" in w for w in res.warnings))
        self.assertTrue(any("thiếu Mã NV" in w for w in res.warnings))
        self.assertTrue(any("họ tên trùng" in w for w in res.warnings))
        self.assertIsNone(Employee.objects.get(qlns_id="5").user)  # không có tài khoản nếu không yêu cầu

    def test_accounts_by_suggested_roles(self):
        res = import_qlns(self.path, create_accounts=True, initial_password="Init-Pass-123")
        self.assertEqual(res.accounts_created, 4)
        self.assertEqual(User.objects.count(), 4)
        gd = User.objects.get(username="gd@attech.com.vn")
        self.assertEqual(gd.role_names, {roles.LEADER})
        self.assertTrue(gd.must_change_password)
        self.assertEqual(User.objects.get(username="cvp@attech.com.vn").role_names, {roles.OFFICE, roles.UNIT})
        self.assertEqual(User.objects.get(username="pt@attech.com.vn").role_names, {roles.UNIT})
        self.assertFalse(User.objects.filter(username="b@attech.com.vn").exists())  # nhân viên chưa cấp

    def test_reimport_is_idempotent_and_deactivates_missing(self):
        import_qlns(self.path, create_accounts=True, initial_password="Init-Pass-123")
        user = User.objects.get(username="pt@attech.com.vn")
        user.groups.clear()  # Quản trị sửa vai trò: nhập lại không được ghi đè
        path2 = write_xlsx([r for r in ROWS if r[-1] != "7"], self.tmp.name)
        res = import_qlns(path2, create_accounts=True, initial_password="Init-Pass-123")
        self.assertEqual(res.employees_created, 0)
        self.assertEqual(res.employees_deactivated, 1)
        self.assertEqual(res.accounts_created, 0)
        self.assertEqual(Department.objects.count(), 5)  # BGD, VP, VP.01, TTBDKT, TTBDKT.01
        self.assertFalse(Employee.objects.get(qlns_id="7").is_active)
        self.assertEqual(User.objects.get(pk=user.pk).role_names, set())

    def test_team_named_like_department_is_the_department(self):
        tccb = "02. Phòng Tổ chức cán bộ - Lao động"
        rows = ROWS + [("tccb1", "Trưởng TCCB", tccb, "Tổ chức cán bộ - lao động", "Trưởng phòng TCCB-LĐ",
                        "Nhân viên chính thức", "tccb@attech.com.vn", None, "x", "Giám Đốc", "8")]
        import_qlns(write_xlsx(rows, self.tmp.name), create_accounts=True, initial_password="Init-Pass-123")
        dept = Department.objects.get(code="TCCB")
        self.assertFalse(dept.children.exists())
        self.assertEqual(User.objects.get(username="tccb@attech.com.vn").employee.department, dept)

    def test_team_missing_from_file_is_deactivated(self):
        import_qlns(self.path)
        rows = [r for r in ROWS if r[3] != "Đài DVOR/DME Cà Mau"]
        res = import_qlns(write_xlsx(rows, self.tmp.name))
        self.assertEqual(res.teams_deactivated, 1)
        self.assertFalse(Department.objects.get(code="TTBDKT.01").is_active)

    def test_dry_run_saves_nothing(self):
        res = import_qlns(self.path, create_accounts=True, initial_password="x", dry_run=True)
        self.assertEqual(res.accounts_created, 4)
        self.assertEqual(Employee.objects.count(), 0)
        self.assertEqual(Department.objects.count(), 0)


class LoginTests(TestCase):
    """Dùng EMAIL_DOMAIN mặc định attech.com.vn trong settings."""

    def setUp(self):
        self.user = User.objects.create_user(username="hoanggiang@attech.com.vn", password="Pass-12345", must_change_password=True)

    def test_login_with_short_name_or_full_email(self):
        self.assertEqual(authenticate(username="hoanggiang", password="Pass-12345"), self.user)
        self.assertEqual(authenticate(username="HoangGiang@attech.com.vn", password="Pass-12345"), self.user)
        self.assertIsNone(authenticate(username="hoanggiang", password="sai"))

    def test_must_change_password_first(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("tasks:list"))
        self.assertRedirects(r, reverse("password_change"))
        r = self.client.post(reverse("password_change"), {
            "old_password": "Pass-12345", "new_password1": "Moi-Rat-Manh-2026", "new_password2": "Moi-Rat-Manh-2026",
        })
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        self.assertEqual(self.client.get(reverse("tasks:list")).status_code, 200)


class AdminTests(TestCase):
    """Trang Danh mục mở được và vai trò Quản trị đồng bộ với quyền vào trang."""

    def setUp(self):
        from . import roles

        self.roles = roles
        self.admin = User.objects.create_superuser(username="admin", password="Pass-12345")
        self.client.force_login(self.admin)
        self.dept = Department.objects.create(code="NCPT", name="Phòng NCPT")
        Department.objects.create(code="NCPT.01", name="Tổ 1", parent=self.dept)
        self.emp = Employee.objects.create(full_name="Nguyễn Văn A", department=self.dept)

    def test_superuser_gets_admin_role(self):
        self.assertIn(self.roles.ADMIN, self.admin.groups.values_list("name", flat=True))

    def test_pages_open(self):
        urls = [
            reverse("admin:index"),
            reverse("admin:accounts_department_changelist") + "?cap=1",
            reverse("admin:accounts_department_change", args=[self.dept.pk]),
            reverse("admin:accounts_employee_changelist") + f"?phong={self.dept.pk}",
            reverse("admin:accounts_employee_change", args=[self.emp.pk]),
            reverse("admin:accounts_user_changelist"),
            reverse("admin:accounts_user_change", args=[self.admin.pk]),
            reverse("admin:accounts_user_add"),
            reverse("admin:accounts_jobposition_changelist"),
            reverse("admin:tasks_category_changelist"),
            reverse("admin:tasks_tasktype_changelist"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_role_controls_access(self):
        from django.contrib.auth.models import Group

        user = User.objects.create_user(username="b@attech.com.vn", password="Pass-12345")
        url = reverse("admin:accounts_user_change", args=[user.pk])
        admin_group = Group.objects.get(name=self.roles.ADMIN)
        data = {"username": user.username, "groups": [admin_group.pk], "is_active": "on"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_staff and user.is_superuser)

        data["groups"] = [Group.objects.get(name=self.roles.UNIT).pk]
        self.client.post(url, data)
        user.refresh_from_db()
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_cannot_remove_own_admin_role(self):
        url = reverse("admin:accounts_user_change", args=[self.admin.pk])
        self.client.post(url, {"username": "admin", "groups": [], "is_active": "on"})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser)


class EmployeeAccountAdminTests(TestCase):
    """Cấp tài khoản, đặt lại mật khẩu, nhập QLNS – trong trang Quản trị (Django admin)."""

    def setUp(self):
        from django.contrib.auth.models import Group

        for name in roles.ALL_ROLES:
            Group.objects.get_or_create(name=name)
        self.admin = User.objects.create_superuser(username="admin", password="Pass-12345")
        self.client.force_login(self.admin)
        self.dept = Department.objects.create(code="NCPT", name="Phòng NCPT", receives_tasks=True)
        self.emp = Employee.objects.create(full_name="Lê Văn C", department=self.dept, work_email="lvc@attech.com.vn")
        self.url = reverse("admin:accounts_employee_change", args=[self.emp.pk])

    def post(self, **account):
        data = {"full_name": self.emp.full_name, "department": self.dept.pk, "is_active": "on",
                "employee_type": "official", "work_email": self.emp.work_email,
                "acc_username": "", "acc_active": "on", **account}
        return self.client.post(self.url, data)

    def test_change_page_shows_account_section(self):
        r = self.client.get(self.url)
        self.assertContains(r, "Tài khoản đăng nhập")
        self.assertContains(r, "lvc@attech.com.vn")  # gợi ý sẵn email làm tên đăng nhập

    def test_no_roles_no_account(self):
        self.assertEqual(self.post(acc_username="lvc").status_code, 302)
        self.emp.refresh_from_db()
        self.assertIsNone(self.emp.user)

    def test_grant_account(self):
        r = self.post(acc_username="lvc", acc_roles=[roles.UNIT])
        self.assertEqual(r.status_code, 302)
        self.emp.refresh_from_db()
        user = self.emp.user
        self.assertEqual(user.username, "lvc@attech.com.vn")
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.role_list, [roles.UNIT])
        self.assertFalse(user.is_staff)
        msgs = [str(m) for m in self.client.get(self.url).context["messages"]]
        self.assertTrue(any("Mật khẩu tạm" in m for m in msgs))

    def test_admin_role_sync_and_role_required(self):
        self.post(acc_username="lvc", acc_roles=[roles.ADMIN])
        self.emp.refresh_from_db()
        self.assertTrue(self.emp.user.is_superuser)
        r = self.post(acc_username="lvc", acc_roles=[])
        self.assertContains(r, "Chọn ít nhất một vai trò")
        self.post(acc_username="lvc", acc_roles=[roles.STAFF])
        self.emp.user.refresh_from_db()
        self.assertFalse(self.emp.user.is_superuser)

    def test_username_taken(self):
        User.objects.create_user(username="lvc@attech.com.vn", password="x")
        r = self.post(acc_username="lvc", acc_roles=[roles.UNIT])
        self.assertContains(r, "đã là tài khoản của người khác")

    def test_cannot_demote_self(self):
        self.emp.user = self.admin
        self.emp.save()
        r = self.post(acc_username="admin", acc_roles=[roles.LEADER])
        self.assertContains(r, "Không thể tự bỏ")

    def test_reset_password(self):
        self.post(acc_username="lvc", acc_roles=[roles.UNIT])
        self.emp.refresh_from_db()
        old = self.emp.user.password
        self.assertContains(self.client.get(self.url), "Đặt lại mật khẩu")
        reset = reverse("admin:accounts_employee_reset_password", args=[self.emp.pk])
        self.assertEqual(self.client.get(reset).status_code, 403)
        self.client.post(reset)
        self.emp.user.refresh_from_db()
        self.assertNotEqual(self.emp.user.password, old)

    def test_list_filters(self):
        url = reverse("admin:accounts_employee_changelist")
        self.assertContains(self.client.get(url), "Nhập từ QLNS")
        self.assertContains(self.client.get(url, {"tk": "chua", "phong": self.dept.pk}), "Lê Văn C")
        self.assertNotContains(self.client.get(url, {"tk": "co"}), "Lê Văn C")

    def test_import_preview_then_confirm(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from . import admin as accounts_admin

        url = reverse("admin:accounts_employee_import")
        with tempfile.TemporaryDirectory() as tmp:
            old_dir, accounts_admin.IMPORT_DIR = accounts_admin.IMPORT_DIR, Path(tmp) / "imports"
            try:
                upload = SimpleUploadedFile("qlns.xlsx", write_xlsx(ROWS, tmp).read_bytes())
                r = self.client.post(url, {"step": "preview", "file": upload})
                self.assertContains(r, "Xác nhận nhập")
                self.assertEqual(Employee.objects.filter(qlns_id__isnull=False).count(), 0)  # chưa lưu gì

                r = self.client.post(url, {"step": "confirm", "accounts": "on"})
                self.assertContains(r, "Đã nhập xong")
                self.assertEqual(Employee.objects.filter(qlns_id__isnull=False).count(), 7)
                self.assertTrue(User.objects.filter(username="cvp@attech.com.vn").exists())
                self.assertEqual(list((Path(tmp) / "imports").iterdir()), [])  # file tạm đã xóa
            finally:
                accounts_admin.IMPORT_DIR = old_dir

    def test_import_rejects_bad_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        url = reverse("admin:accounts_employee_import")
        r = self.client.post(url, {"step": "preview", "file": SimpleUploadedFile("a.xlsx", b"rac")})
        self.assertContains(r, "Không đọc được file")
