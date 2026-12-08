from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.models import Department, Employee


class Category(models.Model):
    """Phân loại nhiệm vụ: VB-BĐH, Kết luận giao ban…"""

    code = models.CharField("Mã", max_length=30, unique=True)
    name = models.CharField("Tên", max_length=255)
    is_active = models.BooleanField("Đang dùng", default=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "Phân loại"
        verbose_name_plural = "Phân loại"

    def __str__(self):
        return self.code


class TaskType(models.Model):
    """Loại nhiệm vụ: Có thời hạn, Thường xuyên/Định kỳ…"""

    name = models.CharField("Tên", max_length=255, unique=True)
    is_active = models.BooleanField("Đang dùng", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Loại nhiệm vụ"
        verbose_name_plural = "Loại nhiệm vụ"

    def __str__(self):
        return self.name


class DeadlineStatus(models.TextChoices):
    """Tình trạng tiến độ, tính tự động (mục 5)."""

    NO_DEADLINE = "no_deadline", "Thường xuyên/Định kỳ"
    ON_TRACK = "on_track", "Trong hạn"
    DUE_SOON = "due_soon", "Sắp đến hạn"
    OVERDUE = "overdue", "Quá hạn"
    DONE_ON_TIME = "done_on_time", "Hoàn thành đúng hạn"
    DONE_LATE = "done_late", "Hoàn thành quá hạn"


class Task(models.Model):
    """Nhiệm vụ. Việc con (giao xuống nhân viên) dùng chung bảng, có `parent`."""

    class State(models.TextChoices):
        DRAFT = "draft", "Nháp"
        ASSIGNED = "assigned", "Mới giao"
        IN_PROGRESS = "in_progress", "Đang thực hiện"
        PENDING_APPROVAL = "pending_approval", "Chờ duyệt HT"
        DONE = "done", "Đã duyệt HT"
        CANCELLED = "cancelled", "Đã hủy"

    class Priority(models.TextChoices):
        NORMAL = "normal", "Bình thường"
        HIGH = "high", "Cao"
        URGENT = "urgent", "Khẩn"

    OPEN_STATES = (State.ASSIGNED, State.IN_PROGRESS, State.PENDING_APPROVAL)
    CLOSED_STATES = (State.DONE, State.CANCELLED)

    code = models.CharField("Mã CV", max_length=40, unique=True, editable=False)
    content = models.TextField("Nội dung công việc")
    doc_number = models.CharField("Số văn bản giao", max_length=100, blank=True)
    doc_date = models.DateField("Ngày văn bản", null=True, blank=True)
    assigner = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Người nhập", on_delete=models.PROTECT, related_name="assigned_tasks")
    director = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Lãnh đạo chỉ đạo", null=True, blank=True, on_delete=models.PROTECT,
        related_name="directed_tasks", help_text="Thành viên BGĐ phụ trách, là người duyệt hoàn thành. Trống với việc con.",
    )
    last_reported_at = models.DateTimeField("Báo cáo gần nhất", null=True, blank=True)
    lead_department = models.ForeignKey(Department, verbose_name="Đơn vị chủ trì", on_delete=models.PROTECT, related_name="lead_tasks")
    coop_departments = models.ManyToManyField(Department, verbose_name="Đơn vị phối hợp", blank=True, related_name="coop_tasks")
    category = models.ForeignKey(Category, verbose_name="Phân loại", null=True, blank=True, on_delete=models.PROTECT)
    task_type = models.ForeignKey(TaskType, verbose_name="Loại nhiệm vụ", null=True, blank=True, on_delete=models.PROTECT)
    priority = models.CharField("Độ ưu tiên", max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    deadline = models.DateField("Hạn xử lý", null=True, blank=True, help_text="Để trống nếu là việc thường xuyên/định kỳ")
    original_deadline = models.DateField("Hạn gốc", null=True, blank=True, editable=False)
    state = models.CharField("Trạng thái", max_length=20, choices=State.choices, default=State.DRAFT, db_index=True)
    progress = models.PositiveSmallIntegerField("% hoàn thành", default=0)
    latest_result = models.TextField("Kết quả thực hiện", blank=True)
    completion_requested_on = models.DateField("Ngày đề nghị hoàn thành", null=True, blank=True)
    completed_on = models.DateField("Ngày hoàn thành", null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Người duyệt", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField("Thời điểm duyệt", null=True, blank=True)
    return_reason = models.TextField("Lý do trả lại / hủy", blank=True)
    parent = models.ForeignKey("self", verbose_name="Nhiệm vụ cha", null=True, blank=True, on_delete=models.CASCADE, related_name="subtasks")
    assignee = models.ForeignKey(Employee, verbose_name="Nhân viên thực hiện", null=True, blank=True, on_delete=models.PROTECT, related_name="tasks")
    created_at = models.DateTimeField("Tạo lúc", auto_now_add=True)
    updated_at = models.DateTimeField("Cập nhật lúc", auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Nhiệm vụ"
        verbose_name_plural = "Nhiệm vụ"
        indexes = [models.Index(fields=["state", "deadline"])]

    def __str__(self):
        return self.code

    @property
    def is_subtask(self):
        return self.parent_id is not None

    @property
    def is_open(self):
        return self.state in self.OPEN_STATES

    def _end_date(self, today):
        """Ngày dùng để so với hạn: đơn vị không bị tính trễ khi đang chờ lãnh đạo duyệt."""
        if self.state == self.State.DONE:
            return self.completed_on or today
        if self.state == self.State.PENDING_APPROVAL and self.completion_requested_on:
            return self.completion_requested_on
        return today

    def days_overdue(self, today=None):
        """Số ngày lịch so với hạn: dương = quá hạn, âm = còn lại. None nếu không áp dụng."""
        if not self.deadline or self.state in (self.State.DRAFT, self.State.CANCELLED):
            return None
        today = today or timezone.localdate()
        return (self._end_date(today) - self.deadline).days

    def deadline_status(self, today=None):
        if self.state in (self.State.DRAFT, self.State.CANCELLED):
            return None
        if not self.deadline:
            return DeadlineStatus.NO_DEADLINE
        days = self.days_overdue(today)
        if self.state == self.State.DONE:
            return DeadlineStatus.DONE_LATE if days > 0 else DeadlineStatus.DONE_ON_TIME
        if days > 0:
            return DeadlineStatus.OVERDUE
        if days >= -settings.QLCV["DUE_SOON_DAYS"]:
            return DeadlineStatus.DUE_SOON
        return DeadlineStatus.ON_TRACK


class TaskReport(models.Model):
    """Một lần báo cáo tiến độ."""

    task = models.ForeignKey(Task, verbose_name="Nhiệm vụ", on_delete=models.CASCADE, related_name="reports")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Người báo cáo", on_delete=models.PROTECT, related_name="+")
    department = models.ForeignKey(Department, verbose_name="Đơn vị", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    result = models.TextField("Kết quả thực hiện")
    progress = models.PositiveSmallIntegerField("% hoàn thành", default=0)
    request_completion = models.BooleanField("Đề nghị hoàn thành", default=False)
    created_at = models.DateTimeField("Thời điểm", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Báo cáo tiến độ"
        verbose_name_plural = "Báo cáo tiến độ"


class TaskExtension(models.Model):
    """Một lần xin gia hạn."""

    class State(models.TextChoices):
        PENDING = "pending", "Chờ duyệt"
        APPROVED = "approved", "Đã duyệt"
        REJECTED = "rejected", "Từ chối"

    task = models.ForeignKey(Task, verbose_name="Nhiệm vụ", on_delete=models.CASCADE, related_name="extensions")
    old_deadline = models.DateField("Hạn cũ")
    new_deadline = models.DateField("Hạn mới đề nghị")
    reason = models.TextField("Lý do")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Người đề nghị", on_delete=models.PROTECT, related_name="+")
    state = models.CharField("Trạng thái", max_length=10, choices=State.choices, default=State.PENDING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="Người duyệt", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField("Thời điểm duyệt", null=True, blank=True)
    created_at = models.DateTimeField("Thời điểm đề nghị", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Gia hạn"
        verbose_name_plural = "Gia hạn"


class Attachment(models.Model):
    """File đính kèm của nhiệm vụ hoặc của một lần báo cáo. Tương ứng ir.attachment."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="attachments")
    report = models.ForeignKey(TaskReport, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="attachments/%Y/%m/")
    name = models.CharField("Tên file", max_length=255)
    size = models.PositiveIntegerField("Dung lượng (byte)", default=0)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "File đính kèm"
        verbose_name_plural = "File đính kèm"

    def __str__(self):
        return self.name


class AuditLog(models.Model):
    """Nhật ký thay đổi của nhiệm vụ. Tương ứng mail.tracking.value."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="logs")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField("Hành động", max_length=100)
    field = models.CharField("Trường", max_length=100, blank=True)
    old_value = models.TextField("Giá trị cũ", blank=True)
    new_value = models.TextField("Giá trị mới", blank=True)
    note = models.TextField("Ghi chú", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Nhật ký thay đổi"
        verbose_name_plural = "Nhật ký thay đổi"
