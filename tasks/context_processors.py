from django.utils.functional import SimpleLazyObject

from .navigation import build_nav, search_panel


def nav(request):
    """Menu trái và bảng tìm kiếm chỉ tính khi template dùng tới (trang đăng nhập, trang Quản trị không tốn truy vấn)."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {
        "nav": SimpleLazyObject(lambda: build_nav(request)),
        "search": SimpleLazyObject(lambda: search_panel(request)),
    }
