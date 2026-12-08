from django import template
from django.utils.html import format_html

from .. import permissions as perm
from ..models import Task

register = template.Library()


@register.filter
def state_badge(task):
    return format_html('<span class="pill pill-{}">{}</span>', task.state, task.get_state_display())


@register.filter
def days_cell(task):
    """Cột Số ngày: 'Quá 6 ngày' đỏ, 'Còn 2 ngày' vàng, '—' khi không áp dụng."""
    days = task.days_overdue()
    if days is None:
        return "—"
    if task.state == Task.State.DONE:
        if days > 0:
            return format_html('<span class="due due-over">Trễ {} ngày</span>', days)
        return format_html('<span class="due due-done">Đúng hạn</span>')
    if days > 0:
        return format_html('<span class="due due-over">Quá {} ngày</span>', days)
    if days == 0:
        return format_html('<span class="due due-today">Hạn hôm nay</span>')
    if task.deadline_status() == "due_soon":
        return format_html('<span class="due due-soon">Còn {} ngày</span>', -days)
    return format_html('<span class="due due-ok">Còn {} ngày</span>', -days)


@register.filter
def can_report(task, user):
    return perm.can_report(user, task)


@register.filter
def can_accept(task, user):
    return perm.can_accept(user, task)


@register.filter
def can_approve(task, user):
    return perm.can_approve(user, task)


@register.filter
def unit_role_badge(task, dept_ids):
    """Nhãn Chủ trì / Phối hợp cho người dùng thuộc đơn vị."""
    if not dept_ids or task.is_subtask:
        return ""
    if task.lead_department_id in dept_ids:
        return format_html('<span class="tag tag-lead">Chủ trì</span>')
    if any(d.pk in dept_ids for d in task.coop_departments.all()):
        return format_html('<span class="tag tag-coop">Phối hợp</span>')
    return ""


@register.filter
def vn_date(value):
    return value.strftime("%d/%m/%Y") if value else "—"
