"""Danh mục dùng khi giao việc. Bản thân nhiệm vụ được quản lý trên giao diện chính (có kiểm tra quyền và nhật ký)."""

from django.contrib import admin

from .models import Category, TaskType


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active")


@admin.register(TaskType)
class TaskTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")
