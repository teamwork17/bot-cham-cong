# Hướng dẫn cài đặt WorkSession

WorkSession là app chấm công theo phiên làm việc: bấm **Bắt đầu** khi vào làm, bấm **Kết thúc** khi xong.
Số giờ được lưu tự động và báo vào nhóm Telegram.

- **Trang tải app:** https://worksession.windyselfhost.space
- **Tài khoản và mật khẩu:** do admin cấp riêng cho từng người

---

## Cách 1: Cài file .exe (thử cách này trước)

1. Tải **[WorkSession.exe](https://worksession.windyselfhost.space/download/WorkSession.exe)**.
2. Bấm đúp vào file vừa tải.
3. Nếu hiện bảng xanh **"Windows protected your PC"**, bấm **More info**, rồi bấm **Run anyway**.
4. App mở ra. Đăng nhập bằng tài khoản được cấp, ô *Địa chỉ server* đã điền sẵn.

Để tiện mở lần sau, hãy chép file `WorkSession.exe` ra Desktop hoặc ghim vào taskbar
(chuột phải vào app trên taskbar, chọn **Pin to taskbar**).

**Nếu bấm đúp không thấy gì, hoặc hiện bảng "Smart App Control blocked an app"**, máy bạn đang chặn các app
chưa được ký số. Hãy làm **Cách 2** bên dưới.

---

## Cách 2: Chạy bằng Python (khi file .exe bị chặn)

Cách này dùng Python, một phần mềm chính thức đã được Microsoft xác minh nên không bị chặn.

### Bước 1: Cài Python (bỏ qua nếu máy đã có)
1. Tải **Python 3.12** tại **https://www.python.org/downloads/release/python-3129/**: kéo xuống cuối trang
   và chọn **Windows installer (64-bit)**.
   Không dùng bản Python mới nhất (3.15 trở lên), vì bản đó **bị lỗi gõ tiếng Việt với UniKey** (nhảy chữ, tự bôi đen).
2. Chạy file cài đặt. Ở màn hình đầu tiên, **bắt buộc tick ô "Add python.exe to PATH"**,
   sau đó bấm **Install Now**.
3. Chờ cài xong và bấm **Close**.

### Bước 2: Tải và chạy app
1. Tải **[WorkSession-python.zip](https://worksession.windyselfhost.space/download/WorkSession-python.zip)**.
2. Chuột phải vào file zip, chọn **Extract All…**, rồi bấm **Extract**.
   Nên giải nén vào một chỗ cố định, ví dụ `Documents\WorkSession`. Đừng để trong thư mục Downloads vì dễ bị xóa nhầm.
3. Mở thư mục vừa giải nén và bấm đúp **`chay.bat`**.
4. App mở ra, đồng thời ngoài **Desktop** có thêm biểu tượng **WorkSession**.
   Từ lần sau chỉ cần bấm vào biểu tượng đó.

Nếu Windows hỏi *"Windows protected your PC"* khi chạy `chay.bat`, bấm **More info → Run anyway**.

---

## Sử dụng hằng ngày

| Việc | Cách làm |
|---|---|
| Vào làm | Gõ việc định làm vào ô *Công việc* (không bắt buộc), rồi bấm **▶ BẮT ĐẦU LÀM VIỆC** |
| Xong việc | Gõ kết quả vào ô *Kết quả* (không bắt buộc), rồi bấm **■ KẾT THÚC PHIÊN** |
| Xem giờ đã làm | Xem ô **Hôm nay / Tuần này / Tháng này** và bảng lịch sử 14 ngày |

**Lưu ý quan trọng:**
- **Giữ app mở trong suốt phiên làm việc.** Có thể thu nhỏ app, nhưng đừng tắt.
- Nếu tắt app, mất mạng hoặc tắt máy **quá 10 phút**, phiên sẽ **tự động đóng**. Giờ làm chỉ được tính
  đến lúc mất kết nối. Mở lại app và bấm Bắt đầu để làm tiếp.
- **Không có thao tác chuột hay bàn phím quá 15 phút** (bỏ đi, khóa máy, tắt màn hình) thì app tự kết thúc phiên.
  Giờ làm chỉ được tính **đến lần thao tác cuối**. Trước khi tự kết thúc **2 phút**, thẻ nổi hiện dải cảnh báo màu vàng
  có đếm ngược ("Không hoạt động 13 phút · tự kết thúc sau 1:45"). Chỉ cần động chuột hoặc bàn phím là cảnh báo biến mất.
- **Tắt máy, khởi động lại hay đăng xuất Windows** khi đang trong phiên thì phiên **tự kết thúc ngay**. Máy ngủ (sleep)
  quá 15 phút cũng vậy.
- Phiên dài quá **12 tiếng** sẽ tự đóng, phòng trường hợp quên bấm Kết thúc.
- Khi đang **Tạm dừng** thì không tính giờ và cũng không bị tự kết thúc vì không thao tác.

### Thẻ nổi đếm giờ

- Bấm **Bắt đầu** thì app thu nhỏ, góc màn hình hiện một thẻ nhỏ đếm giờ, có nút **Tạm dừng/Tiếp tục** và nút **Kết thúc** (màu đỏ).
- **Kéo thẻ** đi đâu cũng được, kể cả sang màn hình thứ hai. Thả gần mép màn hình thì thẻ tự hít vào mép.
  App nhớ vị trí thẻ cho lần sau và không để thẻ trôi ra ngoài màn hình.
- **Nháy đúp** vào thẻ hoặc bấm **"Mở app ↗"** để mở lại cửa sổ chính.
- Khi phiên giúp bạn **đạt mục tiêu 8h/tuần**, tin nhắn Telegram sẽ kèm lời chúc mừng 🎉.

---

## Gặp lỗi?

| Hiện tượng | Cách xử lý |
|---|---|
| **"Không kết nối được tới server"** | Kiểm tra mạng. Thử mở https://worksession.windyselfhost.space trên trình duyệt. Nếu mạng công ty hoặc VPN chặn, thử đổi mạng (ví dụ phát 4G). |
| **"Sai tên đăng nhập hoặc mật khẩu"** | Kiểm tra lại, tài khoản viết thường. Quên mật khẩu thì nhờ admin đặt lại. |
| **Gõ tiếng Việt bị nhảy chữ, tự bôi đen** | Máy đang dùng Python bản mới (3.15+), không hợp với UniKey. Cài thêm **Python 3.12** (link ở Cách 2) rồi chạy lại `chay.bat`. Script tự chọn bản 3.12. |
| **"Phiên đăng nhập đã hết hạn"** | Đăng nhập lại (app tự đăng xuất sau 30 ngày). |
| **`chay.bat` báo "May chua cai Python"** | Làm lại Bước 1 của Cách 2, nhớ tick **Add python.exe to PATH**. Cài xong thì khởi động lại máy rồi chạy lại `chay.bat`. |
| **Bấm `chay.bat` thì cửa sổ đen hiện lên rồi tắt, không thấy app** | Chuột phải vào `chay.bat`, chọn **Edit**, rồi chụp màn hình gửi admin. Hoặc mở *Command Prompt* trong thư mục đó, gõ `chay.bat` và chụp lỗi gửi admin. |
| **Phần mềm diệt virus báo file .exe có virus** | Đây là cảnh báo nhầm thường gặp với app tự đóng gói bằng Python. Dùng **Cách 2** thay thế. |
| **App báo "Phiên đã bị server tự động đóng"** | App đã mất kết nối quá 10 phút. Bấm Bắt đầu để mở phiên mới. Nếu cần sửa giờ, báo admin. |

Gặp lỗi khác, hãy chụp màn hình và gửi admin.
