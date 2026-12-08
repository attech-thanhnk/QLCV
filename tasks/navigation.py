"""Menu trái (kiểu Gmail) và hàng bộ lọc dạng chip, dùng chung cho mọi trang nhiệm vụ."""

import calendar
from datetime import date, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from accounts.models import Department, User

from . import permissions as perm
from .models import Category, Task, TaskExtension
from .selectors import visible_tasks

S = Task.State

# (khóa, nhãn, icon Material Symbols)
ROLE_TABS = [
    ("action", "Chờ tôi duyệt", "how_to_reg"),
    ("my_unit", "Việc của đơn vị tôi", "apartment"),
]

MAIN_TABS = [
    ("open", "Chưa hoàn thành", "inbox"),
    ("overdue", "Quá hạn", "schedule"),
    ("new", "Mới giao", "new_releases"),  # đơn vị chưa tiếp nhận
    ("doing", "Đang thực hiện", "autorenew"),
    ("pending", "Chờ duyệt", "rate_review"),
]

ARCHIVE_TABS = [
    ("done", "Hoàn thành", "task_alt"),
    ("cancelled", "Đã hủy", "block"),
    ("all", "Tất cả", "all_inbox"),
    ("draft", "Nháp", "draft"),
]

TABS = ROLE_TABS + MAIN_TABS + ARCHIVE_TABS


DUE_CHOICES = [
    ("qua", "Đã quá hạn"),
    ("7ngay", "Đến hạn trong 7 ngày"),
    ("thang", "Đến hạn trong tháng này"),
    ("khong", "Không có hạn (thường xuyên)"),
]

UNIT_ROLE_CHOICES = [
    ("chutri", "Chủ trì"),
    ("phoihop", "Phối hợp"),
]

OUTCOME_CHOICES = [
    ("dok", "Hoàn thành đúng hạn"),
    ("dlate", "Hoàn thành quá hạn"),
    ("ook", "Đang làm, trong hạn"),
    ("olate", "Đang làm, quá hạn"),
]

MILESTONE_CHOICES = [
    ("75", "Mốc 75%"),
    ("90", "Mốc 90%"),
    ("all", "Đến mốc kiểm tra (≥75%)"),
]


def overdue_q(today):
    return (Q(state__in=[S.ASSIGNED, S.IN_PROGRESS], deadline__lt=today)
            | Q(state=S.PENDING_APPROVAL, completion_requested_on__gt=F("deadline")))


def unit_dept_q(dept_ids, role=None):
    """Lọc việc thuộc các đơn vị theo vai trò chủ trì / phối hợp mà không gây trùng dòng."""
    lead = Q(lead_department_id__in=dept_ids)
    coop_ids = Task.coop_departments.through.objects.filter(department_id__in=dept_ids).values("task_id")
    coop = Q(pk__in=coop_ids)
    if role == "chutri":
        return lead
    if role == "phoihop":
        return coop
    return lead | coop


def action_q(user, today):
    """Nhiệm vụ đang chờ chính người dùng này duyệt hoàn thành hoặc duyệt gia hạn."""
    pending_ext_ids = TaskExtension.objects.filter(state=TaskExtension.State.PENDING).values("task_id")
    has_ext = Q(pk__in=pending_ext_ids)
    if user.is_admin_role:
        return Q(state=S.PENDING_APPROVAL) | has_ext
    cond = Q(pk__in=[])
    if user.is_leader:
        cond |= Q(state=S.PENDING_APPROVAL, director=user) | (Q(director=user) & has_ext)
    if user.is_office:
        cutoff = today - timedelta(days=settings.QLCV["APPROVAL_FALLBACK_DAYS"])
        cond |= Q(state=S.PENDING_APPROVAL, completion_requested_on__lte=cutoff) | has_ext
    return cond


def milestone_task_ids(qs, today, level="all"):
    """Danh sách ID nhiệm vụ mở có thời lượng >= 15 ngày và đã qua >= 75% hoặc >= 90% thời gian."""
    ids = []
    rows = qs.filter(state__in=Task.OPEN_STATES, deadline__isnull=False).values_list(
        "pk", "created_at", "deadline",
    )
    for pk, created_at, deadline in rows:
        start = timezone.localdate(created_at)
        total_days = (deadline - start).days
        if total_days < 15:
            continue
        elapsed = (today - start).days
        if elapsed < 0 or today > deadline:
            continue
        ratio = elapsed / total_days
        if level == "90" and ratio >= 0.90:
            ids.append(pk)
        elif level == "75" and 0.75 <= ratio < 0.90:
            ids.append(pk)
        elif level == "all" and ratio >= 0.75:
            ids.append(pk)
    return ids


