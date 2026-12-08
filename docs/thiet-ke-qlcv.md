# Thiết kế phần mềm Quản lý công việc (QLCV)

Phiên bản 0.3 · 01/12/2026 · Bản nháp để duyệt

> Thay đổi so với 0.2: thêm cơ cấu tổ chức và cách nhập nhân sự từ QLNS (mục 2.1–2.3), chức danh, phạm vi triển khai giai đoạn đầu chỉ đến cấp phòng ban/trung tâm.
> Thay đổi so với 0.1: QLCV là ứng dụng web độc lập, không xây trên Odoo. Odoo sẽ dùng khi công ty xây dựng ERP sau này; mục 7 mô tả cách QLCV được chuẩn bị sẵn cho việc đó.

---

## 1. Mục tiêu và phạm vi

QLCV là một ứng dụng web độc lập, chạy trên server nội bộ. Hệ thống giúp lãnh đạo giao nhiệm vụ theo văn bản, các đơn vị cập nhật tiến độ, và mọi cấp theo dõi việc quá hạn trên cùng một chỗ. Khi công ty xây dựng ERP trên Odoo sau này, QLCV có thể kết nối hoặc chuyển vào Odoo mà không phải làm lại từ đầu (mục 7).

**Bài toán hiện tại.** Nhiệm vụ được giao qua văn bản (VB-BĐH, thông báo kết luận…), rồi theo dõi bằng Excel hoặc email. Khó biết việc nào sắp đến hạn hay đã quá hạn, ai đang xử lý, và kết quả mới nhất là gì. Cuối kỳ, việc tổng hợp báo cáo mất nhiều công.

**Mục tiêu**

- Mỗi nhiệm vụ có một mã duy nhất (VD: ATTECH-017), gắn với văn bản giao, hạn xử lý, đơn vị chủ trì và đơn vị phối hợp.
- Đơn vị cập nhật kết quả thực hiện ngay trên dòng nhiệm vụ. Hệ thống giữ lại toàn bộ lịch sử các lần báo cáo.
- Hệ thống tự tính số ngày còn lại hoặc số ngày quá hạn, và cảnh báo trước khi đến hạn.
- Lãnh đạo xem dashboard tổng hợp và trích xuất báo cáo Excel theo bộ lọc đa năng chỉ với một thao tác.

**Giai đoạn 1 gồm:** giao việc, giao tiếp việc xuống nhân viên, báo cáo tiến độ, duyệt hoàn thành, kho lưu trữ, file đính kèm, thông báo, dashboard và xuất Excel.

**Phạm vi nguồn việc:** chỉ việc nội bộ ATTECH — Ban Giám đốc giao cho các phòng ban/trung tâm (chỉ đạo trực tiếp, kết luận giao ban, văn bản nội bộ). Việc Tổng công ty giao cho ATTECH vẫn theo dõi trên cổng VATM như hiện nay; khi BGĐ giao tiếp một việc của TCT xuống đơn vị thì nhập thành việc nội bộ, ghi số văn bản TCT để đối chiếu.

**Ngoài phạm vi giai đoạn 1:** đồng bộ với cổng VATM của Tổng công ty, quản lý văn bản đến/đi đầy đủ (chỉ lưu số và ngày văn bản giao), ký số, ứng dụng di động riêng (bản web vẫn dùng được trên điện thoại), chấm công và đánh giá KPI, đồng bộ với Odoo (làm khi có ERP).

---

## 2. Vai trò người dùng và phân quyền

Hệ thống có 5 vai trò, mỗi người dùng gắn với một đơn vị. Quyền nhìn thấy dữ liệu đi theo đơn vị: mỗi đơn vị chỉ thấy nhiệm vụ mình chủ trì hoặc phối hợp (và của đơn vị cấp dưới), còn Lãnh đạo và Văn phòng thấy toàn bộ. Một người có thể giữ nhiều vai trò, ví dụ Chánh Văn phòng vừa là Văn phòng/Thư ký vừa là Đơn vị.

Mỗi nhiệm vụ tách hai người: **người nhập** (thường là Thư ký/Văn phòng, nhập thay) và **lãnh đạo chỉ đạo** (thành viên Ban Giám đốc phụ trách việc đó, là người duyệt hoàn thành). Lãnh đạo tự nhập thì hai người là một.

| Vai trò | Ai giữ | Phạm vi dữ liệu |
| --- | --- | --- |
| Quản trị hệ thống | Phòng CNTT | Toàn bộ, kể cả cấu hình |
| Lãnh đạo | Ban Giám đốc | Toàn bộ nhiệm vụ |
| Văn phòng / Thư ký | Chánh Văn phòng, Thư ký Ban điều hành | Toàn bộ nhiệm vụ |
| Đơn vị / Phòng ban | Trưởng, phó đơn vị và văn thư đơn vị | Nhiệm vụ đơn vị mình (và cấp dưới) chủ trì hoặc phối hợp |
| Nhân viên | Chuyên viên | Việc được giao cho cá nhân mình |

