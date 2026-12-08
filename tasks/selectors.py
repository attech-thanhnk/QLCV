"""Truy vấn đọc dữ liệu, luôn lọc theo quyền nhìn thấy của người dùng (mục 2)."""

from django.db.models import Q

from .models import Task


def visible_tasks(user):
    qs = Task.objects.select_related(
        "lead_department", "category", "task_type", "assignee", "assigner", "director", "parent"
    )
    if not user.is_authenticated:
        return qs.none()
    if user.sees_all_tasks:
        return qs

    cond = Q(pk__in=[])
    if user.is_unit:
        # Đơn vị thấy việc của mình và của mọi đơn vị cấp dưới (mục 2.1).
        dept_ids = user.department.descendant_ids()
        cond |= Q(lead_department__in=dept_ids) | Q(coop_departments__in=dept_ids)
    if user.is_staff_member:
        cond |= Q(assignee=user.employee_or_none)
    return qs.filter(cond).exclude(state=Task.State.DRAFT).distinct()
