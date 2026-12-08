from django.urls import path

from . import views

app_name = "tasks"

urlpatterns = [
    path("", views.home, name="home"),
    path("tong-quan/", views.dashboard, name="dashboard"),
    path("nhiem-vu/", views.task_list, name="list"),
    path("nhiem-vu/moi/", views.task_create, name="create"),
    path("gia-han/<int:pk>/<slug:decision>/", views.extension_decide, name="extension_decide"),
    path("tep/<int:pk>/", views.attachment_download, name="attachment"),
    path("nhiem-vu/<str:code>/", views.task_detail, name="detail"),
    path("nhiem-vu/<str:code>/bao-cao/", views.task_report, name="report"),
    path("nhiem-vu/<str:code>/viec-con/", views.subtask_create, name="subtask"),
    path("nhiem-vu/<str:code>/gia-han/", views.extension_request, name="extension"),
    path("nhiem-vu/<str:code>/<slug:action>/", views.task_action, name="action"),
]