**Ma trận quyền** (✓ = được phép, — = không được phép)

| Chức năng | Quản trị | Lãnh đạo | VP / Thư ký | Đơn vị | Nhân viên |
| --- | --- | --- | --- | --- | --- |
| Quản lý tài khoản, đơn vị, danh mục | ✓ | — | — | — | — |
| Nhập và giao nhiệm vụ cho đơn vị | ✓ | ✓ (tự là lãnh đạo chỉ đạo) | ✓ (chọn lãnh đạo chỉ đạo) | — | — |
| Sửa, hủy nhiệm vụ; duyệt gia hạn | ✓ | ✓ | ✓ | — | — |
| Tiếp nhận nhiệm vụ, phân công nhân viên | — | — | — | ✓ | — |
| Cập nhật kết quả, báo cáo tiến độ | — | — | — | ✓ | ✓ (việc của mình) |
| Đề nghị hoàn thành | — | — | — | ✓ | — |
| Duyệt hoàn thành hoặc trả lại | ✓ | ✓ việc mình chỉ đạo | ✓ khi lãnh đạo chưa duyệt sau 3 ngày | — | — |
| Xem dashboard, xuất Excel | ✓ | ✓ toàn bộ | ✓ toàn bộ | ✓ đơn vị mình | ✓ việc của mình |
| Xem kho lưu trữ | ✓ | ✓ | ✓ | ✓ đơn vị mình | — |

### 2.1 Cơ cấu tổ chức

Cơ cấu lấy từ danh sách nhân sự QLNS (431 người, 01/12/2026) và tổ chức giống Odoo: công ty là gốc, bên dưới là cây đơn vị không giới hạn cấp. Hiện có 2 cấp.

| Cấp | Lấy từ cột | Số lượng | Nhận việc ở giai đoạn đầu |
| --- | --- | --- | --- |
| 1 · Phòng ban / Trung tâm / Xí nghiệp / Chi nhánh | Bộ phận | 13 | Có, trừ Ban Giám đốc (là nơi giao việc) |
| 2 · Tổ / Đội / Đài / Trạm / Xưởng | Tổ/nhóm | 59 | Chưa. Đã có sẵn trong hệ thống, bật lên khi cần |

- Các nhóm "Lãnh đạo phòng…", "Lãnh đạo Trung tâm", "Giám đốc/Quản lý" và "Chưa thuộc tổ nhóm nào" **không tạo thành tổ**. Người trong các nhóm này thuộc thẳng đơn vị cấp 1, giống cách Odoo đặt trưởng phòng ở chính phòng đó. Tổ có tên trùng tên phòng (VD: Phòng TCCB-LĐ chỉ có một tổ "Tổ chức cán bộ - lao động") cũng được coi là chính phòng đó.
- Mỗi đơn vị có cờ **Nhận việc**. Chỉ đơn vị bật cờ này mới xuất hiện trong ô "Đơn vị chủ trì" khi giao việc. Muốn cho tổ/đài nhận việc thì chỉ cần bật cờ.
- **Cấp trên thấy việc của cấp dưới.** Tài khoản Đơn vị của một trung tâm thấy cả việc giao cho các đài/đội trực thuộc, khi các đài/đội này được bật nhận việc.
- Mã đơn vị (dùng làm tiền tố mã CV) đề xuất như sau; Quản trị sửa được:

| Bộ phận | Mã |
| --- | --- |
| 01. Ban Giám đốc - Quản lý | BGD |
| 02. Phòng Tổ chức cán bộ - Lao động | TCCB |
| 03. Văn phòng | VP |
| 04. Phòng Kế hoạch - Kinh doanh | KHKD |
| 05. Phòng Tài chính - Kế toán | TCKT |
| 06. Phòng Kỹ thuật - An toàn - Chất lượng | KTCL |
| 07. Phòng Nghiên cứu - Phát triển | NCPT |
| 08. Ban Quản lý dự án Đầu tư và Xây dựng chuyên ngành | BQLDA |
| 09. Trung tâm Bảo đảm kỹ thuật | TTBDKT |
| 10. Xí nghiệp Chế tạo thiết bị hàng không | XNCT |
| 11. Trung tâm Huấn luyện CNS | TTHL |
| 12. Trung tâm Bay kiểm tra hiệu chuẩn | TTBHC |
| 13. Chi nhánh tại TPHCM | CNHCM |

Đơn vị cấp 2 được cấp mã tự động theo dạng `TTBDKT.01`, `TTBDKT.02`…

### 2.2 Chức danh và tài khoản

