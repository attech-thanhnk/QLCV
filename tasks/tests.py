from datetime import date, timedelta

from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts import roles
from accounts.models import Department, Employee, User

from . import permissions as perm
from . import services
from .models import Category, DeadlineStatus, Task
from .selectors import visible_tasks

S = Task.State


def make_user(username, dept, *role_names):
    user = User.objects.create_user(username=username, password="x")
    user.groups.set([Group.objects.get_or_create(name=r)[0] for r in role_names])
    Employee.objects.create(code=username, full_name=username.title(), department=dept, user=user)
    return User.objects.get(pk=user.pk)  # bỏ cache role_names


class Base(TestCase):
    def setUp(self):
        self.vp = Department.objects.create(code="VP", name="Văn phòng", receives_tasks=True)
        self.attech = Department.objects.create(code="ATTECH", name="ATTECH", receives_tasks=True)
        self.bkt = Department.objects.create(code="BKT", name="Ban Kỹ thuật", receives_tasks=True)
        self.other = Department.objects.create(code="KHAC", name="Đơn vị khác", receives_tasks=True)
        self.leader = make_user("lanhdao", self.vp, roles.LEADER)
        self.leader2 = make_user("phogiamdoc", self.vp, roles.LEADER)
        self.office = make_user("thuky", self.vp, roles.OFFICE)
        self.unit = make_user("attech", self.attech, roles.UNIT)
        self.coop = make_user("bkt", self.bkt, roles.UNIT)
        self.outsider = make_user("khac", self.other, roles.UNIT)
        self.staff = make_user("nv", self.attech, roles.STAFF)

    def new_task(self, **kw):
        kw.setdefault("deadline", timezone.localdate() + timedelta(days=10))
        return services.create_task(
            user=self.leader, content="Nội dung", lead_department=self.attech,
            coop_departments=[self.bkt], **kw,
        )


class CodeTests(Base):
    def test_codes_are_sequential_per_department(self):
        self.assertEqual(self.new_task().code, "ATTECH-001")
        self.assertEqual(self.new_task().code, "ATTECH-002")
        other = services.create_task(user=self.leader, content="x", lead_department=self.bkt)
        self.assertEqual(other.code, "BKT-001")

    def test_only_leader_creates(self):
        with self.assertRaises(PermissionDenied):
            services.create_task(user=self.unit, content="x", lead_department=self.attech)


