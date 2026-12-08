from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """Tài khoản mới phải đổi mật khẩu trước khi dùng (mục 2.2)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated and user.must_change_password:
            allowed = (reverse("password_change"), reverse("password_change_done"), reverse("logout"))
            if not request.path.startswith(allowed) and not request.path.startswith("/static/"):
                return redirect("password_change")
        return self.get_response(request)
