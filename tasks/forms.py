from django import forms

from accounts import roles
from accounts.models import Department, Employee, User

from .models import Category, Task, TaskType


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"class": "form-control"}))
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data]
        return [single(data, initial)] if data else []


DATE = forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d")


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "form-check-input")
            elif isinstance(w, forms.Select):
                w.attrs.setdefault("class", "form-select")
            else:
                w.attrs.setdefault("class", "form-control")


class LeaderChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        emp = user.employee_or_none
        return f"{user.display_name} – {emp.job_title}" if emp and emp.job_title else user.display_name


class TaskCreateForm(BootstrapMixin, forms.Form):
    director = LeaderChoiceField(
        label="Lãnh đạo chỉ đạo", required=False, queryset=User.objects.none(),
        help_text="Người duyệt hoàn thành. Lãnh đạo tự nhập thì để trống.",
    )
    content = forms.CharField(label="Nội dung công việc", widget=forms.Textarea(attrs={"rows": 5}))
    doc_number = forms.CharField(label="Số văn bản giao", required=False, max_length=100,
                                 widget=forms.TextInput(attrs={"placeholder": "VD: 8437/TB-QLB"}))
    doc_date = forms.DateField(label="Ngày văn bản", required=False, widget=DATE)
    lead_department = forms.ModelChoiceField(label="Đơn vị chủ trì", queryset=Department.objects.filter(is_active=True, receives_tasks=True))
    coop_departments = forms.ModelMultipleChoiceField(
        label="Đơn vị phối hợp", required=False,
        queryset=Department.objects.filter(is_active=True, receives_tasks=True),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
    )
    deadline = forms.DateField(label="Hạn xử lý", required=False, widget=DATE,
                               help_text="Để trống nếu là việc thường xuyên/định kỳ.")
    category = forms.ModelChoiceField(label="Phân loại", required=False, queryset=Category.objects.filter(is_active=True))
    task_type = forms.ModelChoiceField(label="Loại nhiệm vụ", required=False, queryset=TaskType.objects.filter(is_active=True))
    priority = forms.ChoiceField(label="Độ ưu tiên", choices=Task.Priority.choices, initial=Task.Priority.NORMAL)
    files = MultipleFileField(label="File văn bản đính kèm")
    assign_now = forms.BooleanField(label="Giao ngay cho đơn vị (bỏ chọn để lưu nháp)", required=False, initial=True)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["director"].queryset = (
            User.objects.filter(groups__name=roles.LEADER, is_active=True).select_related("employee").order_by("employee__full_name")
        )
        if user is not None and user.is_leader:
            self.fields["director"].initial = user.pk
        elif user is not None:
            self.fields["director"].required = True
            self.fields["director"].help_text = "Người duyệt hoàn thành."


class ReportForm(BootstrapMixin, forms.Form):
    result = forms.CharField(label="Kết quả thực hiện", widget=forms.Textarea(attrs={"rows": 6}))
    progress = forms.IntegerField(label="% hoàn thành", min_value=0, max_value=100, initial=0)
    files = MultipleFileField(label="File minh chứng")
    request_completion = forms.BooleanField(label="Đề nghị hoàn thành", required=False)

    def __init__(self, *args, allow_completion=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not allow_completion:
            del self.fields["request_completion"]


class SubtaskForm(BootstrapMixin, forms.Form):
    assignee = forms.ModelChoiceField(label="Nhân viên thực hiện", queryset=Employee.objects.none())
    content = forms.CharField(label="Nội dung việc giao", widget=forms.Textarea(attrs={"rows": 4}))
    deadline = forms.DateField(label="Hạn xử lý", required=False, widget=DATE,
                               help_text="Để trống thì lấy theo hạn của nhiệm vụ cha.")

    def __init__(self, *args, department=None, **kwargs):
        super().__init__(*args, **kwargs)
        ids = department.descendant_ids() if department else []
        self.fields["assignee"].queryset = Employee.objects.filter(department__in=ids, is_active=True).select_related("department")


class ExtensionForm(BootstrapMixin, forms.Form):
    new_deadline = forms.DateField(label="Hạn mới đề nghị", widget=DATE)
    reason = forms.CharField(label="Lý do", widget=forms.Textarea(attrs={"rows": 3}))