class FlowTests(Base):
    def test_full_lifecycle(self):
        task = self.new_task()
        self.assertEqual(task.state, S.ASSIGNED)
        task = services.accept_task(task, self.unit)
        self.assertEqual(task.state, S.IN_PROGRESS)
        services.submit_report(task, self.unit, result="Đang làm", progress=50)
        services.submit_report(task, self.unit, result="Xong", progress=90, request_completion=True)
        task.refresh_from_db()
        self.assertEqual(task.state, S.PENDING_APPROVAL)
        self.assertEqual(task.progress, 100)
        self.assertEqual(task.latest_result, "Xong")
        self.assertEqual(task.completion_requested_on, timezone.localdate())

        task = services.approve_task(task, self.leader)
        self.assertEqual(task.state, S.DONE)
        self.assertEqual(task.completed_on, task.completion_requested_on)
        self.assertEqual(task.reports.count(), 2)
        self.assertTrue(task.logs.filter(action="Duyệt hoàn thành").exists())

    def test_report_on_new_task_auto_accepts(self):
        task = self.new_task()
        services.submit_report(task, self.unit, result="Bắt đầu", progress=10)
        task.refresh_from_db()
        self.assertEqual(task.state, S.IN_PROGRESS)

    def test_coop_report_does_not_overwrite_result(self):
        task = self.new_task()
        services.submit_report(task, self.unit, result="Của chủ trì", progress=20)
        services.submit_report(task, self.coop, result="Của phối hợp", progress=99)
        task.refresh_from_db()
        self.assertEqual(task.latest_result, "Của chủ trì")
        self.assertEqual(task.progress, 20)

    def test_coop_cannot_request_completion(self):
        task = self.new_task()
        with self.assertRaises(PermissionDenied):
            services.submit_report(task, self.coop, result="x", progress=100, request_completion=True)

    def test_outsider_cannot_report(self):
        task = self.new_task()
        with self.assertRaises(PermissionDenied):
            services.submit_report(task, self.outsider, result="x", progress=10)

    def test_only_director_approves_office_after_3_days(self):
        task = self.new_task()
        self.assertEqual(task.director, self.leader)  # lãnh đạo tự nhập = lãnh đạo chỉ đạo
        services.submit_report(task, self.unit, result="x", progress=100, request_completion=True)
        task.refresh_from_db()
        with self.assertRaises(PermissionDenied):
            services.approve_task(task, self.unit)
        later = task.completion_requested_on + timedelta(days=3)
        self.assertFalse(perm.can_approve(self.leader2, task, today=later))  # lãnh đạo khác: không
        self.assertFalse(perm.can_approve(self.office, task))
        self.assertTrue(perm.can_approve(self.office, task, today=later))  # Văn phòng duyệt thay sau 3 ngày
        self.assertTrue(perm.can_approve(self.leader, task))

    def test_office_enters_for_director(self):
        with self.assertRaises(ValidationError):
            services.create_task(user=self.office, content="x", lead_department=self.attech)  # chưa chọn lãnh đạo
        with self.assertRaises(ValidationError):
            services.create_task(user=self.office, director=self.unit, content="x", lead_department=self.attech)
        task = services.create_task(user=self.office, director=self.leader2, content="x", lead_department=self.attech)
        self.assertEqual((task.assigner, task.director), (self.office, self.leader2))
        self.assertTrue(visible_tasks(self.office).filter(pk=task.pk).exists())
        services.submit_report(task, self.unit, result="x", progress=100, request_completion=True)
        task.refresh_from_db()
        self.assertFalse(perm.can_approve(self.leader, task))
        services.approve_task(task, self.leader2)

    def test_report_sets_last_reported_at(self):
        task = self.new_task()
        services.submit_report(task, self.unit, result="Mới cập nhật", progress=10)
        task.refresh_from_db()
        self.assertIsNotNone(task.last_reported_at)

    def test_return_requires_reason_and_reopens(self):
        task = self.new_task()
        services.submit_report(task, self.unit, result="x", progress=100, request_completion=True)
        with self.assertRaises(ValidationError):
            services.return_task(task, self.leader, reason=" ")
        task = services.return_task(task, self.leader, reason="Bổ sung số liệu")
        self.assertEqual(task.state, S.IN_PROGRESS)
        self.assertIsNone(task.completion_requested_on)

    def test_draft_then_assign(self):
        task = self.new_task(assign_now=False)
        self.assertEqual(task.state, S.DRAFT)
        self.assertFalse(visible_tasks(self.unit).filter(pk=task.pk).exists())
        services.assign_task(task, self.leader)
        self.assertTrue(visible_tasks(self.unit).filter(pk=task.pk).exists())

    def test_cancel(self):
        task = self.new_task()
        task = services.cancel_task(task, self.leader, reason="Không còn cần")
        self.assertEqual(task.state, S.CANCELLED)
        self.assertIsNone(task.days_overdue())


class SubtaskTests(Base):
    def test_subtask_flow(self):
        parent = self.new_task(deadline=date(2030, 1, 10))
        staff_emp = self.staff.employee
        child = services.create_subtask(parent, self.unit, assignee=staff_emp, content="Phần việc A")
        self.assertEqual(child.code, f"{parent.code}.1")
        self.assertEqual(child.deadline, parent.deadline)
        parent.refresh_from_db()
        self.assertEqual(parent.state, S.IN_PROGRESS)

        services.submit_report(child, self.staff, result="Xong A", progress=100, request_completion=True)
        child.refresh_from_db()
        with self.assertRaises(PermissionDenied):
            services.approve_task(child, self.leader)  # việc con do đơn vị duyệt
        services.approve_task(child, self.unit)
        child.refresh_from_db()
        self.assertEqual(child.state, S.DONE)

    def test_subtask_deadline_cannot_exceed_parent(self):
        parent = self.new_task(deadline=date(2030, 1, 10))
        with self.assertRaises(ValidationError):
            services.create_subtask(parent, self.unit, assignee=self.staff.employee, content="x", deadline=date(2030, 2, 1))

    def test_subtask_to_staff_of_child_unit(self):
        dai = Department.objects.create(code="ATTECH.01", name="Đài A", parent=self.attech)
        emp = Employee.objects.create(full_name="Nhân viên đài", department=dai)
        child = services.create_subtask(self.new_task(), self.unit, assignee=emp, content="x")
        self.assertEqual(child.assignee, emp)

    def test_subtask_only_for_own_staff(self):
        parent = self.new_task()
        with self.assertRaises(ValidationError):
            services.create_subtask(parent, self.unit, assignee=self.outsider.employee, content="x")

    def test_staff_sees_only_own_subtask(self):
        parent = self.new_task()
        child = services.create_subtask(parent, self.unit, assignee=self.staff.employee, content="x")
        visible = set(visible_tasks(self.staff).values_list("pk", flat=True))
        self.assertEqual(visible, {child.pk})


