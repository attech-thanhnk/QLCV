from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import F, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import permissions as perm
from . import services
from .dashboard import build_dashboard
from .forms import ExtensionForm, ReportForm, SubtaskForm, TaskCreateForm
from .models import Attachment, Task, TaskExtension
from .navigation import TABS, build_nav, filter_chips, link, tab_filters, task_scope
from .selectors import visible_tasks


def _error_text(exc):
    if isinstance(exc, ValidationError):
        return "; ".join(exc.messages)
    return str(exc) or "Bạn không có quyền thực hiện thao tác này."


def _get_task(request, code):
    return get_object_or_404(visible_tasks(request.user), code=code)


# Cột của kiểu bảng: (trạng thái, tiêu đề, màu chấm)
BOARD_COLUMNS = [
    (Task.State.ASSIGNED, "Mới giao", "#7cacf8"),
    (Task.State.IN_PROGRESS, "Đang thực hiện", "#0b57d0"),
    (Task.State.PENDING_APPROVAL, "Chờ duyệt", "#f9ab00"),
    (Task.State.DONE, "Hoàn thành", "#146c2e"),
]
BOARD_LIMIT = 100  # số thẻ tối đa mỗi cột
DONE_RECENT_DAYS = 30


def _board(qs, tab, tab_q, today, params, q):
    """Các cột của kiểu bảng. Ở 'Chưa hoàn thành', cột Hoàn thành chỉ lấy việc xong trong 30 ngày qua."""
    if tab != "open":
        qs = qs.filter(tab_q)
    columns = []
    for state, title, color in BOARD_COLUMNS:
        col = qs.filter(state=state)
        note, more_url = "", ""
        if state == Task.State.DONE:
            if tab == "open":
                col = col.filter(completed_on__gte=today - timedelta(days=DONE_RECENT_DAYS))
                note = f"{DONE_RECENT_DAYS} ngày qua"
                more_url = link(tab="done", q=q, **params)
            col = col.order_by("-completed_on", "-created_at")
        else:
            col = col.order_by(F("deadline").asc(nulls_last=True), "-created_at")
        count = col.count()
        columns.append({
            "state": state, "title": title, "color": color, "count": count, "hidden": max(count - BOARD_LIMIT, 0),
            "note": note, "more_url": more_url,
            "tasks": col.select_related("lead_department", "assignee", "category").prefetch_related("coop_departments")[:BOARD_LIMIT],
        })
    return columns


@login_required
def home(request):
    """Trang vào mặc định theo vai trò: Lãnh đạo/VP/Quản trị xem Tổng quan; Đơn vị/Nhân viên vào danh sách việc."""
    if request.user.sees_all_tasks:
        return redirect("tasks:dashboard")
    return redirect("tasks:list")


@login_required
def dashboard(request):
    ctx = build_dashboard(request)
    ctx["nav"] = build_nav(request, current="dashboard")
    return render(request, "tasks/dashboard.html", ctx)


@login_required
def task_list(request):
    visible, base, params = task_scope(request)
    today = timezone.localdate()
    filters = tab_filters(request.user, today)
    tab = request.GET.get("tab", "open")
    if tab not in filters:
        tab = "open"
    q = request.GET.get("q", "").strip()

    # Kiểu nhìn (danh sách / bảng) nhớ theo phiên đăng nhập.
    if request.GET.get("view") in ("list", "board"):
        request.session["task_view"] = request.GET["view"]
    view = request.session.get("task_view", "list")
    if tab == "draft":  # việc nháp không có cột trên bảng
        view = "list"

    qs = base
    if q:
        qs = qs.filter(
            Q(code__icontains=q) | Q(content__icontains=q) | Q(doc_number__icontains=q) | Q(latest_result__icontains=q)
        )
    keep = {"tab": tab, "q": q}
    chips, extra_chips = filter_chips(request, visible, params, keep)
    user_dept_ids = set(request.user.department.descendant_ids()) if request.user.is_unit else set()
    ctx = {
        "tab": tab,
        "tab_label": next(label for key, label, _ in TABS if key == tab),
        "q": q,
        "view": view,
        "view_urls": {v: link(**keep, **params, view=v) for v in ("list", "board")},
        "chips": chips,
        "extra_chips": extra_chips,
        "clear_filters_url": link(**keep) if params else "",
        "clear_search_url": link(tab=tab, **params),
        "user_dept_ids": user_dept_ids,
        "nav": build_nav(request, base=base, params=params, current=tab),
    }
    if view == "board":
        ctx["columns"] = _board(qs, tab, filters[tab], today, params, q)
        ctx["total"] = sum(c["count"] for c in ctx["columns"])
    else:
        qs = qs.filter(filters[tab])
        ctx["total"] = qs.count()
        rows = qs.select_related("lead_department", "assignee", "category")
        if user_dept_ids:
            rows = rows.prefetch_related("coop_departments")
        ctx["tasks"] = rows[:500]
    return render(request, "tasks/list.html", ctx)
