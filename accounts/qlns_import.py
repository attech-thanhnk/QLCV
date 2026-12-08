"""Nhập cơ cấu tổ chức và nhân sự từ file Excel xuất từ QLNS (mục 2.1–2.3 tài liệu thiết kế).

Nhập lại bao nhiêu lần cũng được: nhân viên đối chiếu theo UserID QLNS, đơn vị theo tên.
Không nhập ngày sinh, giới tính, số di động (QLCV không cần).
"""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import openpyxl
from django.conf import settings
from django.contrib.auth.models import Group
from django.db import transaction

from . import roles
from .models import Department, Employee, JobPosition, User

COL_NAME, COL_CODE, COL_DEPT, COL_TEAM = "Họ và tên", "Mã NV", "Bộ phận", "Tổ/nhóm"
COL_JOB, COL_TYPE, COL_EMAIL = "Chức danh", "Loại nhân viên", "Email"
COL_BGD, COL_HEAD, COL_MANAGER, COL_QLNS = "BGĐ", "Trưởng bộ phận", "Người quản lý", "UserID QLNS"
REQUIRED_COLUMNS = [COL_NAME, COL_DEPT, COL_QLNS]

# Mã đơn vị cấp 1 theo số thứ tự trong cột Bộ phận (mục 2.1). Quản trị sửa được sau khi nhập.
DEPT_CODES = {
    1: "BGD", 2: "TCCB", 3: "VP", 4: "KHKD", 5: "TCKT", 6: "KTCL", 7: "NCPT",
    8: "BQLDA", 9: "TTBDKT", 10: "XNCT", 11: "TTHL", 12: "TTBHC", 13: "CNHCM",
}
GIVING_DEPT_CODES = {"BGD"}  # nơi giao việc, không nhận việc

# Nhóm trong cột Tổ/nhóm không phải tổ thật: người trong đó thuộc thẳng đơn vị cấp 1.
NOT_A_TEAM = re.compile(r"^(lãnh đạo|giám đốc\s*/\s*quản lý|chưa thuộc tổ)", re.IGNORECASE)
UNIT_LEADER_TITLE = re.compile(r"^(trưởng|phó|giám đốc|chánh|kế toán trưởng)", re.IGNORECASE)
OFFICE_LEADER_TITLE = re.compile(r"^(chánh văn phòng|thư ký ban điều hành)$", re.IGNORECASE)

TYPE_MAP = [
    ("chính thức", Employee.Type.OFFICIAL),
    ("thử việc", Employee.Type.PROBATION),
    ("khoán", Employee.Type.CONTRACTOR),
]


def _text(v):
    if v is None:
        return ""
    s = str(v).strip()
    return re.sub(r"\s+", " ", s)


def _flag(v):
    return _text(v).lower() in ("x", "1", "có", "co", "true")