class ExtensionTests(Base):
    def test_extension_approved_keeps_original(self):
        task = self.new_task(deadline=date(2030, 1, 10))
        ext = services.request_extension(task, self.unit, new_deadline=date(2030, 1, 20), reason="Chờ thiết bị")
        self.assertFalse(perm.can_request_extension(self.unit, task))  # đã có đề nghị đang chờ
        services.decide_extension(ext, self.leader, approve=True)
        task.refresh_from_db()
        self.assertEqual(task.deadline, date(2030, 1, 20))
        self.assertEqual(task.original_deadline, date(2030, 1, 10))

    def test_extension_must_be_later(self):
        task = self.new_task(deadline=date(2030, 1, 10))
        with self.assertRaises(ValidationError):
            services.request_extension(task, self.unit, new_deadline=date(2030, 1, 5), reason="x")


class DeadlineTests(Base):
    def test_calendar_days_overdue_matches_vatm(self):
        # Hạn 25/11, ngày 01/12 -> quá 6 ngày (giống cổng VATM).
        task = self.new_task(deadline=date(2026, 11, 25))
        self.assertEqual(task.days_overdue(today=date(2026, 12, 1)), 6)
        self.assertEqual(task.deadline_status(today=date(2026, 12, 1)), DeadlineStatus.OVERDUE)

    def test_due_soon_and_on_track(self):
        task = self.new_task(deadline=date(2026, 12, 4))
        self.assertEqual(task.deadline_status(today=date(2026, 12, 1)), DeadlineStatus.DUE_SOON)
        self.assertEqual(task.deadline_status(today=date(2026, 11, 20)), DeadlineStatus.ON_TRACK)

    def test_no_deadline(self):
        task = self.new_task(deadline=None)
        self.assertIsNone(task.days_overdue())
        self.assertEqual(task.deadline_status(), DeadlineStatus.NO_DEADLINE)

    def test_pending_uses_request_date_not_today(self):
        task = self.new_task(deadline=date(2026, 11, 25))
        task.state = S.PENDING_APPROVAL
        task.completion_requested_on = date(2026, 11, 24)
        self.assertEqual(task.days_overdue(today=date(2026, 12, 10)), -1)

    def test_done_late(self):
        task = self.new_task(deadline=date(2026, 11, 25))
        task.state = S.DONE
        task.completed_on = date(2026, 11, 27)
        self.assertEqual(task.deadline_status(), DeadlineStatus.DONE_LATE)


class VisibilityTests(Base):
    def test_unit_sees_lead_and_coop_only(self):
        t1 = self.new_task()
        t2 = services.create_task(user=self.leader, content="x", lead_department=self.other)
        self.assertTrue(visible_tasks(self.unit).filter(pk=t1.pk).exists())
        self.assertTrue(visible_tasks(self.coop).filter(pk=t1.pk).exists())
        self.assertFalse(visible_tasks(self.unit).filter(pk=t2.pk).exists())
        self.assertEqual(visible_tasks(self.leader).count(), 2)

    def test_parent_unit_sees_child_unit_tasks(self):
        dai = Department.objects.create(code="ATTECH.01", name="Đài A", parent=self.attech, receives_tasks=True)
        t = services.create_task(user=self.leader, content="Việc của đài", lead_department=dai)
        self.assertTrue(visible_tasks(self.unit).filter(pk=t.pk).exists())  # cấp trên thấy
        self.assertFalse(perm.can_report(self.unit, t))  # nhưng không báo cáo thay
        dai_user = make_user("dai", dai, roles.UNIT)
        self.assertFalse(visible_tasks(dai_user).filter(pk=self.new_task().pk).exists())  # cấp dưới không thấy việc cấp trên

    def test_unit_without_receives_tasks_not_offered(self):
        from .forms import TaskCreateForm
        Department.objects.filter(pk=self.other.pk).update(receives_tasks=False)
        self.assertNotIn(self.other, TaskCreateForm().fields["lead_department"].queryset)