- **Chức danh** có hai phần, giống Odoo: danh mục chức danh chuẩn (`hr.job`) để lọc và thống kê, và chức danh hiển thị (`job_title`) giữ nguyên chữ như trong QLNS. Khi nhập, các chức danh chỉ khác cách viết được gộp chung một mục danh mục (VD: "(Đài/trạm)" và "(Đài/Trạm)"). Nhờ vậy 123 cách viết còn 117 mục; Quản trị gộp tiếp được.
- **Chức danh không tự cấp quyền.** Quyền là vai trò gán trên tài khoản, giống nhóm quyền của Odoo. Khi nhập, hệ thống chỉ *gợi ý* vai trò theo quy tắc bên dưới; Quản trị xem lại và sửa.
- **Tên đăng nhập = email công ty** (giống Odoo). Người dùng gõ được phần trước @, VD `hoanggiang`. Đăng nhập lần đầu bắt buộc đổi mật khẩu.

**Phạm vi tài khoản giai đoạn đầu** (37 người theo quy tắc dưới đây; 394 người còn lại đã có hồ sơ nhưng chưa có tài khoản):

| Ai | Nhận biết từ dữ liệu QLNS | Vai trò gợi ý |
| --- | --- | --- |
| Ban Giám đốc | Cột BGĐ = x | Lãnh đạo |
| Chánh Văn phòng, Thư ký Ban điều hành | Chức danh | Văn phòng / Thư ký (nhập việc thay BGĐ) |
| Trưởng, phó các phòng ban / trung tâm | Cột Trưởng bộ phận = x, hoặc thuộc thẳng đơn vị cấp 1 và chức danh bắt đầu bằng Trưởng, Phó, Giám đốc, Chánh, Kế toán trưởng | Đơn vị / Phòng ban |
| Văn thư hoặc đầu mối của đơn vị | Không suy ra được từ dữ liệu | Quản trị thêm tay |

### 2.3 Nhập và cập nhật nhân sự từ QLNS

- Nhập bằng file Excel xuất từ QLNS, đúng mẫu `danh-sach-nhan-vien-QLNS.xlsx`. **Nhập lại bao nhiêu lần cũng được**: hệ thống đối chiếu theo **UserID QLNS** nên chỉ cập nhật, không tạo trùng. Người không còn trong file thì được đánh dấu nghỉ việc, không bị xóa.
- Các thông tin nhập: mã NV, họ tên, đơn vị, chức danh, loại nhân viên, email, người quản lý trực tiếp, cờ trưởng bộ phận. **Không nhập** ngày sinh, giới tính, số di động, vì giao việc không cần.
- Người quản lý trong file ghi bằng họ tên. Nếu trùng tên, hệ thống ưu tiên người cùng đơn vị; nếu vẫn không xác định được thì để trống và báo lại.
- Mỗi lần nhập in ra báo cáo các lỗi dữ liệu. Lần nhập đầu ngày 01/12/2026 phát hiện: 4 người thiếu mã NV, 1 email trùng (người này chưa được tạo tài khoản), 1 email sai đuôi, 7 họ tên trùng nhau, Trung tâm Bảo đảm kỹ thuật chưa có trưởng trung tâm. Người quản lý trùng tên đều xác định được nhờ ưu tiên người cùng đơn vị.
- Sau này nếu QLNS có API hoặc xuất file định kỳ, lệnh nhập được chạy tự động mỗi đêm.

### 2.4 Mở rộng về sau

Mở rộng chỉ là bật thêm, không phải sửa cấu trúc hay chuyển dữ liệu:

1. Cho tổ/đội/đài nhận việc: bật cờ **Nhận việc** của đơn vị cấp 2.
2. Cho nhân viên dùng: cấp tài khoản vai trò Nhân viên cho các hồ sơ đã có, làm hàng loạt bằng lệnh nhập.
3. Có thêm cấp tổ chức: thêm đơn vị con, cây đơn vị không giới hạn cấp.

---

## 3. Quy trình nghiệp vụ

Một nhiệm vụ đi qua 5 trạng thái chính. Chỉ lãnh đạo mới đóng được nhiệm vụ: đơn vị đề nghị hoàn thành, lãnh đạo duyệt hoặc trả lại.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Nhap: Lãnh đạo/VP tạo
    Nhap: Nháp
    Moi: Mới giao
    DangTH: Đang thực hiện
    ChoDuyet: Chờ duyệt HT
    HoanThanh: Đã duyệt HT
    Huy: Đã hủy
    LuuTru: Kho lưu trữ

    Nhap --> Moi: Giao cho đơn vị
    Moi --> DangTH: Đơn vị tiếp nhận
    DangTH --> DangTH: Báo cáo tiến độ / Gia hạn
    DangTH --> ChoDuyet: Đơn vị đề nghị hoàn thành
    ChoDuyet --> DangTH: Lãnh đạo trả lại (kèm lý do)
    ChoDuyet --> HoanThanh: Lãnh đạo duyệt
    Moi --> Huy: Lãnh đạo hủy
    DangTH --> Huy: Lãnh đạo hủy
    HoanThanh --> LuuTru
    Huy --> LuuTru
