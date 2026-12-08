# QLCV – Phần mềm Quản lý công việc

Ứng dụng web giao nhiệm vụ theo văn bản, theo dõi tiến độ và quá hạn. Thiết kế: [docs/thiet-ke-qlcv.md](docs/thiet-ke-qlcv.md).

Công nghệ: Python 3.12 · Django 5.2 · PostgreSQL 16 · HTMX · Bootstrap 5. Chạy hoàn toàn bằng Docker, không cần cài Python lên máy.

## Chạy lần đầu

```bash
cp .env.example .env            # rồi đặt QLCV_INITIAL_PASSWORD = mật khẩu ban đầu cho tài khoản mới
docker compose up -d --build    # chạy CSDL + ứng dụng, tự migrate

# Nhập cơ cấu tổ chức + nhân sự từ QLNS (chạy thử trước, xem cảnh báo dữ liệu)
docker compose exec web python manage.py import_qlns docs/danh-sach-nhan-vien-QLNS.xlsx --dry-run
docker compose exec web python manage.py import_qlns docs/danh-sach-nhan-vien-QLNS.xlsx --accounts --report docs/bao-cao-nhap-qlns.csv

docker compose exec web python manage.py createsuperuser   # tài khoản Quản trị đầu tiên
docker compose exec web python manage.py seed_demo         # danh mục + 3 nhiệm vụ mẫu (tùy chọn)
```

Mở http://localhost:8000. Đăng nhập bằng email công ty hoặc phần trước @ (VD `hoanggiang`), mật khẩu ban đầu trong `.env`. Lần đầu đăng nhập bắt buộc đổi mật khẩu.

## Cập nhật nhân sự

Xuất lại file từ QLNS rồi vào **Quản trị (nút ⚙) → Nhân viên → Nhập từ QLNS**: tải file lên, xem trước, bấm xác nhận (hoặc chạy lệnh `import_qlns … --accounts`). Việc nhập đối chiếu theo UserID QLNS nên chỉ cập nhật, không tạo trùng; người không còn trong file bị đánh dấu nghỉ việc và khóa tài khoản. Vai trò đã chỉnh tay được giữ nguyên.

Trang Quản trị là Django admin (đã chỉnh cùng tông giao diện). Cấp hoặc khóa tài khoản, chọn vai trò, đặt lại mật khẩu: **Nhân viên** → mở người cần cấp → phần *Tài khoản đăng nhập*. Bật/tắt nhận việc, đổi trưởng đơn vị: **Đơn vị**. Phân loại, loại nhiệm vụ: mục **Danh mục nhiệm vụ**.

## Lệnh thường dùng

```bash
docker compose exec web python manage.py test                  # chạy kiểm thử
docker compose exec web python manage.py makemigrations        # sau khi sửa models
docker compose logs -f web                                     # xem log
docker compose down                                            # dừng (giữ dữ liệu)
```

## Cấu trúc

| Thư mục | Nội dung |
| --- | --- |
| `config/` | Cấu hình Django |
| `accounts/` | Đơn vị (cây nhiều cấp), chức danh, nhân viên, tài khoản, 4 vai trò, đăng nhập bằng email |
| `accounts/qlns_import.py` | Nhập cơ cấu và nhân sự từ QLNS, gợi ý vai trò |
| `tasks/models.py` | Nhiệm vụ, báo cáo, gia hạn, file, nhật ký; quy tắc tính số ngày quá hạn |
| `tasks/services.py` | Toàn bộ nghiệp vụ (giao, tiếp nhận, báo cáo, duyệt, trả lại, hủy, gia hạn, việc con) |
| `tasks/permissions.py` | Ma trận quyền |
| `tasks/selectors.py` | Lọc dữ liệu theo đơn vị người dùng (cấp trên thấy cấp dưới) |
| `tasks/views.py`, `templates/` | Giao diện |

Quy ước: mọi thay đổi trạng thái đi qua `tasks/services.py`, không viết trong view — để nghiệp vụ tách khỏi giao diện và mang sang Odoo được về sau (mục 7 thiết kế). Bảng dữ liệu đặt theo khái niệm Odoo: Department ~ hr.department, JobPosition ~ hr.job, Employee ~ hr.employee, User ~ res.users.

## Lưu ý

- `docs/*.xlsx` và báo cáo nhập chứa dữ liệu cá nhân, đã loại khỏi git.
- `docker-compose.yml` hiện là môi trường phát triển (`runserver`). Bản chạy thật (gunicorn, nginx, HTTPS, cron, sao lưu) làm ở Giai đoạn 2.
- Bootstrap và HTMX đang tải từ CDN. Nếu server nội bộ không ra được Internet, cần đóng gói sẵn vào `static/` khi triển khai.
