from django import forms
from django.conf import settings


def normalize_username(value):
    """Tên ngắn (VD: thanhnn) thành email công ty."""
    value = (value or "").strip().lower()
    domain = settings.QLCV.get("EMAIL_DOMAIN")
    if value and "@" not in value and domain:
        value = f"{value}@{domain}"
    return value


class ImportForm(forms.Form):
    file = forms.FileField(label="File Excel xuất từ QLNS", widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}))

    def clean_file(self):
        f = self.cleaned_data["file"]
        if not f.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Chỉ nhận file .xlsx.")
        return f