```

**Các bước**

1. **Giao việc** — Lãnh đạo tự nhập, hoặc Thư ký/Văn phòng nhập thay và chọn **lãnh đạo chỉ đạo**: nội dung, số/ngày văn bản giao (đính kèm file), hạn xử lý (để trống nếu là việc thường xuyên/định kỳ), đơn vị chủ trì, đơn vị phối hợp, phân loại. Hệ thống cấp mã CV và gửi thông báo cho đơn vị.
2. **Tiếp nhận** — Đơn vị chủ trì bấm Tiếp nhận; trạng thái chuyển sang *Đang thực hiện*. Đơn vị phối hợp được xem và báo cáo phần việc của mình nhưng không đề nghị hoàn thành.
3. **Giao tiếp xuống nhân viên** (không bắt buộc) — Đơn vị tạo việc con cho từng nhân viên, hạn không muộn hơn hạn của nhiệm vụ cha. Nhân viên báo cáo trên việc con; đơn vị tổng hợp lên nhiệm vụ cha.
4. **Báo cáo tiến độ** — Bấm nút *Báo cáo* trên dòng nhiệm vụ, nhập kết quả, % hoàn thành, file minh chứng. Cột *Kết quả thực hiện* luôn hiện lần báo cáo mới nhất; các lần trước nằm trong lịch sử.
5. **Gia hạn** — Đơn vị xin gia hạn kèm lý do; lãnh đạo duyệt. Hạn gốc được lưu lại.
6. **Đề nghị hoàn thành** — Đơn vị tích *Đề nghị hoàn thành* khi báo cáo; trạng thái chuyển sang *Chờ duyệt HT*.
7. **Duyệt** — Lãnh đạo chỉ đạo duyệt (chuyển sang *Đã duyệt HT*) hoặc trả lại kèm lý do (quay về *Đang thực hiện*). Sau 3 ngày lãnh đạo chưa duyệt thì Văn phòng/Thư ký được duyệt thay.
8. **Lưu trữ** — Nhiệm vụ đã duyệt hoặc đã hủy chuyển vào Kho lưu trữ, chỉ đọc.

**Tự động hằng ngày (7:00 sáng, Giai đoạn 2)**: gửi nhắc việc còn ≤ 3 ngày và việc vừa quá hạn; gửi email tổng hợp cho trưởng đơn vị lúc 7:30.

---

## 4. Chức năng và màn hình

Giai đoạn 1 có 8 màn hình. Ba màn hình đầu giữ đúng cách làm việc của cổng VATM hiện có: bảng nhiệm vụ, nút Báo cáo trên từng dòng, và bộ lọc trích xuất. Các màn hình còn lại là phần mở rộng.

| # | Màn hình | Ai dùng | Nội dung chính |
| --- | --- | --- | --- |
| 1 | Danh sách nhiệm vụ | Tất cả | Bảng gồm các cột TT, Mã CV, Nội dung, Văn bản giao, Hạn xử lý, Phân loại, Trạng thái, Số ngày, Kết quả thực hiện. Màu: đỏ khi quá hạn, vàng khi còn ≤ 3 ngày. Lọc nhanh, tìm kiếm, và các tab Nhiệm vụ mới, Đang thực hiện, Quá hạn, Chờ duyệt, Đã duyệt HT. |
| 2 | Chi tiết nhiệm vụ | Tất cả | Thông tin giao việc, file văn bản đính kèm, đơn vị chủ trì và phối hợp, danh sách việc con giao cho nhân viên, dòng thời gian các lần báo cáo, trao đổi và bình luận. |
| 3 | Báo cáo tiến độ (hộp thoại) | Đơn vị, Nhân viên | Nhập kết quả, % hoàn thành, file minh chứng, và ô chọn Đề nghị hoàn thành. Mỗi lần lưu tạo một bản ghi lịch sử. |
| 4 | Trích xuất báo cáo | Lãnh đạo, Đơn vị | Bộ lọc đa năng: đơn vị, khoảng hạn xử lý, tình trạng tiến độ, phân loại, trạng thái, loại nhiệm vụ, vai trò chủ trì/phối hợp, từ khóa. Có xem trước và xuất .xlsx theo mẫu của công ty. |
| 5 | Dashboard | Lãnh đạo, Đơn vị | Các ô số liệu: tổng nhiệm vụ, đang làm, quá hạn, sắp đến hạn, hoàn thành trong tháng. Biểu đồ quá hạn theo đơn vị, tiến độ theo tháng, tỷ lệ đúng hạn. Bấm vào biểu đồ để mở danh sách chi tiết. |
| 6 | Kho lưu trữ | Lãnh đạo, Đơn vị | Nhiệm vụ đã duyệt hoàn thành hoặc đã hủy, chỉ đọc, tìm theo năm, đơn vị và văn bản. |
| 7 | Thông báo | Tất cả | Chuông thông báo và email khi: có việc mới, còn 3 ngày đến hạn, vừa quá hạn, có đề nghị hoàn thành, bị trả lại. Email nhắc tổng hợp gửi lúc 7:30 mỗi sáng. |
| 8 | Quản trị danh mục | Quản trị | Đơn vị, người dùng và vai trò, phân loại (VB-BĐH…), loại nhiệm vụ, tiền tố mã CV của từng đơn vị, ngày nghỉ lễ. Nhập/xuất danh sách đơn vị và người dùng bằng Excel. |

Dạng xem Kanban theo trạng thái và dạng lịch theo hạn xử lý để giai đoạn sau, khi phần lõi đã ổn định.

---

## 5. Mô hình dữ liệu

Dữ liệu xoay quanh một bảng Nhiệm vụ trung tâm. Các bảng được đặt theo cùng khái niệm với Odoo (đơn vị, nhân viên, người dùng, nhiệm vụ, file đính kèm, nhật ký). Vì vậy, khi có ERP, mỗi bảng QLCV ghép thẳng được với một bảng Odoo (cột cuối).

```mermaid
erDiagram
    DEPARTMENT ||--o{ DEPARTMENT : "đơn vị con"
    DEPARTMENT ||--o{ EMPLOYEE : "gồm"
    JOB_POSITION ||--o{ EMPLOYEE : "chức danh"
    EMPLOYEE ||--o{ EMPLOYEE : "quản lý trực tiếp"
    EMPLOYEE ||--o| USER : "tài khoản"
    DEPARTMENT ||--o{ TASK : "chủ trì"
    DEPARTMENT }o--o{ TASK : "phối hợp"
    TASK ||--o{ TASK : "việc con"
    TASK ||--o{ TASK_REPORT : "báo cáo"
    TASK ||--o{ TASK_EXTENSION : "gia hạn"
    CATEGORY ||--o{ TASK : "phân loại"
    TASK_TYPE ||--o{ TASK : "loại"
    USER ||--o{ TASK : "người giao"
    EMPLOYEE ||--o{ TASK : "thực hiện (việc con)"
    TASK ||--o{ ATTACHMENT : "file"
    TASK ||--o{ AUDIT_LOG : "lịch sử"
```

| Bảng | Ý nghĩa | Các trường chính | Tương ứng trong Odoo sau này |
| --- | --- | --- | --- |
| department | Đơn vị (cây nhiều cấp) | Mã đơn vị (VD: NCPT), tên, thứ tự, đơn vị cha, trưởng đơn vị, cờ Nhận việc, bộ đếm mã CV, odoo_id (để trống) | hr.department |
| job_position | Danh mục chức danh | Tên chức danh chuẩn | hr.job |
| employee | Nhân viên | UserID QLNS (khóa đồng bộ), mã NV, họ tên, đơn vị, chức danh (danh mục), chức danh hiển thị, loại nhân viên, email công việc, người quản lý trực tiếp, đang làm việc, odoo_id (để trống) | hr.employee |
| user | Tài khoản đăng nhập | Tên đăng nhập (= email), mật khẩu (đã băm), nhân viên, các vai trò, bắt buộc đổi mật khẩu | res.users |
| task | Nhiệm vụ | Mã CV, nội dung, số và ngày văn bản giao, người nhập, lãnh đạo chỉ đạo, thời điểm báo cáo gần nhất, hạn xử lý (để trống = không hạn/định kỳ), hạn gốc, đơn vị chủ trì, các đơn vị phối hợp, phân loại, loại nhiệm vụ, độ ưu tiên, trạng thái, % hoàn thành, kết quả mới nhất, ngày hoàn thành, người duyệt | project.task hoặc model riêng trong module QLCV |
| task (việc con) | Việc đơn vị giao xuống nhân viên | Cùng bảng task, có thêm nhiệm vụ cha và nhân viên thực hiện. Hạn của việc con không được muộn hơn hạn của việc cha | project.task (subtask) |
| task_report | Một lần báo cáo tiến độ | Nhiệm vụ, người báo cáo, đơn vị, thời điểm, nội dung kết quả, %, có đề nghị hoàn thành hay không | mail.message trên nhiệm vụ |
| task_extension | Một lần gia hạn | Nhiệm vụ, hạn cũ, hạn mới, lý do, người duyệt | Model riêng trong module QLCV |
| category | Phân loại | VB-BĐH, Kết luận giao ban, Chỉ đạo trực tiếp… (Quản trị khai báo) | project.tags hoặc model riêng |
| task_type | Loại nhiệm vụ | Có thời hạn, Thường xuyên/Định kỳ… | Model riêng |
| attachment | File đính kèm | Đối tượng gắn kèm, tên file, đường dẫn lưu, loại, dung lượng, người tải lên | ir.attachment |
| audit_log | Nhật ký thay đổi | Đối tượng, trường, giá trị cũ, giá trị mới, người sửa, thời điểm | mail.tracking.value |
| notification | Thông báo | Người nhận, nội dung, liên kết, đã đọc chưa | mail.notification |

**Quy tắc tính toán**

- **Mã CV** = mã đơn vị + số thứ tự 3 chữ số, đếm riêng cho từng đơn vị (VD: ATTECH-017). Hệ thống cấp tự động khi lưu, không sửa được.
- **Số ngày** = hôm nay trừ hạn xử lý, áp dụng cho việc chưa hoàn thành. Nếu dương, hiển thị "Quá N ngày" màu đỏ. Nếu âm, hiển thị "Còn N ngày". Việc không có hạn hiển thị "—".
- **Tình trạng tiến độ** (tính tự động): Trong hạn · Sắp đến hạn (còn ≤ 3 ngày) · Quá hạn · Thường xuyên/Định kỳ · Hoàn thành đúng hạn · Hoàn thành quá hạn.
- **Ngày hoàn thành** = ngày đơn vị gửi đề nghị hoàn thành mà sau đó được duyệt, không phải ngày lãnh đạo bấm duyệt. Như vậy đơn vị không bị tính trễ vì lãnh đạo duyệt chậm.
- **Gia hạn**: hạn mới thay hạn cũ trong mọi phép tính, hạn gốc vẫn được lưu để báo cáo số lần gia hạn.

---

## 6. Kiến trúc kỹ thuật

QLCV là một ứng dụng web viết bằng **Python (Django) với cơ sở dữ liệu PostgreSQL**, chạy bằng Docker trên server nội bộ. Đây là cách đơn giản nhất cho quy mô dưới 200 người dùng. Lựa chọn này cũng gần Odoo nhất: Odoo cũng viết bằng Python và dùng PostgreSQL.

**So sánh phương án**

| Tiêu chí | Python / Django (chọn) | Node.js + React | .NET (ASP.NET Core) |
| --- | --- | --- | --- |
| Đăng nhập, nhóm quyền, trang quản trị danh mục | Có sẵn | Phải tự viết hoặc ghép thư viện | Có sẵn một phần |
| Số phần phải viết | 1 ứng dụng (giao diện dựng từ phía server) | 2 ứng dụng (API + giao diện React) | 1–2 ứng dụng |
| Gần Odoo (ngôn ngữ, CSDL) | Cùng Python, cùng PostgreSQL | Khác ngôn ngữ | Khác ngôn ngữ, thường dùng SQL Server |
| Mang nghiệp vụ sang module Odoo sau này | Chép và chỉnh lại phần lớn logic Python | Phải viết lại | Phải viết lại |
| Xuất Excel | openpyxl, rất tốt | exceljs, tốt | ClosedXML, tốt |
| Cần cài thêm trên máy hiện tại | Python (hoặc chạy hẳn trong Docker) | Không | Không |

**Thành phần**

```mermaid
flowchart LR
    U[Người dùng<br/>trình duyệt / điện thoại] -->|HTTPS| N[Nginx]
    N --> W[Ứng dụng QLCV<br/>Django]
    W --> P[(PostgreSQL)]
    W --> F[(Thư mục file<br/>đính kèm)]
    W -->|SMTP| M[Máy chủ email nội bộ]
    C[Tác vụ định kỳ<br/>7:00 hằng ngày] --> W
    API[API REST<br/>cho hệ thống khác / Odoo sau này] --- W
    B[Sao lưu hằng đêm] -.-> P
    B -.-> F
```

| Thành phần | Công nghệ | Vai trò |
| --- | --- | --- |
| Ứng dụng | Python 3.12, Django 5 | Nghiệp vụ, phân quyền, trang quản trị danh mục |
| Giao diện | Django templates + HTMX + Bootstrap 5 (giao diện tối giống cổng VATM) | Các màn hình ở mục 4; cập nhật từng phần trang không cần tải lại |
| Biểu đồ | Chart.js | Dashboard |
| Xuất Excel | openpyxl | Báo cáo .xlsx theo mẫu |
| API | Django REST Framework | Cho hệ thống khác đọc/ghi; là cầu nối với Odoo sau này |
| Cơ sở dữ liệu | PostgreSQL 16 | Lưu dữ liệu |
| Tác vụ định kỳ | Lệnh quản trị Django chạy theo lịch (cron trong Docker) | Tính quá hạn, gửi nhắc mỗi sáng |
| Web server | Gunicorn sau Nginx | Phục vụ ứng dụng qua HTTPS |

**Bảo mật**

- Phân quyền 2 lớp: nhóm quyền (4 vai trò), và mọi truy vấn đều lọc theo đơn vị của người dùng. Đơn vị không xem được nhiệm vụ của đơn vị khác, kể cả khi gõ thẳng đường dẫn.
- Chỉ truy cập trong mạng nội bộ, qua HTTPS (chứng chỉ nội bộ). Mật khẩu được băm, khóa tài khoản 15 phút sau 5 lần nhập sai.
- Mọi thay đổi trạng thái, hạn và kết quả đều ghi vào nhật ký thay đổi: ai sửa, sửa gì, lúc nào.

**Sao lưu**: mỗi đêm sao lưu PostgreSQL (`pg_dump`) và thư mục file đính kèm, giữ 30 bản gần nhất, chép sang một ổ hoặc máy khác. Mỗi quý thử khôi phục một lần.

**Cấu hình máy chủ đề xuất** (cho < 200 người dùng): 2–4 vCPU, 4–8 GB RAM, 100 GB SSD, Ubuntu Server LTS hoặc Windows Server có Docker. Chạy bằng Docker Compose gồm 4 dịch vụ: web, nginx, postgres, cron.

---

## 7. Chuẩn bị cho tích hợp Odoo sau này

Giai đoạn này chưa làm gì với Odoo. QLCV chỉ tuân theo 5 nguyên tắc, gần như không tốn thêm công, để khi có ERP thì việc nối hoặc chuyển vào Odoo không phải làm lại.

1. **Mã nghiệp vụ không đổi** — đơn vị, nhân viên, nhiệm vụ đều có mã riêng (NCPT, UserID QLNS / mã NV, NCPT-017). Đây là khóa để đối chiếu với Odoo, không dùng số ID nội bộ.
2. **Bảng tương ứng 1-1 với Odoo** — mỗi bảng ở mục 5 có sẵn bảng Odoo tương ứng; cây đơn vị, chức danh hai phần, người quản lý trực tiếp, đăng nhập bằng email đều theo đúng cách Odoo. Đơn vị và Nhân viên có sẵn trường `odoo_id` để trống.
3. **Một nguồn dữ liệu nhân sự** — QLCV không tự quản lý nhân sự mà nhập từ QLNS (mục 2.3). Khi có ERP, Odoo nhập từ cùng nguồn đó, hoặc Odoo trở thành nguồn và QLCV đổi lệnh nhập sang đọc từ Odoo.
4. **Có API REST ngay từ đầu** — Odoo hoặc hệ thống khác đọc/ghi nhiệm vụ qua API, không đụng thẳng vào cơ sở dữ liệu.
5. **Nghiệp vụ tách khỏi giao diện** — logic giao việc, tính hạn, duyệt nằm trong các hàm Python riêng, để có thể mang sang module Odoo.

**Hai hướng khi có ERP**

| Hướng | Cách làm | Khi nào hợp |
| --- | --- | --- |
| A. Kết nối | QLCV vẫn chạy riêng. Odoo làm nguồn chính cho đơn vị, nhân viên (và có thể cả đăng nhập). QLCV đồng bộ từ Odoo mỗi đêm qua API của Odoo; Odoo đọc số liệu nhiệm vụ qua API của QLCV. | ERP mới triển khai, chưa muốn người dùng đổi thói quen |
| B. Chuyển vào Odoo | Viết lại QLCV thành module Odoo: mang logic Python sang, làm lại giao diện theo Odoo, chuyển dữ liệu bằng script đối chiếu theo mã. | ERP đã ổn định, muốn mọi thứ trong một hệ thống |

Đề xuất: đi hướng A trước khi vừa có ERP, rồi cân nhắc hướng B khi ERP đã chạy ổn.

```mermaid
flowchart LR
    subgraph Nay[Bây giờ]
        Q1[QLCV độc lập<br/>tự quản lý đơn vị, nhân viên]
    end
    subgraph A[Hướng A · khi có ERP]
        O1[Odoo ERP<br/>HR, đăng nhập] -->|đồng bộ đơn vị, nhân viên| Q2[QLCV]
        Q2 -->|API: số liệu nhiệm vụ| O1
    end
    subgraph B[Hướng B · khi ERP ổn định]
        O2[Odoo ERP<br/>+ module QLCV]
    end
    Q1 --> Q2 --> O2
```

---

## 8. Triển khai và lộ trình

Ước tính khoảng **11 tuần** từ khi chốt thiết kế đến khi dùng toàn công ty, với 1 lập trình viên. So với làm trên Odoo thì dài hơn khoảng 1–2 tuần, vì phải tự làm phần thông báo, file đính kèm và nhật ký. Đây là ước lượng ban đầu, sẽ chính xác hơn sau khi chốt các điểm ở mục 9.

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    axisFormat  %d/%m
    section Thiết kế
    Chốt thiết kế, danh mục, mẫu Excel      :a0, 2026-12-07, 1w
    section Xây dựng
    GĐ1 · Lõi: đăng nhập, quyền, giao việc, báo cáo tiến độ :a1, after a0, 4w
    GĐ2 · Mở rộng: Excel, dashboard, thông báo, lưu trữ, API :a2, after a1, 3w
    section Đưa vào dùng
    Chạy thử 1 đơn vị, nhập dữ liệu cũ      :a3, after a2, 2w
    Triển khai toàn công ty, đào tạo         :a4, after a3, 1w
```

| Giai đoạn | Thời lượng | Kết quả bàn giao | Điều kiện để qua giai đoạn sau |
| --- | --- | --- | --- |
| 0. Chốt thiết kế | 1 tuần | Tài liệu này được duyệt, danh sách đơn vị, mẫu Excel | Các điểm ở mục 9 đã chốt |
| 1. Lõi | 4 tuần | Đăng nhập, phân quyền, danh mục, giao việc, tiếp nhận, việc con, báo cáo tiến độ, duyệt, màn hình danh sách giống cổng VATM | Lãnh đạo và 1 đơn vị dùng thử được trọn vòng một nhiệm vụ |
| 2. Mở rộng | 3 tuần | Trích xuất Excel, dashboard, thông báo và email, gia hạn, kho lưu trữ, API | Báo cáo Excel khớp mẫu của công ty |
| 3. Chạy thử | 2 tuần | Một đơn vị dùng thật, nhập việc đang dở từ Excel, sửa lỗi | Không còn lỗi nghiêm trọng, đơn vị thử nghiệm đồng ý |
| 4. Triển khai | 1 tuần | Tài khoản cho tất cả, hướng dẫn sử dụng, đào tạo theo đơn vị | Hệ thống cũ chuyển sang chỉ đọc |

---

## 9. Các điểm cần chốt

Đã chốt ngày 01/12/2026: dùng các đề xuất dưới đây. Bốn mục còn lại cần dữ liệu từ công ty; trong lúc chờ, hệ thống dùng dữ liệu mẫu.

- [x] **Công nghệ.** Python/Django + PostgreSQL (mục 6).
- [x] **Cách đếm số ngày quá hạn.** Đếm theo ngày lịch, giống cổng VATM hiện tại (hạn 25/11, đến ngày 01/12 là quá 6 ngày).
- [x] **Ai nhập, ai duyệt.** Thư ký/Văn phòng nhập thay, lãnh đạo chỉ đạo duyệt; sau 3 ngày chưa duyệt thì Văn phòng/Thư ký duyệt thay.
- [x] **Quan hệ với cổng VATM.** QLCV chỉ quản lý việc nội bộ ATTECH; việc TCT giao vẫn theo dõi trên cổng VATM.
- [x] **Mục đích sử dụng.** Theo dõi tiến độ, quá hạn; không dùng làm căn cứ thi đua ở giai đoạn này. Không làm tính năng riêng cho giao ban.
- [x] **Bảo mật.** Mỗi đơn vị chỉ thấy việc mình; Lãnh đạo và Văn phòng thấy tất cả; chưa cần mức "việc mật".
- [x] **Danh sách đơn vị.** Lấy từ danh sách nhân sự QLNS; giai đoạn đầu giao việc đến cấp phòng ban/trung tâm (mục 2.1).
- [ ] **Mã viết tắt của 13 đơn vị** — đang dùng bảng đề xuất ở mục 2.1, cần công ty xác nhận.
- [ ] **QLNS có API hoặc xuất file định kỳ không** — nếu có thì đồng bộ tự động; nếu không thì nhập Excel bằng tay khi có thay đổi nhân sự.
- [ ] **Danh sách văn thư / đầu mối** của từng đơn vị cần cấp tài khoản (không suy ra được từ QLNS).
- [ ] **Mẫu báo cáo Excel** lãnh đạo đang dùng (các cột, tiêu đề, chữ ký). Cần một file mẫu.
- [x] **Nhập dữ liệu cũ.** Chỉ chuyển việc chưa hoàn thành, nhập bằng file Excel.
- [ ] **Máy chủ gửi email nội bộ (SMTP)** để gửi thông báo. Nếu chưa có thì giai đoạn đầu chỉ dùng thông báo trong phần mềm.
- [ ] **Máy chủ triển khai.** Cần biết hệ điều hành, cấu hình và địa chỉ IP nội bộ của máy chủ (xem mục 6).
