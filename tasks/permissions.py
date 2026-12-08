"""Ai được làm gì với một nhiệm vụ (ma trận quyền, mục 2).

Dùng ở cả services (chặn thao tác) và giao diện (ẩn/hiện nút).
Việc con thuộc nội bộ đơn vị: đơn vị chủ trì giao, nhân viên báo cáo, đơn vị duyệt.
"""

from django.conf import settings
from django.utils import timezone

from .models import Task, TaskExtension

S = Task.State


def _dept_id(user):
    dept = user.department
    return dept.pk if dept else None


def is_lead_unit(user, task):
    return user.is_unit and _dept_id(user) == task.lead_department_id


def is_coop_unit(user, task):
    return user.is_unit and task.coop_departments.filter(pk=_dept_id(user)).exists()


def is_assignee(user, task):
    return task.assignee_id is not None and task.assignee.user_id == user.pk


def can_create_task(user):
    return user.sees_all_tasks


def can_manage(user, task):
    """Giao, hủy nhiệm vụ, duyệt gia hạn."""
    if task.is_subtask:
        return is_lead_unit(user, task)
    return user.sees_all_tasks


def can_assign(user, task):
    return task.state == S.DRAFT and can_manage(user, task)


def can_cancel(user, task):
    return task.state not in Task.CLOSED_STATES and can_manage(user, task)


def can_accept(user, task):
    return task.state == S.ASSIGNED and not task.is_subtask and is_lead_unit(user, task)


def can_report(user, task):
    if task.state not in (S.ASSIGNED, S.IN_PROGRESS):
        return False
    if task.is_subtask:
        return is_assignee(user, task) or is_lead_unit(user, task)
    return is_lead_unit(user, task) or is_coop_unit(user, task)


def can_request_completion(user, task):
    if task.is_subtask:
        return is_assignee(user, task) or is_lead_unit(user, task)
    return is_lead_unit(user, task)


def can_approve(user, task, today=None):
    """Lãnh đạo chỉ đạo duyệt; quá N ngày chưa duyệt thì Văn phòng/Thư ký được duyệt thay."""
    if task.state != S.PENDING_APPROVAL:
        return False
    if task.is_subtask:
        return is_lead_unit(user, task)
    if user.is_admin_role or user.pk == task.director_id:
        return True
    if user.is_office and task.completion_requested_on:
        today = today or timezone.localdate()
        waited = (today - task.completion_requested_on).days
        return waited >= settings.QLCV["APPROVAL_FALLBACK_DAYS"]
    return False


def can_request_extension(user, task):
    return (
        not task.is_subtask
        and task.state in (S.ASSIGNED, S.IN_PROGRESS)
        and task.deadline is not None
        and is_lead_unit(user, task)
        and not task.extensions.filter(state=TaskExtension.State.PENDING).exists()
    )


def can_decide_extension(user, task):
    return not task.is_subtask and user.sees_all_tasks


def can_create_subtask(user, task):
    return not task.is_subtask and task.state in (S.ASSIGNED, S.IN_PROGRESS) and is_lead_unit(user, task)