class ViewTests(Base):
    def test_list_and_detail_render(self):
        task = self.new_task()
        self.client.force_login(self.unit)
        r = self.client.get(reverse("tasks:list"))
        self.assertContains(r, task.code)
        r = self.client.get(reverse("tasks:detail", args=[task.code]))
        self.assertContains(r, "Tiếp nhận")

    def test_outsider_gets_404_on_detail(self):
        task = self.new_task()
        self.client.force_login(self.outsider)
        r = self.client.get(reverse("tasks:detail", args=[task.code]))
        self.assertEqual(r.status_code, 404)

    def test_report_via_htmx(self):
        task = self.new_task()
        self.client.force_login(self.unit)
        url = reverse("tasks:report", args=[task.code])
        r = self.client.get(url, headers={"HX-Request": "true"})
        self.assertContains(r, "Gửi báo cáo")
        r = self.client.post(url, {"result": "Đã xong phần 1", "progress": 30}, headers={"HX-Request": "true"})
        self.assertEqual(r.headers.get("HX-Refresh"), "true")
        task.refresh_from_db()
        self.assertEqual(task.latest_result, "Đã xong phần 1")

    def test_office_create_view_requires_director(self):
        self.client.force_login(self.office)
        data = {"content": "Việc thư ký nhập", "lead_department": self.attech.pk, "priority": "normal", "assign_now": "on"}
        r = self.client.post(reverse("tasks:create"), data)
        self.assertEqual(r.status_code, 200)  # thiếu lãnh đạo chỉ đạo
        r = self.client.post(reverse("tasks:create"), {**data, "director": self.leader2.pk})
        self.assertEqual(Task.objects.get(content="Việc thư ký nhập").director, self.leader2)

    def test_create_task_view(self):
        self.client.force_login(self.leader)
        r = self.client.post(reverse("tasks:create"), {
            "content": "Việc mới", "lead_department": self.attech.pk, "priority": "normal", "assign_now": "on",
        })
        task = Task.objects.get(content="Việc mới")
        self.assertRedirects(r, reverse("tasks:detail", args=[task.code]))


class ListFilterTests(Base):
    def test_leader_filters_by_department(self):
        lead = self.new_task()  # ATTECH chủ trì, BKT phối hợp
        other = services.create_task(user=self.leader, content="Khác", lead_department=self.other)
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"phong": self.bkt.pk})
        self.assertContains(r, lead.code)
        self.assertNotContains(r, other.code)
        r = self.client.get(reverse("tasks:list"))
        self.assertContains(r, other.code)

    def test_unit_has_no_department_filter(self):
        self.client.force_login(self.unit)
        r = self.client.get(reverse("tasks:list"))
        self.assertNotContains(r, 'name="phong"')

    def test_unit_department_param_is_ignored(self):
        mine = self.new_task()
        self.client.force_login(self.unit)
        r = self.client.get(reverse("tasks:list"), {"phong": self.other.pk})
        self.assertContains(r, mine.code)

    def test_filter_by_director_due_category_priority(self):
        cat = Category.objects.create(code="VB-NB", name="Văn bản nội bộ")
        today = timezone.localdate()
        a = self.new_task(category=cat, priority="urgent")
        b = services.create_task(user=self.office, director=self.leader2, content="B", lead_department=self.attech,
                                 deadline=today + timedelta(days=3))
        c = self.new_task(deadline=None)
        self.client.force_login(self.leader)
        url = reverse("tasks:list")

        def codes(**params):
            r = self.client.get(url, params)
            return {t.code for t in r.context["tasks"]}

        self.assertEqual(codes(ld=self.leader2.pk), {b.code})
        self.assertEqual(codes(han="7ngay"), {b.code})
        self.assertEqual(codes(han="khong"), {c.code})
        self.assertEqual(codes(pl=cat.pk), {a.code})
        self.assertEqual(codes(ut="urgent"), {a.code})
        self.assertEqual(codes(ld=self.leader.pk, ut="urgent"), {a.code})
        self.assertEqual(codes(han="sai"), {a.code, b.code, c.code})  # giá trị lạ thì bỏ qua

    def test_sidebar_links_keep_filters(self):
        self.new_task()
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"ut": "urgent"})
        self.assertContains(r, "?tab=overdue&amp;ut=urgent")