def tab_filters(user, today):
    filters = {
        "open": Q(state__in=Task.OPEN_STATES),
        "overdue": overdue_q(today),
        "new": Q(state=S.ASSIGNED),
        "doing": Q(state=S.IN_PROGRESS),
        "pending": Q(state=S.PENDING_APPROVAL),
        "done": Q(state=S.DONE),
        "cancelled": Q(state=S.CANCELLED),
        "all": ~Q(state=S.DRAFT),  # mọi nhiệm vụ đã giao, kể cả đã hủy; việc nháp xem ở mục Nháp
    }
    if user.sees_all_tasks:
        filters["action"] = action_q(user, today)
        if user.is_unit:
            dept_ids = user.department.descendant_ids()
            filters["my_unit"] = Q(state__in=Task.OPEN_STATES) & unit_dept_q(dept_ids)
    if perm.can_create_task(user):
        filters["draft"] = Q(state=S.DRAFT)
    return filters


def _due_q(value, today):
    if value == "qua":
        return overdue_q(today)
    if value == "7ngay":
        return Q(deadline__gte=today, deadline__lte=today + timedelta(days=7))
    if value == "thang":
        last = today.replace(day=calendar.monthrange(today.year, today.month)[1])
        return Q(deadline__gte=today, deadline__lte=last)
    return Q(deadline__isnull=True)


def _outcome_q(value, today):
    if value == "dok":
        return Q(state=S.DONE) & (Q(deadline__isnull=True) | Q(completed_on__lte=F("deadline")))
    if value == "dlate":
        return Q(state=S.DONE, deadline__isnull=False, completed_on__gt=F("deadline"))
    if value == "olate":
        return overdue_q(today)
    # ook: đang mở và không quá hạn
    return Q(state__in=Task.OPEN_STATES) & ~overdue_q(today)


# Trạng thái chọn được trong tìm kiếm nâng cao (việc nháp xem ở mục Nháp).
STATE_CHOICES = [
    (S.ASSIGNED.value, "Mới giao"),
    (S.IN_PROGRESS.value, "Đang thực hiện"),
    (S.PENDING_APPROVAL.value, "Chờ duyệt"),
    (S.DONE.value, "Hoàn thành"),
    (S.CANCELLED.value, "Đã hủy"),
]


# Khoảng ngày trong tìm kiếm nâng cao: (tham số, trường, phép so sánh)
DATE_PARAMS = [
    ("hx_tu", "deadline", "gte"),
    ("hx_den", "deadline", "lte"),
    ("nv_tu", "doc_date", "gte"),
    ("nv_den", "doc_date", "lte"),
]


