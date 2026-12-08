"""Nhập cơ cấu tổ chức và nhân sự từ file Excel QLNS.

Ví dụ:
  python manage.py import_qlns docs/danh-sach-nhan-vien-QLNS.xlsx --dry-run
  python manage.py import_qlns docs/danh-sach-nhan-vien-QLNS.xlsx --accounts --report bao-cao-nhap.csv

Mật khẩu ban đầu cho tài khoản mới lấy từ --initial-password hoặc biến môi trường QLCV_INITIAL_PASSWORD.
Người dùng phải đổi mật khẩu ở lần đăng nhập đầu.
"""

import csv
import os

from django.core.management.base import BaseCommand, CommandError

from accounts.qlns_import import import_qlns


class Command(BaseCommand):
    help = "Nhập cơ cấu tổ chức và nhân sự từ file Excel xuất từ QLNS."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Đường dẫn file .xlsx")
        parser.add_argument("--dry-run", action="store_true", help="Chạy thử, không lưu gì")
        parser.add_argument("--accounts", action="store_true", help="Tạo tài khoản cho người có vai trò gợi ý")
        parser.add_argument("--initial-password", default=None, help="Mật khẩu ban đầu cho tài khoản mới")
        parser.add_argument("--report", default=None, help="Ghi danh sách tài khoản và cảnh báo ra file .csv")

    def handle(self, path, dry_run, accounts, initial_password, report, **options):
        password = initial_password or os.environ.get("QLCV_INITIAL_PASSWORD")
        if accounts and not password:
            raise CommandError("Cần --initial-password hoặc biến môi trường QLCV_INITIAL_PASSWORD để tạo tài khoản.")
        try:
            res = import_qlns(path, create_accounts=accounts, initial_password=password, dry_run=dry_run)
        except (FileNotFoundError, ValueError) as exc:
            raise CommandError(str(exc))

        w = self.stdout.write
        w(self.style.MIGRATE_HEADING("CHẠY THỬ – không lưu gì" if dry_run else "ĐÃ NHẬP"))
        w(f"  Số dòng nhân sự:        {res.rows}")
        w(f"  Đơn vị cấp 1 tạo mới:   {res.departments_created}")
        w(f"  Tổ/đội/đài tạo mới / ngừng hoạt động: {res.teams_created} / {res.teams_deactivated}")
        w(f"  Chức danh tạo mới:      {res.jobs_created}")
        w(f"  Nhân viên mới / cập nhật / nghỉ việc: {res.employees_created} / {res.employees_updated} / {res.employees_deactivated}")
        plan_counts = {}
        for *_, status in res.account_plan:
            plan_counts[status] = plan_counts.get(status, 0) + 1
        w(f"  Tài khoản theo vai trò gợi ý: {len(res.account_plan)} người " + str(plan_counts))
        w(self.style.WARNING(f"  Cảnh báo dữ liệu: {len(res.warnings)}"))
        for msg in res.warnings:
            w(f"    - {msg}")

        if report:
            with open(report, "w", newline="", encoding="utf-8-sig") as f:
                out = csv.writer(f)
                out.writerow(["Họ tên", "Đơn vị", "Chức danh", "Vai trò gợi ý", "Tài khoản"])
                out.writerows(res.account_plan)
                out.writerow([])
                out.writerow(["Cảnh báo dữ liệu"])
                out.writerows([m] for m in res.warnings)
            w(self.style.SUCCESS(f"  Đã ghi báo cáo: {report}"))