class BoardTests(Base):
    def test_board_columns_and_view_is_remembered(self):
        assigned = self.new_task()
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"view": "board"})
        self.assertEqual(r.context["view"], "board")
        cols = {c["state"]: {t.code for t in c["tasks"]} for c in r.context["columns"]}
        self.assertIn(assigned.code, cols[Task.State.ASSIGNED])
        r = self.client.get(reverse("tasks:list"))  # lần sau vẫn là kiểu bảng
        self.assertEqual(r.context["view"], "board")
        r = self.client.get(reverse("tasks:list"), {"tab": "draft"})  # nháp luôn là danh sách
        self.assertEqual(r.context["view"], "list")

    def test_board_done_column_only_recent_on_open_tab(self):
        old = self.new_task()
        recent = self.new_task()
        today = timezone.localdate()
        Task.objects.filter(pk=old.pk).update(state=Task.State.DONE, completed_on=today - timedelta(days=45))
        Task.objects.filter(pk=recent.pk).update(state=Task.State.DONE, completed_on=today - timedelta(days=2))
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"view": "board"})
        done = next(c for c in r.context["columns"] if c["state"] == Task.State.DONE)
        self.assertEqual({t.code for t in done["tasks"]}, {recent.code})
        r = self.client.get(reverse("tasks:list"), {"view": "board", "tab": "done"})
        done = next(c for c in r.context["columns"] if c["state"] == Task.State.DONE)
        self.assertEqual({t.code for t in done["tasks"]}, {old.code, recent.code})


class TabTests(Base):
    def test_all_tab_includes_cancelled_but_not_draft(self):
        live = self.new_task()
        cancelled = self.new_task()
        draft = self.new_task(assign_now=False)
        services.cancel_task(cancelled, self.leader, reason="Không cần nữa")
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"tab": "all", "view": "list"})
        codes = {t.code for t in r.context["tasks"]}
        self.assertEqual(codes, {live.code, cancelled.code})
        self.assertNotIn(draft.code, codes)

    def test_unknown_tab_falls_back_to_open(self):
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"tab": "khong-co"})
        self.assertEqual(r.context["tab"], "open")
        self.assertContains(r, "Chưa hoàn thành")

    def test_new_tab_shows_only_not_yet_accepted(self):
        fresh = self.new_task()
        accepted = self.new_task()
        services.accept_task(accepted, self.unit)
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"tab": "new", "view": "list"})
        self.assertEqual({t.code for t in r.context["tasks"]}, {fresh.code})
        tabs = {key: count for key, _, _, count, _ in r.context["nav"]["tabs"]}
        self.assertEqual(tabs["new"], 1)

    def test_each_state_has_its_own_sidebar_item(self):
        fresh = self.new_task()
        doing = self.new_task()
        services.accept_task(doing, self.unit)
        gone = self.new_task()
        services.cancel_task(gone, self.leader, reason="Bỏ")
        self.client.force_login(self.leader)

        def codes(tab):
            r = self.client.get(reverse("tasks:list"), {"tab": tab, "view": "list"})
            return {t.code for t in r.context["tasks"]}

        self.assertEqual(codes("new"), {fresh.code})
        self.assertEqual(codes("doing"), {doing.code})
        self.assertEqual(codes("cancelled"), {gone.code})
        r = self.client.get(reverse("tasks:list"))
        self.assertNotIn("tt", [c["key"] for c in r.context["chips"]])  # không còn chip Trạng thái