def _parse_date(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def read_filters(request):
    """Lấy các bộ lọc hợp lệ từ URL. Trả về (dict tham số, điều kiện Q). Không truy vấn CSDL."""
    get, user, today = request.GET, request.user, timezone.localdate()
    params, cond = {}, Q()
    phong = get.get("phong", "")
    if phong.isdigit() and user.sees_all_tasks:  # đơn vị chỉ lọc được khi xem toàn công ty
        params["phong"] = phong
        cond &= Q(lead_department_id=phong) | Q(coop_departments__id=phong)
    vt = get.get("vt", "")
    if vt in dict(UNIT_ROLE_CHOICES) and user.is_unit:
        params["vt"] = vt
        cond &= unit_dept_q(user.department.descendant_ids(), role=vt)
    if get.get("ld", "").isdigit():
        params["ld"] = get["ld"]
        cond &= Q(director_id=get["ld"])
    if get.get("han") in dict(DUE_CHOICES):
        params["han"] = get["han"]
        cond &= _due_q(get["han"], today)
    if get.get("pl", "").isdigit():
        params["pl"] = get["pl"]
        cond &= Q(category_id=get["pl"])
    if get.get("ut") in Task.Priority.values:
        params["ut"] = get["ut"]
        cond &= Q(priority=get["ut"])
    so = get.get("so", "").strip()
    if so:
        params["so"] = so
        cond &= Q(doc_number__icontains=so)
    if get.get("tt") in dict(STATE_CHOICES):  # từ tìm kiếm nâng cao (luôn tìm trong Tất cả)
        params["tt"] = get["tt"]
        cond &= Q(state=get["tt"])
    if get.get("kt") in dict(OUTCOME_CHOICES):  # bấm từ biểu đồ Tổng quan
        params["kt"] = get["kt"]
        cond &= _outcome_q(get["kt"], today)
    if get.get("moc") in dict(MILESTONE_CHOICES):  # bấm từ thẻ Mốc kiểm tra ở Tổng quan
        params["moc"] = get["moc"]
    for key, field, op in DATE_PARAMS:
        day = _parse_date(get.get(key))
        if day:
            params[key] = day.isoformat()
            cond &= Q(**{f"{field}__{op}": day})
    return params, cond


def task_scope(request):
    """Nhiệm vụ người dùng thấy, trước và sau khi áp bộ lọc. Trả về (visible, base, params)."""
    user = request.user
    # Danh sách chỉ hiện nhiệm vụ cấp trên; việc con xem trong chi tiết, trừ việc con giao cho chính người xem.
    visible = visible_tasks(user).filter(Q(parent__isnull=True) | Q(assignee__user=user))
    params, cond = read_filters(request)
    base = visible.filter(cond)
    if "moc" in params:
        base = base.filter(pk__in=milestone_task_ids(base, timezone.localdate(), level=params["moc"]))
    if "phong" in params:
        base = base.distinct()
    return visible, base, params


def link(**params):
    return "?" + urlencode({k: v for k, v in params.items() if v})


def filter_options(user, visible):
    """Các lựa chọn của từng bộ lọc: {tham số: [(giá trị, nhãn ngắn, nhãn đầy đủ)]}. Dùng cho chip và bảng tìm kiếm."""
    opts = {}
    if user.sees_all_tasks:
        depts = Department.objects.filter(parent__isnull=True, is_active=True, receives_tasks=True)
        opts["phong"] = [(str(d.pk), d.code, f"{d.code} – {d.name}") for d in depts]
    if user.is_unit:
        opts["vt"] = [(v, label, label) for v, label in UNIT_ROLE_CHOICES]
    directors = sorted(User.objects.filter(pk__in=visible.values("director")), key=lambda u: u.display_name)
    opts["ld"] = [(str(u.pk), u.display_name, u.display_name) for u in directors]
    opts["han"] = [(v, label, label) for v, label in DUE_CHOICES]
    opts["pl"] = [(str(c.pk), c.code, f"{c.code} – {c.name}") for c in Category.objects.filter(is_active=True)]
    opts["ut"] = [(v, label, label) for v, label in Task.Priority.choices]
    opts["tt"] = [(v, label, label) for v, label in STATE_CHOICES]
    return opts


CHIP_TITLES = [
    ("phong", "Đơn vị"),
    ("vt", "Vai trò"),
    ("ld", "Lãnh đạo"),
    ("han", "Hạn xử lý"),
    ("pl", "Phân loại"),
    ("ut", "Ưu tiên"),
]


def _vn(iso):
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def _range_label(title, start, end):
    if start and end:
        return f"{title}: {_vn(start)} – {_vn(end)}"
    return f"{title} từ {_vn(start)}" if start else f"{title} đến {_vn(end)}"


def filter_chips(request, visible, params, keep):
    """Dữ liệu cho hàng chip. Trả về (chip thả xuống, chip chỉ hiện khi đang lọc từ tìm kiếm nâng cao / Tổng quan).

    `keep` là các tham số giữ nguyên khi đổi bộ lọc (tab, q)."""
    opts = filter_options(request.user, visible)

    def without(*keys):
        return link(**keep, **{k: v for k, v in params.items() if k not in keys})

    chips = []
    for key, title in CHIP_TITLES:
        if key not in opts:
            continue
        others = {k: v for k, v in params.items() if k != key}
        current = params.get(key, "")
        short = next((s for v, s, _ in opts[key] if v == current), None)
        chips.append({
            "key": key,
            "title": title,
            "active": short is not None,
            "label": f"{title}: {short}" if short else title,
            "clear_url": without(key),
            "options": [(full, link(**keep, **others, **{key: v}), v == current) for v, _, full in opts[key]],
        })

    extra = []
    if "so" in params:
        extra.append({"label": f"Số VB: {params['so']}", "clear_url": without("so")})
    if "tt" in params:
        extra.append({"label": f"Trạng thái: {dict(STATE_CHOICES)[params['tt']]}", "clear_url": without("tt")})
    if "kt" in params:
        extra.append({"label": f"Kết quả: {dict(OUTCOME_CHOICES)[params['kt']]}", "clear_url": without("kt")})
    if "moc" in params:
        extra.append({"label": dict(MILESTONE_CHOICES)[params["moc"]], "clear_url": without("moc")})
    for title, start, end in (("Hạn", "hx_tu", "hx_den"), ("Ngày VB", "nv_tu", "nv_den")):
        if start in params or end in params:
            extra.append({"label": _range_label(title, params.get(start), params.get(end)), "clear_url": without(start, end)})
    return chips, extra


def search_panel(request):
    """Giá trị điền sẵn và các lựa chọn cho bảng tìm kiếm nâng cao ở thanh trên cùng."""
    visible, _, params = task_scope(request)
    return {"q": request.GET.get("q", "").strip(), "p": params, "opts": filter_options(request.user, visible)}


def build_nav(request, base=None, params=None, current=None):
    user = request.user
    if base is None:
        _, base, params = task_scope(request)
    filters = tab_filters(user, timezone.localdate())

    def make_group(defs):
        return [
            (key, label, icon, base.filter(filters[key]).count(), link(tab=key, **(params or {})))
            for key, label, icon in defs if key in filters
        ]

    role_tabs = make_group(ROLE_TABS)
    main_tabs = make_group(MAIN_TABS)
    archive_tabs = make_group(ARCHIVE_TABS)
    return {
        "tabs": role_tabs + main_tabs + archive_tabs,
        "role_tabs": role_tabs,
        "main_tabs": main_tabs,
        "archive_tabs": archive_tabs,
        "current": current,
        "can_create": perm.can_create_task(user),
    }