@login_required
def task_detail(request, code):
    task = _get_task(request, code)
    user = request.user
    can = {
        "assign": perm.can_assign(user, task),
        "accept": perm.can_accept(user, task),
        "report": perm.can_report(user, task),
        "approve": perm.can_approve(user, task),
        "cancel": perm.can_cancel(user, task),
        "extension": perm.can_request_extension(user, task),
        "decide_extension": perm.can_decide_extension(user, task),
        "subtask": perm.can_create_subtask(user, task),
    }
    return render(request, "tasks/detail.html", {
        "task": task,
        "can": can,
        "subtasks": task.subtasks.select_related("assignee").all(),
        "reports": task.reports.select_related("author", "department").prefetch_related("attachments"),
        "extensions": task.extensions.select_related("requested_by", "decided_by"),
        "attachments": task.attachments.filter(report__isnull=True),
        "logs": task.logs.select_related("user")[:100],
    })


@login_required
def task_create(request):
    if not perm.can_create_task(request.user):
        raise PermissionDenied
    form = TaskCreateForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            task = services.create_task(
                user=request.user, director=d["director"], content=d["content"], lead_department=d["lead_department"],
                deadline=d["deadline"], doc_number=d["doc_number"], doc_date=d["doc_date"],
                category=d["category"], task_type=d["task_type"], priority=d["priority"],
                coop_departments=d["coop_departments"], assign_now=d["assign_now"], files=d["files"],
            )
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f"Đã tạo nhiệm vụ {task.code}.")
            return redirect("tasks:detail", code=task.code)
    return render(request, "tasks/create.html", {"form": form})


@login_required
def task_report(request, code):
    """Hộp thoại Báo cáo (mở bằng HTMX từ danh sách hoặc trang chi tiết)."""
    task = _get_task(request, code)
    if not perm.can_report(request.user, task):
        raise PermissionDenied
    allow_completion = perm.can_request_completion(request.user, task)
    form = ReportForm(request.POST or None, request.FILES or None, allow_completion=allow_completion,
                      initial={"progress": task.progress})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            services.submit_report(
                task, request.user, result=d["result"], progress=d["progress"],
                request_completion=d.get("request_completion", False), files=d["files"],
            )
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f"Đã cập nhật báo cáo cho {task.code}.")
            if request.headers.get("HX-Request"):
                return HttpResponse(headers={"HX-Refresh": "true"})
            return redirect("tasks:detail", code=task.code)
    is_modal = bool(request.headers.get("HX-Request"))
    template = "tasks/_report_form.html" if is_modal else "tasks/report_page.html"
    return render(request, template, {"task": task, "form": form, "modal": is_modal})


@login_required
@require_POST
def task_action(request, code, action):
    task = _get_task(request, code)
    reason = request.POST.get("reason", "")
    handlers = {
        "assign": (lambda: services.assign_task(task, request.user), "Đã giao nhiệm vụ cho đơn vị."),
        "accept": (lambda: services.accept_task(task, request.user), "Đã tiếp nhận nhiệm vụ."),
        "approve": (lambda: services.approve_task(task, request.user), "Đã duyệt hoàn thành."),
        "return": (lambda: services.return_task(task, request.user, reason=reason), "Đã trả lại nhiệm vụ."),
        "cancel": (lambda: services.cancel_task(task, request.user, reason=reason), "Đã hủy nhiệm vụ."),
    }
    if action not in handlers:
        raise Http404
    run, ok_message = handlers[action]
    try:
        run()
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, _error_text(exc))
    else:
        messages.success(request, ok_message)
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("tasks:detail", code=task.code)


@login_required
def subtask_create(request, code):
    task = _get_task(request, code)
    if not perm.can_create_subtask(request.user, task):
        raise PermissionDenied
    form = SubtaskForm(request.POST or None, department=task.lead_department)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            child = services.create_subtask(task, request.user, assignee=d["assignee"], content=d["content"], deadline=d["deadline"])
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f"Đã giao việc {child.code} cho {child.assignee.full_name}.")
            return redirect("tasks:detail", code=task.code)
    return render(request, "tasks/form.html", {
        "form": form, "task": task, "title": f"Giao việc con – {task.code}", "submit": "Giao việc",
        "back": reverse("tasks:detail", args=[task.code]),
    })


@login_required
def extension_request(request, code):
    task = _get_task(request, code)
    if not perm.can_request_extension(request.user, task):
        raise PermissionDenied
    form = ExtensionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.request_extension(task, request.user, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, "Đã gửi đề nghị gia hạn.")
            return redirect("tasks:detail", code=task.code)
    return render(request, "tasks/form.html", {
        "form": form, "task": task, "title": f"Xin gia hạn – {task.code}", "submit": "Gửi đề nghị",
        "back": reverse("tasks:detail", args=[task.code]),
    })


@login_required
@require_POST
def extension_decide(request, pk, decision):
    if decision not in ("approve", "reject"):
        raise Http404
    ext = get_object_or_404(TaskExtension.objects.select_related("task"), pk=pk)
    task = _get_task(request, ext.task.code)
    try:
        services.decide_extension(ext, request.user, approve=decision == "approve")
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, _error_text(exc))
    else:
        messages.success(request, "Đã duyệt gia hạn." if decision == "approve" else "Đã từ chối gia hạn.")
    return redirect("tasks:detail", code=task.code)


@login_required
def attachment_download(request, pk):
    att = get_object_or_404(Attachment, pk=pk)
    if not visible_tasks(request.user).filter(pk=att.task_id).exists():
        raise Http404
    return FileResponse(att.file.open("rb"), as_attachment=True, filename=att.name)