class AdvancedSearchTests(Base):
    def test_doc_number_state_and_date_ranges(self):
        today = timezone.localdate()
        a = self.new_task(doc_number="8124/TB-QLB", doc_date=date(2026, 11, 5), deadline=today + timedelta(days=5))
        b = self.new_task(doc_number="900/QĐ", doc_date=date(2026, 10, 1), deadline=today + timedelta(days=40))
        c = self.new_task()
        services.cancel_task(c, self.leader, reason="Bỏ")
        self.client.force_login(self.leader)

        def codes(**params):
            r = self.client.get(reverse("tasks:list"), {"tab": "all", "view": "list", **params})
            return {t.code for t in r.context["tasks"]}

        self.assertEqual(codes(so="8124"), {a.code})
        self.assertEqual(codes(tt="cancelled"), {c.code})
        self.assertEqual(codes(hx_den=(today + timedelta(days=7)).isoformat()), {a.code})
        self.assertEqual(codes(hx_tu=(today + timedelta(days=30)).isoformat()), {b.code})
        self.assertEqual(codes(nv_tu="2026-11-01", nv_den="2026-11-30"), {a.code})
        self.assertEqual(codes(nv_tu="khong-phai-ngay"), {a.code, b.code, c.code})

    def test_active_conditions_show_as_chips_and_prefill_panel(self):
        self.new_task(doc_number="8124/TB-QLB")
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"tab": "all", "so": "8124", "hx_tu": "2026-11-01", "hx_den": "2026-12-31"})
        self.assertContains(r, "Số VB: 8124")
        self.assertContains(r, "Hạn: 01/11/2026 – 31/12/2026")
        self.assertContains(r, 'name="so" value="8124"')
        self.assertContains(r, 'name="hx_tu" value="2026-11-01"')


class RoleUXTests(Base):
    def test_home_redirects_by_role(self):
        for user, target in (
            (self.leader, "tasks:dashboard"),
            (self.office, "tasks:dashboard"),
            (self.unit, "tasks:list"),
            (self.staff, "tasks:list"),
        ):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                r = self.client.get(reverse("tasks:home"))
                self.assertRedirects(r, reverse(target))

    def test_action_tab_matches_each_approver(self):
        t_mine = self.new_task()
        services.submit_report(t_mine, self.unit, result="Xong", progress=100, request_completion=True)
        t_other = services.create_task(user=self.office, director=self.leader2, content="Khác", lead_department=self.attech)
        services.submit_report(t_other, self.unit, result="Xong", progress=100, request_completion=True)
        t_ext = self.new_task(deadline=timezone.localdate() + timedelta(days=10))
        services.request_extension(t_ext, self.unit, new_deadline=timezone.localdate() + timedelta(days=20), reason="Lý do")

        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:list"), {"tab": "action", "view": "list"})
        self.assertEqual({t.code for t in r.context["tasks"]}, {t_mine.code, t_ext.code})
        self.assertContains(r, "Xem &amp; duyệt")

        # Văn phòng thấy việc xin gia hạn; việc chờ duyệt chỉ hiện sau 3 ngày.
        self.client.force_login(self.office)
        r = self.client.get(reverse("tasks:list"), {"tab": "action", "view": "list"})
        self.assertEqual({t.code for t in r.context["tasks"]}, {t_ext.code})

        Task.objects.filter(pk=t_other.pk).update(completion_requested_on=timezone.localdate() - timedelta(days=4))
        r = self.client.get(reverse("tasks:list"), {"tab": "action", "view": "list"})
        self.assertEqual({t.code for t in r.context["tasks"]}, {t_ext.code, t_other.code})

        # Đơn vị không có tab action (fallback về open).
        self.client.force_login(self.unit)
        r = self.client.get(reverse("tasks:list"), {"tab": "action"})
        self.assertEqual(r.context["tab"], "open")

    def test_dual_role_user_gets_my_unit_tab(self):
        cvp = make_user("cvp", self.vp, roles.OFFICE, roles.UNIT)
        vp_task = services.create_task(user=self.leader, content="Việc VP", lead_department=self.vp)
        other_task = self.new_task()  # ATTECH
        self.client.force_login(cvp)
        r = self.client.get(reverse("tasks:list"), {"tab": "my_unit", "view": "list"})
        self.assertEqual({t.code for t in r.context["tasks"]}, {vp_task.code})
        self.assertNotContains(r, other_task.code)
        self.assertContains(r, "Việc của đơn vị tôi")

    def test_unit_role_filter_badges_and_quick_accept(self):
        lead_task = self.new_task()  # ATTECH chủ trì, BKT phối hợp
        coop_task = services.create_task(
            user=self.leader, content="Phối hợp", lead_department=self.bkt, coop_departments=[self.attech],
        )
        self.client.force_login(self.unit)
        url = reverse("tasks:list")
        r = self.client.get(url, {"view": "list"})
        self.assertContains(r, "Chủ trì")
        self.assertContains(r, "Phối hợp")
        self.assertContains(r, "Tiếp nhận")

        r_lead = self.client.get(url, {"vt": "chutri", "view": "list"})
        self.assertEqual({t.code for t in r_lead.context["tasks"]}, {lead_task.code})
        r_coop = self.client.get(url, {"vt": "phoihop", "view": "list"})
        self.assertEqual({t.code for t in r_coop.context["tasks"]}, {coop_task.code})

        # Tiếp nhận nhanh từ danh sách quay lại đúng danh sách.
        r_acc = self.client.post(
            reverse("tasks:action", args=[lead_task.code, "accept"]),
            {"next": url + "?tab=new"},
        )
        self.assertRedirects(r_acc, url + "?tab=new")
        lead_task.refresh_from_db()
        self.assertEqual(lead_task.state, S.IN_PROGRESS)

    def test_header_shows_user_name(self):
        for user in (self.leader, self.unit, self.staff):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse("tasks:list")), user.display_name)


