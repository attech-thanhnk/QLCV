"""Tạo danh mục và vài nhiệm vụ mẫu trên cơ cấu thật (chạy sau import_qlns).

Chạy: python manage.py seed_demo
Danh mục (phân loại, loại nhiệm vụ) được giữ lại khi dùng thật; nhiệm vụ mẫu thì xóa trước khi triển khai.
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts import roles
from accounts.models import Department, User
from tasks import services
from tasks.models import Category, Task, TaskType

CATEGORIES = [
    ("KL-GB", "Kết luận giao ban"),
    ("CĐ-TT", "Chỉ đạo trực tiếp của Ban Giám đốc"),
    ("VB-NB", "Văn bản, thông báo nội bộ"),
    ("VB-TCT", "Triển khai văn bản Tổng công ty"),
]
TASK_TYPES = ["Có thời hạn", "Thường xuyên/Định kỳ"]

# (mã đơn vị chủ trì, nội dung, số VB, ngày VB, hạn, kết quả, %)
SAMPLE_TASKS = [
    ("NCPT",
     "Hoàn thiện lại kế hoạch chi tiết triển khai ứng dụng quản trị doanh nghiệp tích hợp (ERP), "
     "cụ thể hóa tiến độ cho từng ban, đơn vị.",
     "8437/TB-QLB", date(2026, 11, 19), date(2026, 11, 25),
     "Đã lập kế hoạch triển khai chi tiết và trình bày trong cuộc họp với các ban ngày 26/11. "
     "Đang hoàn thiện lại theo ý kiến của các ban.", 80),
    ("TTBHC",
     "Báo cáo Cục HKVN kết quả bay hiệu chuẩn trang thiết bị dẫn đường, bay đánh giá phương thức bay "
     "phục vụ ban hành chính thức phương thức bay HKDĐ cho sân bay Cà Mau.",
     "8227/TB-QLB", date(2026, 11, 10), None,
     "Ngày 26/11/2026 khảo sát tại CHK Cà Mau, từ ngày 27/11/2026 bắt đầu bay kiểm tra, hiệu chuẩn.", 30),
    ("BQLDA",
     "Dự án Đài DVOR/DME tại Cảng HKQT Đà Nẵng:\n"
     "(1) Khẩn trương thực hiện các thủ tục để di dời Đài DVOR/DME, bảo đảm bàn giao mặt bằng thi công cải tạo đường CHC, đường lăn.\n"
     "(2) Rà soát các nội dung công việc cần thực hiện, báo cáo khó khăn vướng mắc để Ban Giám đốc xem xét, chỉ đạo.",
     "8124/TB-QLB", date(2026, 11, 5), date(2026, 12, 15),
     "Đã tổ chức lựa chọn nhà thầu giai đoạn chuẩn bị dự án; nhà thầu tư vấn đang triển khai công việc.", 40),
]


class Command(BaseCommand):
    help = "Tạo danh mục và nhiệm vụ mẫu trên cơ cấu đã nhập từ QLNS."

    @transaction.atomic
    def handle(self, *args, **options):
        for code, name in CATEGORIES:
            Category.objects.get_or_create(code=code, defaults={"name": name})
        for name in TASK_TYPES:
            TaskType.objects.get_or_create(name=name)
        self.stdout.write("Đã có danh mục phân loại và loại nhiệm vụ.")

        if Task.objects.exists():
            self.stdout.write(self.style.WARNING("Đã có nhiệm vụ, không tạo nhiệm vụ mẫu."))
            return

        # Luồng thật: Thư ký nhập thay, chọn Phó Giám đốc làm lãnh đạo chỉ đạo.
        leaders = User.objects.filter(groups__name=roles.LEADER, is_active=True)
        director = leaders.filter(employee__job_title__istartswith="Phó Giám đốc").first() or leaders.first()
        giver = User.objects.filter(groups__name=roles.OFFICE, is_active=True).first() or director
        if director is None:
            raise CommandError("Chưa có tài khoản Lãnh đạo. Chạy import_qlns --accounts trước.")

        category = Category.objects.get(code="VB-TCT")
        for dept_code, content, doc_no, doc_date, deadline, result, progress in SAMPLE_TASKS:
            dept = Department.objects.filter(code=dept_code).first()
            if dept is None:
                self.stdout.write(self.style.WARNING(f"  Bỏ qua: không có đơn vị {dept_code}"))
                continue
            task = services.create_task(
                user=giver, director=director, content=content, lead_department=dept, deadline=deadline,
                doc_number=doc_no, doc_date=doc_date, category=category,
            )
            reporter = User.objects.filter(groups__name=roles.UNIT, employee__department=dept, is_active=True).first()
            if reporter:
                services.submit_report(task, reporter, result=result, progress=progress)
            self.stdout.write(f"  + {task.code} → {dept.name}")
        self.stdout.write(self.style.SUCCESS(
            f"Đã tạo nhiệm vụ mẫu. Người nhập: {giver.display_name}; lãnh đạo chỉ đạo: {director.display_name}."
        ))
