from django.conf import settings
from django.contrib.auth.backends import ModelBackend


class EmailLoginBackend(ModelBackend):
    """Đăng nhập bằng email công ty, gõ đủ hoặc chỉ phần trước @ (VD: hoanggiang)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username:
            username = username.strip().lower()
            domain = settings.QLCV.get("EMAIL_DOMAIN")
            if "@" not in username and domain:
                user = super().authenticate(request, username=f"{username}@{domain}", password=password, **kwargs)
                if user:
                    return user
        return super().authenticate(request, username=username, password=password, **kwargs)