class DashboardTests(Base):
    def test_dashboard_renders_empty_and_scoped(self):
        # Trạng thái 0 nhiệm vụ không lỗi.
        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["all_total"], 0)

        t1 = self.new_task()  # ATTECH
        t2 = services.create_task(user=self.leader, content="Việc đơn vị khác", lead_department=self.other)
        r = self.client.get(reverse("tasks:dashboard"))
        self.assertEqual(r.context["all_total"], 2)
        self.assertTrue(r.context["show_dept_chart"])
        cd = r.context["chart_data"]
        attech_row = next(d for d in cd["depts"] if d["code"] == "ATTECH")
        self.assertEqual(attech_row["assigned"], 1)
        self.assertEqual(attech_row["done"], 0)
        self.assertEqual(sum(c["count"] for c in cd["categories"]), 2)
        self.assertEqual(cd["leaders"][0]["open"], 2)

        # Đơn vị chỉ thấy việc của đơn vị mình trên Tổng quan.
        self.client.force_login(self.unit)
        r = self.client.get(reverse("tasks:dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["all_total"], 1)
        self.assertNotContains(r, t2.code)
        self.assertFalse(r.context["show_dept_chart"])

    def test_dashboard_periods_and_filters(self):
        self.new_task()
        self.client.force_login(self.leader)
        url = reverse("tasks:dashboard")
        for params in ({"ky": "thang"}, {"ky": "quy"}, {"ky": "nam"}, {"phong": self.attech.pk}, {"ld": self.leader.pk}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(url, params).status_code, 200)

    def test_dashboard_milestones_and_outcome_drilldown(self):
        today = timezone.localdate()
        # Tạo việc 20 ngày, đã trôi 18 ngày (90%) với tiến độ 40% -> Mốc 90%, nguy cơ chậm.
        t_m90 = self.new_task(deadline=today + timedelta(days=2))
        Task.objects.filter(pk=t_m90.pk).update(created_at=timezone.now() - timedelta(days=18), progress=40)

        t_over = self.new_task(deadline=today - timedelta(days=5))
        t_done = self.new_task(deadline=today + timedelta(days=5))
        services.submit_report(t_done, self.unit, result="Xong", progress=100, request_completion=True)
        services.approve_task(t_done, self.leader)

        self.client.force_login(self.leader)
        r = self.client.get(reverse("tasks:dashboard"))
        self.assertEqual(r.context["milestones_total"], 1)
        self.assertEqual(r.context["milestones"][0]["level"], "90")
        self.assertTrue(r.context["milestones"][0]["at_risk"])
        self.assertEqual(r.context["overdue_total"], 1)
        self.assertEqual(r.context["ontime_pct"], 100)

        # Kiểm tra drill-down sang danh sách nhiệm vụ.
        list_url = reverse("tasks:list")
        r_moc = self.client.get(list_url, {"tab": "open", "moc": "90", "view": "list"})
        self.assertEqual({t.code for t in r_moc.context["tasks"]}, {t_m90.code})
        r_dok = self.client.get(list_url, {"tab": "all", "kt": "dok", "view": "list"})
        self.assertEqual({t.code for t in r_dok.context["tasks"]}, {t_done.code})
        r_olate = self.client.get(list_url, {"tab": "all", "kt": "olate", "view": "list"})
        self.assertEqual({t.code for t in r_olate.context["tasks"]}, {t_over.code})

