"""Số liệu cho trang Tổng quan (Dashboard), tuân thủ quyền nhìn thấy dữ liệu của người dùng."""

import calendar
from datetime import date, timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import Department, User

from .models import Task, TaskExtension
from .navigation import action_q, link
from .selectors import visible_tasks

S = Task.State
PERIOD_TYPES = [("thang", "Tháng"), ("quy", "Quý"), ("nam", "Năm")]


def _shift_month(year, month, delta):
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def _month_bounds(year, month):
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _quarter_bounds(year, q):
    m0 = (q - 1) * 3 + 1
    m1 = m0 + 2
    return date(year, m0, 1), date(year, m1, calendar.monthrange(year, m1)[1])


def _resolve_period(ky, moc, today):
    """Phân tích tham số kỳ (thang/quy/nam) và mốc thời gian. Trả về dict thông tin kỳ."""
    if ky not in ("thang", "quy", "nam"):
        ky = "thang"

    if ky == "thang":
        y, m = today.year, today.month
        if moc and "-" in moc:
            parts = moc.split("-")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                yy, mm = int(parts[0]), int(parts[1])
                if 2000 <= yy <= 2100 and 1 <= mm <= 12:
                    y, m = yy, mm
        start, end = _month_bounds(y, m)
        py, pm = _shift_month(y, m, -1)
        prev_start, prev_end = _month_bounds(py, pm)
        value = f"{y:04d}-{m:02d}"
        label = f"Tháng {m:02d}/{y}"
        prev_label = f"T{pm}"
        options = []
        for i in range(12):
            oy, om = _shift_month(today.year, today.month, -i)
            options.append((f"{oy:04d}-{om:02d}", f"Tháng {om:02d}/{oy}"))
    elif ky == "quy":
        y, q = today.year, (today.month - 1) // 3 + 1
        if moc and "-Q" in moc:
            parts = moc.split("-Q")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                yy, qq = int(parts[0]), int(parts[1])
                if 2000 <= yy <= 2100 and 1 <= qq <= 4:
                    y, q = yy, qq
        start, end = _quarter_bounds(y, q)
        pq_idx = y * 4 + (q - 1) - 1
        py, pq = pq_idx // 4, pq_idx % 4 + 1
        prev_start, prev_end = _quarter_bounds(py, pq)
        value = f"{y:04d}-Q{q}"
        label = f"Quý {q}/{y}"
        prev_label = f"Q{pq}/{py}"
        options = []
        cur_idx = today.year * 4 + (today.month - 1) // 3
        for i in range(8):
            idx = cur_idx - i
            oy, oq = idx // 4, idx % 4 + 1
            options.append((f"{oy:04d}-Q{oq}", f"Quý {oq}/{oy}"))
    else:
        y = int(moc) if (moc and moc.isdigit() and 2000 <= int(moc) <= 2100) else today.year
        start, end = date(y, 1, 1), date(y, 12, 31)
        prev_start, prev_end = date(y - 1, 1, 1), date(y - 1, 12, 31)
        value = f"{y:04d}"
        label = f"Năm {y}"
        prev_label = str(y - 1)
        options = [(str(today.year - i), f"Năm {today.year - i}") for i in range(3)]

    return {
        "ky": ky,
        "value": value,
        "label": label,
        "prev_label": prev_label,
        "start": start,
        "end": end,
        "prev_start": prev_start,
        "prev_end": prev_end,
        "options": options,
    }


def _classify(task, ref_date):
    if task.state == S.DONE:
        if not task.deadline:
            return "dok"
        end = task.completed_on or ref_date
        return "dlate" if end > task.deadline else "dok"
    days = task.days_overdue(today=ref_date)
    if days is not None and days > 0:
        return "olate"
    return "ook"


