"""Nghiệp vụ QLCV (mục 3 tài liệu thiết kế).

Mọi thay đổi trạng thái đi qua các hàm ở đây, không viết thẳng trong view.
Lý do: giữ nghiệp vụ tách khỏi giao diện để sau này mang sang module Odoo (mục 7).

Lỗi quyền -> PermissionDenied. Lỗi nghiệp vụ -> ValidationError.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import Department

from . import permissions as perm
from .models import Attachment, AuditLog, Task, TaskExtension, TaskReport

S = Task.State


def _fmt_date(d):
    return d.strftime("%d/%m/%Y") if d else "—"


def _log(task, user, action, field="", old="", new="", note=""):
    AuditLog.objects.create(
        task=task, user=user, action=action, field=field,
        old_value=str(old or ""), new_value=str(new or ""), note=note,
    )


def _lock(task):
    """Khóa dòng nhiệm vụ trong transaction để hai người không đổi trạng thái cùng lúc."""
    return Task.objects.select_for_update().get(pk=task.pk)


def _require(allowed, message="Bạn không có quyền thực hiện thao tác này."):
    if not allowed:
        raise PermissionDenied(message)


def _next_code(department):
    dept = Department.objects.select_for_update().get(pk=department.pk)
    dept.task_seq += 1
    dept.save(update_fields=["task_seq"])
    return f"{dept.code}-{dept.task_seq:03d}"


def _save_files(task, report, user, files):
    for f in files or ():
        Attachment.objects.create(
            task=task, report=report, file=f, name=f.name[:255], size=f.size or 0, uploaded_by=user,
        )


@transaction.atomic
def create_task(*, user, content, lead_department, director=None, deadline=None, doc_number="", doc_date=None,
                category=None, task_type=None, priority=Task.Priority.NORMAL,
                coop_departments=(), assign_now=True, files=()):
    """Lãnh đạo tự nhập thì là lãnh đạo chỉ đạo; Văn phòng/Thư ký nhập thay thì phải chọn lãnh đạo chỉ đạo."""
    _require(perm.can_create_task(user), "Chỉ Lãnh đạo hoặc Văn phòng/Thư ký được giao nhiệm vụ.")
    if director is None and user.is_leader:
        director = user
    if director is None:
        raise ValidationError("Cần chọn lãnh đạo chỉ đạo.")
    if not director.is_active or not director.is_leader:
        raise ValidationError("Lãnh đạo chỉ đạo phải là tài khoản có vai trò Lãnh đạo.")
    coop = [d for d in coop_departments if d.pk != lead_department.pk]

    task = Task.objects.create(
        code=_next_code(lead_department), director=director,
        content=content, doc_number=doc_number, doc_date=doc_date, assigner=user,
        lead_department=lead_department, category=category, task_type=task_type,
        priority=priority, deadline=deadline, original_deadline=deadline,
        state=S.ASSIGNED if assign_now else S.DRAFT,
    )
    task.coop_departments.set(coop)
    _save_files(task, None, user, files)
    _log(task, user, "Tạo nhiệm vụ", "director", "", director.display_name)
    if assign_now:
        _log(task, user, "Giao cho đơn vị", "lead_department", "", lead_department.name)
    return task


@transaction.atomic
def assign_task(task, user):
    task = _lock(task)
    _require(perm.can_assign(user, task))
    task.state = S.ASSIGNED
    task.save(update_fields=["state", "updated_at"])
    _log(task, user, "Giao cho đơn vị", "state", S.DRAFT.label, S.ASSIGNED.label)
    return task


@transaction.atomic
def accept_task(task, user):
    task = _lock(task)
    _require(perm.can_accept(user, task), "Chỉ đơn vị chủ trì được tiếp nhận nhiệm vụ mới giao.")
    task.state = S.IN_PROGRESS
    task.save(update_fields=["state", "updated_at"])
    _log(task, user, "Tiếp nhận", "state", S.ASSIGNED.label, S.IN_PROGRESS.label)
    return task


@transaction.atomic
def submit_report(task, user, *, result, progress, request_completion=False, files=()):
    """Báo cáo tiến độ. Đơn vị chủ trì báo cáo khi nhiệm vụ còn 'Mới giao' thì coi như tiếp nhận luôn."""
    task = _lock(task)
    _require(perm.can_report(user, task))
    result = (result or "").strip()
    if not result:
        raise ValidationError("Cần nhập kết quả thực hiện.")
    if not 0 <= progress <= 100:
        raise ValidationError("% hoàn thành phải từ 0 đến 100.")
    if request_completion:
        _require(perm.can_request_completion(user, task), "Chỉ đơn vị chủ trì được đề nghị hoàn thành.")

    is_main_reporter = perm.is_lead_unit(user, task) or perm.is_assignee(user, task)
    report = TaskReport.objects.create(
        task=task, author=user, department=user.department, result=result,
        progress=100 if request_completion else progress, request_completion=request_completion,
    )
    _save_files(task, report, user, files)

    task.last_reported_at = report.created_at
    fields = ["updated_at", "last_reported_at"]
    if task.state == S.ASSIGNED and is_main_reporter:
        task.state = S.IN_PROGRESS
        fields.append("state")
        _log(task, user, "Tiếp nhận", "state", S.ASSIGNED.label, S.IN_PROGRESS.label)
    if is_main_reporter:
        # Kết quả của đơn vị phối hợp chỉ nằm trong lịch sử báo cáo, không thay cột Kết quả thực hiện.
        task.latest_result = result
        task.progress = report.progress
        fields += ["latest_result", "progress"]
    _log(task, user, "Báo cáo tiến độ", note=f"{report.progress}%")

    if request_completion:
        old = task.get_state_display()
        task.state = S.PENDING_APPROVAL
        task.completion_requested_on = timezone.localdate()
        task.return_reason = ""
        fields += ["state", "completion_requested_on", "return_reason"]
        _log(task, user, "Đề nghị hoàn thành", "state", old, S.PENDING_APPROVAL.label)

    task.save(update_fields=list(dict.fromkeys(fields)))
    return report


@transaction.atomic
def approve_task(task, user):
    task = _lock(task)
    _require(perm.can_approve(user, task), "Bạn không phải người duyệt nhiệm vụ này.")
    task.state = S.DONE
    # Ngày hoàn thành = ngày đề nghị, không phải ngày duyệt (mục 5).
    task.completed_on = task.completion_requested_on or timezone.localdate()
    task.approved_by = user
    task.approved_at = timezone.now()
    task.save(update_fields=["state", "completed_on", "approved_by", "approved_at", "updated_at"])
    _log(task, user, "Duyệt hoàn thành", "state", S.PENDING_APPROVAL.label, S.DONE.label)
    return task


@transaction.atomic
def return_task(task, user, *, reason):
    task = _lock(task)
    _require(perm.can_approve(user, task), "Bạn không phải người duyệt nhiệm vụ này.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Cần nhập lý do trả lại.")
    task.state = S.IN_PROGRESS
    task.completion_requested_on = None
    task.return_reason = reason
    task.save(update_fields=["state", "completion_requested_on", "return_reason", "updated_at"])
    _log(task, user, "Trả lại", "state", S.PENDING_APPROVAL.label, S.IN_PROGRESS.label, note=reason)
    return task


@transaction.atomic
def cancel_task(task, user, *, reason):
    task = _lock(task)
    _require(perm.can_cancel(user, task))
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Cần nhập lý do hủy.")
    old = task.get_state_display()
    task.state = S.CANCELLED
    task.return_reason = reason
    task.save(update_fields=["state", "return_reason", "updated_at"])
    _log(task, user, "Hủy nhiệm vụ", "state", old, S.CANCELLED.label, note=reason)
    return task


@transaction.atomic
def create_subtask(parent, user, *, assignee, content, deadline=None):
    parent = _lock(parent)
    _require(perm.can_create_subtask(user, parent), "Chỉ đơn vị chủ trì được giao việc con.")
    if not assignee.is_active or assignee.department_id not in parent.lead_department.descendant_ids():
        raise ValidationError("Chỉ giao được cho nhân viên đang làm việc tại đơn vị chủ trì hoặc đơn vị trực thuộc.")
    if parent.deadline and deadline and deadline > parent.deadline:
        raise ValidationError(f"Hạn việc con không được muộn hơn hạn nhiệm vụ cha ({_fmt_date(parent.deadline)}).")
    if parent.deadline and not deadline:
        deadline = parent.deadline

    n = parent.subtasks.count() + 1
    if parent.state == S.ASSIGNED:
        parent.state = S.IN_PROGRESS
        parent.save(update_fields=["state", "updated_at"])
        _log(parent, user, "Tiếp nhận", "state", S.ASSIGNED.label, S.IN_PROGRESS.label)

    child = Task.objects.create(
        code=f"{parent.code}.{n}", parent=parent, content=content, assigner=user, assignee=assignee,
        lead_department=parent.lead_department, category=parent.category, task_type=parent.task_type,
        doc_number=parent.doc_number, doc_date=parent.doc_date,
        deadline=deadline, original_deadline=deadline, state=S.IN_PROGRESS,
    )
    _log(child, user, "Giao cho nhân viên", "assignee", "", assignee.full_name)
    _log(parent, user, "Giao việc con", note=f"{child.code} – {assignee.full_name}")
    return child


@transaction.atomic
def request_extension(task, user, *, new_deadline, reason):
    task = _lock(task)
    _require(perm.can_request_extension(user, task))
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Cần nhập lý do gia hạn.")
    if new_deadline <= task.deadline:
        raise ValidationError("Hạn mới phải sau hạn hiện tại.")
    ext = TaskExtension.objects.create(
        task=task, old_deadline=task.deadline, new_deadline=new_deadline, reason=reason, requested_by=user,
    )
    _log(task, user, "Xin gia hạn", "deadline", _fmt_date(task.deadline), _fmt_date(new_deadline), note=reason)
    return ext


@transaction.atomic
def decide_extension(extension, user, *, approve):
    ext = TaskExtension.objects.select_for_update().get(pk=extension.pk)
    task = _lock(ext.task)
    _require(perm.can_decide_extension(user, task))
    if ext.state != TaskExtension.State.PENDING:
        raise ValidationError("Đề nghị gia hạn này đã được xử lý.")
    ext.state = TaskExtension.State.APPROVED if approve else TaskExtension.State.REJECTED
    ext.decided_by = user
    ext.decided_at = timezone.now()
    ext.save(update_fields=["state", "decided_by", "decided_at"])
    if approve:
        old = task.deadline
        task.deadline = ext.new_deadline
        task.save(update_fields=["deadline", "updated_at"])
        _log(task, user, "Duyệt gia hạn", "deadline", _fmt_date(old), _fmt_date(ext.new_deadline))
    else:
        _log(task, user, "Từ chối gia hạn", note=f"Đề nghị đến {_fmt_date(ext.new_deadline)}")
    return ext
