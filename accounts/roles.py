"""5 vai trò của hệ thống (mục 2 tài liệu thiết kế). Mỗi vai trò là một Django Group."""

ADMIN = "Quản trị hệ thống"
LEADER = "Lãnh đạo"
OFFICE = "Văn phòng / Thư ký"
UNIT = "Đơn vị / Phòng ban"
STAFF = "Nhân viên"

ALL_ROLES = (ADMIN, LEADER, OFFICE, UNIT, STAFF)

# Tên cũ -> tên mới, đổi tự động khi migrate
RENAMED = {"Lãnh đạo / Văn phòng": LEADER}