def _milestone(task, today):
    """Kiểm tra mốc thời gian 75% / 90% cho nhiệm vụ mở từ 15 ngày trở lên."""
    if not task.is_open or not task.deadline:
        return None
    start = timezone.localdate(task.created_at)
    total_days = (task.deadline - start).days
    if total_days < 15:
        return None
    elapsed = (today - start).days
    if elapsed < 0 or today > task.deadline:
        return None
    ratio = elapsed / total_days
    if ratio < 0.75:
        return None
    time_pct = round(ratio * 100)
    level = "90" if ratio >= 0.90 else "75"
    at_risk = (time_pct - task.progress) >= 20
    return {
        "task": task,
        "level": level,
        "label": f"Mốc {level}%",
        "time_pct": time_pct,
        "progress": task.progress,
        "at_risk": at_risk,
        "on_track": task.progress >= time_pct - 5,
    }


def _list_url(**params):
    return reverse("tasks:list") + link(**params)


def _dash_url(**params):
    return reverse("tasks:dashboard") + link(**params)


def build_dashboard(request):
    user = request.user
    today = timezone.localdate()
    period = _resolve_period(request.GET.get("ky", "thang"), request.GET.get("moc", ""), today)

    # Nhiệm vụ thuộc phạm vi người dùng thấy (bỏ Nháp & Đã hủy khỏi thống kê thực hiện).
    visible = visible_tasks(user).filter(Q(parent__isnull=True) | Q(assignee__user=user)).exclude(
        state__in=[S.DRAFT, S.CANCELLED]
    )

    # Bộ lọc đơn vị & lãnh đạo trên thanh đầu trang Tổng quan.
    keep = {}
    phong = request.GET.get("phong", "")
    ld = request.GET.get("ld", "")
    filtered = visible
    selected_dept = None
    if phong.isdigit() and user.sees_all_tasks:
        selected_dept = Department.objects.filter(pk=int(phong), is_active=True).first()
        if selected_dept:
            keep["phong"] = str(selected_dept.pk)
            dept_ids = selected_dept.descendant_ids()
            filtered = filtered.filter(Q(lead_department_id__in=dept_ids) | Q(coop_departments__id__in=dept_ids)).distinct()
    selected_leader = None
    if ld.isdigit():
        selected_leader = User.objects.filter(pk=int(ld)).first()
        if selected_leader:
            keep["ld"] = str(selected_leader.pk)
            filtered = filtered.filter(director_id=selected_leader.pk)

    # Danh sách nhiệm vụ trong kỳ: việc đang mở (tạo <= cuối kỳ) + việc đã hoàn thành trong kỳ.
    ref_date = min(today, period["end"])
    end_dt_cutoff = period["end"] + timedelta(days=1)
    in_period_qs = filtered.filter(
        Q(state__in=Task.OPEN_STATES, created_at__date__lt=end_dt_cutoff)
        | Q(state=S.DONE, completed_on__gte=period["start"], completed_on__lte=period["end"])
    ).select_related("lead_department", "lead_department__parent", "director", "director__employee", "category")
    tasks = list(in_period_qs)

    # ---------- Tổng hợp: 4 nhóm (Donut), Trạng thái (Đơn vị), Phân loại (Nguồn), Tải chỉ đạo (Lãnh đạo) ----------
    totals = {"dok": 0, "dlate": 0, "ook": 0, "olate": 0}
    dept_map = {}
    cat_map = {}
    leader_map = {}
    for t in tasks:
        g = _classify(t, ref_date)
        totals[g] += 1
        is_over = g == "olate"

        # Gom theo đơn vị cấp 1 (hoặc đơn vị chủ trì trực tiếp nếu xem trong 1 phòng) theo trạng thái xử lý
        dept = t.lead_department
        while user.sees_all_tasks and dept.parent_id and not selected_dept:
            dept = dept.parent
        row = dept_map.setdefault(dept.pk, {
            "id": dept.pk, "code": dept.code, "name": dept.name,
            "assigned": 0, "in_progress": 0, "pending_approval": 0, "done": 0, "overdue": 0,
            "url": _list_url(tab="all", phong=str(dept.pk) if user.sees_all_tasks else "", **{k: v for k, v in keep.items() if k != "phong"}),
        })
        if t.state in ("assigned", "in_progress", "pending_approval", "done"):
            row[t.state] += 1
        if is_over:
            row["overdue"] += 1

        # Gom theo Phân loại / nguồn giao việc
        ckey = t.category_id or 0
        crow = cat_map.setdefault(ckey, {
            "id": ckey,
            "code": t.category.code if t.category else "Khác",
            "name": t.category.name if t.category else "Chưa phân loại",
            "count": 0, "open": 0, "done": 0, "overdue": 0,
            "url": _list_url(tab="all", pl=str(t.category_id) if t.category_id else "", **keep),
        })
        crow["count"] += 1
        if t.state == S.DONE:
            crow["done"] += 1
        else:
            crow["open"] += 1
        if is_over:
            crow["overdue"] += 1

        # Gom tải chỉ đạo theo Lãnh đạo (bảng gọn: Đang mở · Chờ duyệt · Quá hạn)
        if t.director_id:
            ld_keep = {k: v for k, v in keep.items() if k != "ld"}
            lrow = leader_map.setdefault(t.director_id, {
                "id": t.director_id, "name": t.director.display_name,
                "open": 0, "pending": 0, "overdue": 0, "done": 0, "total": 0,
                "url": _list_url(tab="open", ld=str(t.director_id), **ld_keep),
                "pending_url": _list_url(tab="pending", ld=str(t.director_id), **ld_keep),
                "overdue_url": _list_url(tab="overdue", ld=str(t.director_id), **ld_keep),
            })
            lrow["total"] += 1
            if t.state == S.DONE:
                lrow["done"] += 1
            else:
                lrow["open"] += 1
            if t.state == S.PENDING_APPROVAL:
                lrow["pending"] += 1
            if is_over:
                lrow["overdue"] += 1

    # Bổ sung các đơn vị cấp 1 nhận việc chưa có nhiệm vụ trong kỳ (chỉ khi xem toàn công ty, không lọc đơn vị)
    if user.sees_all_tasks and not selected_dept and not selected_leader:
        for d in Department.objects.filter(parent__isnull=True, is_active=True, receives_tasks=True):
            dept_map.setdefault(d.pk, {
                "id": d.pk, "code": d.code, "name": d.name,
                "assigned": 0, "in_progress": 0, "pending_approval": 0, "done": 0, "overdue": 0,
                "url": _list_url(tab="all", phong=str(d.pk)),
            })

    dept_rows = sorted(
        dept_map.values(),
        key=lambda r: (-(r["assigned"] + r["in_progress"] + r["pending_approval"] + r["done"]), -r["overdue"], r["code"]),
    )
    all_total_for_pct = sum(c["count"] for c in cat_map.values()) or 1
    category_rows = sorted(
        ({**c, "pct": round(c["count"] / all_total_for_pct * 100)} for c in cat_map.values()),
        key=lambda r: (-r["count"], -r["overdue"], r["code"]),
    )
    leader_rows = sorted(
        leader_map.values(),
        key=lambda r: (-r["open"], -r["pending"], -r["overdue"], r["name"]),
    )

    done_total = totals["dok"] + totals["dlate"]
    open_total = totals["ook"] + totals["olate"]
    all_total = done_total + open_total
    ontime_pct = round(totals["dok"] / done_total * 100) if done_total else None

    # So sánh kỳ trước: tỷ lệ đúng hạn và số quá hạn kỳ trước
    prev_done = list(filtered.filter(
        state=S.DONE, completed_on__gte=period["prev_start"], completed_on__lte=period["prev_end"],
    ))
    prev_dok = sum(1 for t in prev_done if not t.deadline or (t.completed_on or period["prev_end"]) <= t.deadline)
    prev_ontime_pct = round(prev_dok / len(prev_done) * 100) if prev_done else None
    ontime_delta = (ontime_pct - prev_ontime_pct) if (ontime_pct is not None and prev_ontime_pct is not None) else None

    # ---------- Xu hướng 6 tháng gần nhất (Giao mới, Hoàn thành, Quá hạn) ----------
    months_meta = []
    for i in range(5, -1, -1):
        my, mm = _shift_month(today.year, today.month, -i)
        ms, me = _month_bounds(my, mm)
        months_meta.append((my, mm, ms, me))

    all_for_flow = list(filtered.values_list("created_at", "state", "completed_on", "deadline", "completion_requested_on"))
    flow_months, flow_new, flow_done, overdue_trend = [], [], [], []
    for my, mm, ms, me in months_meta:
        flow_months.append(f"T{mm}")
        new_c = done_c = over_c = 0
        snap = min(me, today)
        for created_at, st, comp_on, dl, req_on in all_for_flow:
            cdate = timezone.localdate(created_at)
            if ms <= cdate <= me:
                new_c += 1
            if st == S.DONE and comp_on and ms <= comp_on <= me:
                done_c += 1
            # Ước lượng việc đang quá hạn tại cuối tháng snap
            if cdate <= snap and (st in Task.OPEN_STATES or (st == S.DONE and comp_on and comp_on > snap)):
                if dl and snap > dl:
                    if not (st == S.PENDING_APPROVAL and req_on and req_on <= dl):
                        over_c += 1
        flow_new.append(new_c)
        flow_done.append(done_c)
        overdue_trend.append(over_c)

    overdue_delta = overdue_trend[-1] - overdue_trend[-2] if len(overdue_trend) >= 2 else None

    # ---------- Mốc kiểm tra 75% / 90% ----------
    open_tasks = [t for t in tasks if t.is_open]
    milestones = [m for t in open_tasks if (m := _milestone(t, today)) is not None]
    milestones.sort(key=lambda m: (not m["at_risk"], -m["time_pct"], m["progress"]))
    m75_count = sum(1 for m in milestones if m["level"] == "75")
    m90_count = sum(1 for m in milestones if m["level"] == "90")
    at_risk_count = sum(1 for m in milestones if m["at_risk"])

    # ---------- Quá hạn lâu nhất ----------
    overdue_items = []
    for t in open_tasks:
        days = t.days_overdue(today=today)
        if days is not None and days > 0:
            overdue_items.append({"task": t, "days": days})
    overdue_items.sort(key=lambda x: -x["days"])

    # ---------- Khối "Cần xử lý" thích ứng theo vai trò ----------
    if user.sees_all_tasks:
        action_tasks = list(filtered.filter(action_q(user, today)).select_related("lead_department"))
        pending_exts = {
            e.task_id: e
            for e in TaskExtension.objects.filter(
                task_id__in=[t.pk for t in action_tasks], state=TaskExtension.State.PENDING,
            )
        }
        action_items = []
        pending_approval_cnt = 0
        pending_ext_cnt = 0
        for t in action_tasks:
            if t.state == S.PENDING_APPROVAL:
                pending_approval_cnt += 1
                action_items.append({
                    "task": t, "badge_cls": "blue", "icon": "rate_review", "badge": "Chờ duyệt HT",
                })
            elif t.pk in pending_exts:
                ext = pending_exts[t.pk]
                extra_days = (ext.new_deadline - ext.old_deadline).days
                pending_ext_cnt += 1
                action_items.append({
                    "task": t, "badge_cls": "m90", "icon": "more_time", "badge": f"Xin gia hạn +{extra_days} ngày",
                })
        action_card = {
            "title": "Chờ tôi duyệt",
            "subtitle": f"{pending_approval_cnt} chờ duyệt · {pending_ext_cnt} gia hạn",
            "count": len(action_items),
            "url": _list_url(tab="action", **keep),
            "kpi_foot": [
                ("chip", f"{pending_approval_cnt} chờ duyệt"),
                ("chip", f"{pending_ext_cnt} gia hạn"),
            ],
            "items": action_items[:5],
            "empty": "Không có việc nào",
        }
    elif user.is_unit:
        new_tasks = [t for t in open_tasks if t.state == S.ASSIGNED]
        due_soon = [
            t for t in open_tasks
            if t.state == S.IN_PROGRESS and t.deadline_status(today=today) == "due_soon"
        ]
        unit_items = [
            {"task": t, "badge_cls": "blue", "icon": "new_releases", "badge": "Cần tiếp nhận"}
            for t in new_tasks
        ] + [
            {"task": t, "badge_cls": "m75", "icon": "schedule", "badge": f"Còn {-t.days_overdue(today)} ngày"}
            for t in due_soon
        ]
        action_card = {
            "title": "Cần đơn vị xử lý",
            "subtitle": f"{len(new_tasks)} mới giao · {len(due_soon)} sắp đến hạn",
            "count": len(unit_items),
            "url": _list_url(tab="new" if new_tasks else "open", **keep),
            "kpi_foot": [
                ("chip blue", f"{len(new_tasks)} mới giao"),
                ("chip m75", f"{len(due_soon)} sắp đến hạn"),
            ],
            "items": unit_items[:5],
            "empty": "Không có việc nào",
        }
    else:
        soon = [t for t in open_tasks if t.deadline_status(today=today) in ("due_soon", "overdue")]
        soon.sort(key=lambda t: t.deadline or date.max)
        action_card = {
            "title": "Việc ưu tiên",
            "subtitle": f"{len(soon)} sắp hạn / quá hạn",
            "count": len(soon),
            "url": _list_url(tab="open", **keep),
            "kpi_foot": [("chip", f"{open_total} đang mở")],
            "items": [
                {
                    "task": t,
                    "badge_cls": "red" if (t.days_overdue(today) or 0) > 0 else "m75",
                    "icon": "schedule",
                    "badge": f"Quá {t.days_overdue(today)} ngày" if (t.days_overdue(today) or 0) > 0 else f"Còn {-(t.days_overdue(today) or 0)} ngày",
                }
                for t in soon[:5]
            ],
            "empty": "Không có việc nào",
        }

    # ---------- Lựa chọn bộ lọc cho thanh công cụ ----------
    dept_options = []
    if user.sees_all_tasks:
        depts = Department.objects.filter(parent__isnull=True, is_active=True, receives_tasks=True)
        dept_options = [
            (str(d.pk), f"{d.code} – {d.name}", _dash_url(ky=period["ky"], moc=period["value"], phong=str(d.pk), ld=keep.get("ld", "")), selected_dept and selected_dept.pk == d.pk)
            for d in depts
        ]
    directors = sorted(User.objects.filter(pk__in=visible.values("director")), key=lambda u: u.display_name)
    leader_options = [
        (str(u.pk), u.display_name, _dash_url(ky=period["ky"], moc=period["value"], phong=keep.get("phong", ""), ld=str(u.pk)), selected_leader and selected_leader.pk == u.pk)
        for u in directors
    ]
    period_tabs = [
        (k, lbl, _dash_url(ky=k, **keep), k == period["ky"])
        for k, lbl in PERIOD_TYPES
    ]
    period_options = [
        (val, lbl, _dash_url(ky=period["ky"], moc=val, **keep), val == period["value"])
        for val, lbl in period["options"]
    ]

    chart_payload = {
        "totals": totals,
        "all_total": all_total,
        "done_total": done_total,
        "open_total": open_total,
        "depts": dept_rows,
        "categories": category_rows,
        "leaders": leader_rows,
        "months": flow_months,
        "flow": [
            {"name": "Giao mới", "color": "#257de0", "values": flow_new},
            {"name": "Hoàn thành", "color": "#00b894", "values": flow_done},
        ],
        "outcome_urls": {
            key: _list_url(tab="all", kt=key, **keep)
            for key in ("dok", "dlate", "ook", "olate")
        },
        "kpis": [
            {
                "label": "Đang thực hiện",
                "icon": "autorenew",
                "color": "#0b57d0",
                "bg": "#e8f0fe",
                "value": open_total,
                "unit": "nhiệm vụ",
                "url": _list_url(tab="open", **keep),
                "summary": (
                    [{"text": f"{totals['ook']} trong hạn", "tone": "ok"}]
                    + ([{"text": f"{totals['olate']} quá hạn", "tone": "bad"}] if totals["olate"] else [])
                ) if open_total else [{"text": "Không có việc", "tone": "muted"}],
            },
            {
                "label": "Quá hạn",
                "icon": "schedule",
                "color": "#c5221f",
                "bg": "#fce8e6",
                "value": totals["olate"],
                "unit": "nhiệm vụ",
                "alert": totals["olate"] > 0,
                "url": _list_url(tab="overdue", **keep),
                "delta": (
                    ["good" if overdue_delta <= 0 else "bad",
                     "arrow_downward" if overdue_delta <= 0 else "arrow_upward",
                     f"{abs(overdue_delta)} so với {period['prev_label']}"]
                    if overdue_delta is not None and overdue_delta != 0 else None
                ),
                "summary": (
                    [{"text": "Đúng tiến độ", "tone": "good"}]
                    if not totals["olate"]
                    else [{"text": f"Lâu nhất {overdue_items[0]['days']} ngày", "tone": "bad"}]
                ),
            },
            {
                "label": "Đến mốc kiểm tra",
                "icon": "flag",
                "color": "#b06000",
                "bg": "#fef7e0",
                "value": len(milestones),
                "unit": "nhiệm vụ",
                "url": _list_url(tab="open", moc="all", **keep),
                "summary": (
                    [{"text": f"{m75_count} mốc 75%", "tone": "warn"}]
                    + [{"text": f"{m90_count} mốc 90%", "tone": "warn2"}]
                    + ([{"text": f"{at_risk_count} nguy cơ chậm", "tone": "bad"}] if at_risk_count else [])
                ) if milestones else [{"text": "Chưa đến mốc", "tone": "muted"}],
            },
            {
                "label": action_card["title"],
                "icon": "how_to_reg" if user.sees_all_tasks else "assignment_late",
                "color": "#6a4ce2",
                "bg": "#f3e8fd",
                "value": action_card["count"],
                "unit": "nhiệm vụ",
                "url": action_card["url"],
                "summary": (
                    [{"text": txt, "tone": "muted"} for _, txt in action_card["kpi_foot"]]
                    if action_card["count"]
                    else [{"text": action_card["empty"], "tone": "muted"}]
                ),
            },
        ],
    }

    return {
        "period": period,
        "period_tabs": period_tabs,
        "period_options": period_options,
        "dept_options": dept_options,
        "leader_options": leader_options,
        "selected_dept": selected_dept,
        "selected_leader": selected_leader,
        "clear_dept_url": _dash_url(ky=period["ky"], moc=period["value"], ld=keep.get("ld", "")),
        "clear_leader_url": _dash_url(ky=period["ky"], moc=period["value"], phong=keep.get("phong", "")),
        "ontime_pct": ontime_pct,
        "ontime_delta": ontime_delta,
        "done_total": done_total,
        "all_total": all_total,
        "action_card": action_card,
        "milestones": milestones[:5],
        "milestones_total": len(milestones),
        "milestones_url": _list_url(tab="open", moc="all", **keep),
        "overdue_items": overdue_items[:5],
        "overdue_total": len(overdue_items),
        "overdue_url": _list_url(tab="overdue", **keep),
        "show_dept_chart": user.sees_all_tasks or len(dept_rows) > 1,
        "chart_data": chart_payload,
    }