def job_key(name):
    """Khóa gộp chức danh chỉ khác cách viết: hoa/thường, dấu câu, khoảng trắng."""
    s = unicodedata.normalize("NFC", name).lower()
    s = re.sub(r"[,\-–_/().]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def is_whole_department(team, dept_name):
    """Tổ trùng tên phòng (VD: phòng 'Phòng Tổ chức cán bộ - Lao động', tổ 'Tổ chức cán bộ - lao động') là chính phòng đó."""
    strip = re.compile(r"^(phòng|ban|trung tâm|văn phòng)\s+")
    return strip.sub("", job_key(team)) == strip.sub("", job_key(dept_name))


def parse_dept(raw):
    m = re.match(r"^\s*(\d+)\s*\.\s*(.+)$", raw)
    return (int(m.group(1)), m.group(2).strip()) if m else (None, raw.strip())


@dataclass
class ImportResult:
    rows: int = 0
    departments_created: int = 0
    teams_created: int = 0
    teams_deactivated: int = 0
    jobs_created: int = 0
    employees_created: int = 0
    employees_updated: int = 0
    employees_deactivated: int = 0
    accounts_created: int = 0
    warnings: list = field(default_factory=list)
    account_plan: list = field(default_factory=list)  # (họ tên, đơn vị, chức danh, vai trò, trạng thái)


def read_rows(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    header = [_text(h) for h in next(it)]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ValueError(f"File thiếu cột: {', '.join(missing)}")
    idx = {name: i for i, name in enumerate(header)}
    rows = []
    for values in it:
        row = {name: (values[i] if i < len(values) else None) for name, i in idx.items()}
        if _text(row.get(COL_NAME)) and _text(row.get(COL_QLNS)):
            rows.append(row)
    return rows


def suggest_roles(row, emp):
    """Gợi ý vai trò (mục 2.2). Chức danh không tự cấp quyền; Quản trị xem lại."""
    result = set()
    title = _text(row.get(COL_JOB))
    dept = emp.department
    at_top_level = dept.parent_id is None
    if _flag(row.get(COL_BGD)):
        result.add(roles.LEADER)
    elif OFFICE_LEADER_TITLE.match(title):
        result.add(roles.OFFICE)
    if at_top_level and dept.receives_tasks and (_flag(row.get(COL_HEAD)) or UNIT_LEADER_TITLE.match(title)):
        result.add(roles.UNIT)
    return result


@transaction.atomic
def import_qlns(path, *, create_accounts=False, initial_password=None, dry_run=False):
    if create_accounts and not initial_password:
        raise ValueError("Cần mật khẩu ban đầu để tạo tài khoản.")
    res = ImportResult()
    rows = read_rows(path)
    res.rows = len(rows)
    warn = res.warnings.append

    # 1. Đơn vị cấp 1
    top = {}
    for raw in dict.fromkeys(_text(r[COL_DEPT]) for r in rows):
        seq, name = parse_dept(raw)
        code = DEPT_CODES.get(seq) or f"BP{seq or 0:02d}"
        dept = Department.objects.filter(name=name, parent__isnull=True).first() or Department.objects.filter(code=code).first()
        if dept is None:
            dept = Department.objects.create(code=code, name=name, sequence=seq or 100,
                                             receives_tasks=code not in GIVING_DEPT_CODES)
            res.departments_created += 1
        else:
            dept.name, dept.sequence, dept.is_active = name, seq or dept.sequence, True
            dept.save(update_fields=["name", "sequence", "is_active"])
        top[raw] = dept

    # 2. Đơn vị cấp 2 (tổ/đội/đài/trạm/xưởng)
    teams = {}
    for raw_dept, team in dict.fromkeys((_text(r[COL_DEPT]), _text(r.get(COL_TEAM))) for r in rows):
        parent = top[raw_dept]
        if not team or NOT_A_TEAM.match(team) or is_whole_department(team, parent.name):
            continue
        dept = Department.objects.filter(parent=parent, name=team).first()
        if dept is None:
            n = parent.children.count() + 1
            while Department.objects.filter(code=f"{parent.code}.{n:02d}").exists():
                n += 1
            dept = Department.objects.create(code=f"{parent.code}.{n:02d}", name=team, parent=parent,
                                             sequence=n, receives_tasks=False)
            res.teams_created += 1
        elif not dept.is_active:
            dept.is_active = True
            dept.save(update_fields=["is_active"])
        teams[(raw_dept, team)] = dept

    # Tổ không còn trong file: ngừng hoạt động, không xóa (còn nhiệm vụ, lịch sử).
    current_team_ids = {d.pk for d in teams.values()}
    res.teams_deactivated = (
        Department.objects.filter(parent__in=top.values(), is_active=True)
        .exclude(pk__in=current_team_ids).update(is_active=False)
    )

    # 3. Danh mục chức danh
    jobs = {job_key(j.name): j for j in JobPosition.objects.all()}
    for title in dict.fromkeys(_text(r.get(COL_JOB)) for r in rows):
        if title and job_key(title) not in jobs:
            jobs[job_key(title)] = JobPosition.objects.create(name=title)
            res.jobs_created += 1

    # 4. Nhân viên (đối chiếu theo UserID QLNS)
    emp_by_row = []
    seen = set()
    for r in rows:
        qid = _text(r[COL_QLNS])
        raw_dept, team = _text(r[COL_DEPT]), _text(r.get(COL_TEAM))
        title = _text(r.get(COL_JOB))
        type_text = _text(r.get(COL_TYPE)).lower()
        values = dict(
            code=_text(r.get(COL_CODE)) or None,
            full_name=_text(r[COL_NAME]),
            department=teams.get((raw_dept, team)) or top[raw_dept],
            job=jobs.get(job_key(title)) if title else None,
            job_title=title,
            employee_type=next((t for k, t in TYPE_MAP if k in type_text), Employee.Type.OTHER),
            work_email=_text(r.get(COL_EMAIL)).lower(),
            is_active=True,
        )
        if values["code"] and Employee.objects.filter(code=values["code"]).exclude(qlns_id=qid).exists():
            warn(f"Mã NV {values['code']} của {values['full_name']} đã thuộc người khác; bỏ qua mã NV.")
            values["code"] = None
        emp, created = Employee.objects.update_or_create(qlns_id=qid, defaults=values)
        res.employees_created += created
        res.employees_updated += not created
        seen.add(qid)
        emp_by_row.append((r, emp))

    # Người không còn trong file: đánh dấu nghỉ việc, khóa tài khoản, không xóa.
    gone = Employee.objects.filter(qlns_id__isnull=False, is_active=True).exclude(qlns_id__in=seen)
    for emp in gone:
        emp.is_active = False
        emp.save(update_fields=["is_active"])
        if emp.user_id:
            User.objects.filter(pk=emp.user_id).update(is_active=False)
        res.employees_deactivated += 1

    # 5. Người quản lý trực tiếp (file ghi bằng họ tên)
    by_name = defaultdict(list)
    for _, emp in emp_by_row:
        by_name[emp.full_name].append(emp)

    def top_dept_id(e):
        return e.department.parent_id or e.department_id

    for r, emp in emp_by_row:
        name = _text(r.get(COL_MANAGER))
        manager = None
        if name:
            cands = [c for c in by_name.get(name, []) if c.pk != emp.pk]
            if len(cands) > 1:
                cands = [c for c in cands if top_dept_id(c) == top_dept_id(emp)]
            if len(cands) == 1:
                manager = cands[0]
            else:
                warn(f"Không xác định được người quản lý '{name}' của {emp.full_name} "
                     f"({'trùng tên' if by_name.get(name) else 'không có trong danh sách'}).")
        if emp.manager_id != (manager.pk if manager else None):
            emp.manager = manager
            emp.save(update_fields=["manager"])

    # 6. Trưởng đơn vị cấp 1
    heads = defaultdict(list)
    for r, emp in emp_by_row:
        if _flag(r.get(COL_HEAD)):
            heads[top[_text(r[COL_DEPT])].pk].append(emp)
    for dept in top.values():
        cands = heads.get(dept.pk, [])
        if not cands:
            warn(f"{dept.name}: chưa có ai được đánh dấu Trưởng bộ phận.")
            continue
        ids = {c.pk for c in cands}
        topmost = [c for c in cands if c.manager_id not in ids] or cands
        if len(topmost) > 1:
            warn(f"{dept.name}: nhiều người là Trưởng bộ phận; chọn {topmost[0].full_name}.")
        head = topmost[0]
        if head.job_title.lower().startswith("phó"):
            warn(f"{dept.name}: trưởng bộ phận đang là '{head.job_title}' (chưa có cấp trưởng).")
        if dept.manager_id != head.pk:
            dept.manager = head
            dept.save(update_fields=["manager"])

    # 7. Kiểm tra chất lượng dữ liệu
    no_code = [e.full_name for _, e in emp_by_row if not e.code]
    if no_code:
        warn(f"{len(no_code)} người thiếu Mã NV: {', '.join(no_code)}.")
    emails = Counter(e.work_email for _, e in emp_by_row if e.work_email)
    dup_emails = {m for m, n in emails.items() if n > 1}
    for m in sorted(dup_emails):
        warn(f"Email {m} trùng giữa nhiều người; không tạo tài khoản cho email này.")
    domain = settings.QLCV.get("EMAIL_DOMAIN")
    for _, e in emp_by_row:
        if domain and e.work_email and not e.work_email.endswith("@" + domain):
            warn(f"Email {e.work_email} của {e.full_name} không có đuôi @{domain}.")
        if not e.work_email:
            warn(f"{e.full_name} không có email.")
    dup_names = sorted(n for n, lst in by_name.items() if len(lst) > 1)
    if dup_names:
        warn(f"{len(dup_names)} họ tên trùng nhau: {', '.join(dup_names)}.")

    # 8. Tài khoản theo vai trò gợi ý
    groups = {name: Group.objects.get_or_create(name=name)[0] for name in roles.ALL_ROLES}
    for r, emp in emp_by_row:
        suggested = suggest_roles(r, emp)
        if not suggested:
            continue
        role_text = ", ".join(sorted(suggested))
        if emp.user_id:
            status = "Đã có tài khoản (giữ nguyên vai trò)"
        elif not emp.work_email or emp.work_email in dup_emails:
            status = "Không tạo: thiếu hoặc trùng email"
        elif not create_accounts:
            status = "Sẽ tạo"
        elif User.objects.filter(username=emp.work_email).exists():
            status = "Không tạo: email đã là tài khoản khác"
        else:
            user = User(username=emp.work_email, email=emp.work_email, must_change_password=True)
            user.set_password(initial_password)
            user.save()
            user.groups.set([groups[x] for x in suggested])
            emp.user = user
            emp.save(update_fields=["user"])
            res.accounts_created += 1
            status = "Đã tạo"
        res.account_plan.append((emp.full_name, emp.department.code, emp.job_title, role_text, status))

    if dry_run:
        transaction.set_rollback(True)
    return res
