from django.contrib import admin
from django.urls import include, path

from accounts.views import PasswordChange

admin.site.site_header = "Quản trị hệ thống"
admin.site.site_title = "QLCV"
admin.site.index_title = "Danh mục quản trị"
admin.site.enable_nav_sidebar = False  # trang chủ Quản trị đã liệt kê đủ, bỏ cột trái cho bảng rộng hơn

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/password_change/", PasswordChange.as_view(), name="password_change"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("tasks.urls")),
]
