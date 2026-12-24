# KBrowser

Trình duyệt web nhẹ cho Linux Mint, sử dụng Python 3 + GTK3 + WebKit2GTK 4.1.

## Tính năng

### Duyệt web cơ bản
- Tab, thanh địa chỉ, điều hướng (lùi/tới/tải lại/dừng)
- Tìm trong trang (Ctrl+F)
- Tải xuống file
- Persist cookies, localStorage, session

### Tab riêng (Private Tab)
- Tạo tab riêng bằng Ctrl+Shift+T hoặc nút toolbar (tooltip "Tab riêng")
- Tab riêng sử dụng WebKit2.WebsiteDataManager ephemeral (is_ephemeral=True)
- Cookies, localStorage chỉ tồn tại trong RAM và mất khi đóng tab
- **Không** ghi vào history.json, **không** lưu trong tabs.json session restore
- URL tab riêng **không** xuất hiện trong gợi ý thanh địa chỉ
- Chặn quảng cáo và YouTube ad-skip vẫn hoạt động trên tab riêng
- **Tự động đóng sau thời gian chờ không dùng** (chọn 5, 15, 30, 60 phút, mặc định 15)
- Bất kỳ tương tác nào (click, phím, scroll, chuyển tab, load trang) đều reset timer
- Label tab có prefix "🔒" và tooltip hiển thị thời gian còn lại
- Khi hết thời gian chờ: đóng tab và hiện status "Đã đóng tab riêng sau X phút không dùng"

### Chặn quảng cáo
- Bộ lọc EasyList + EasyPrivacy chuyển đổi: 14.369 quy tắc (chặn, ngoại lệ, ẩn khung quảng cáo), xem mục Bộ lọc quảng cáo EasyList ở cuối file
- YouTube ad-skip script (tự động seek qua quảng cáo)
- Bật/tắt bằng nút "Chặn quảng cáo" trên toolbar

### Dấu trang (Bookmarks)
- Lưu trong `~/.local/share/kbrowser/bookmarks.json`
- Thêm/xoá bằng Ctrl+D hoặc nút sao trên toolbar
- Bookmarks bar hiển thị dưới toolbar
- Click: mở tab hiện tại | Middle-click/Ctrl+click: mở tab mới | Right-click: menu
- Trang chủ hiển thị bookmarks như shortcut

### Lịch sử duyệt web
- Lưu trong `~/.local/share/kbrowser/history.json`
- Tối đa 500 mục, tự động gộp URL trùng liên tiếp
- Ctrl+H mở dialog lịch sử
- Tìm kiếm, mở tab mới, xoá mục, xoá toàn bộ

### Gợi ý địa chỉ (Address bar completion)
- Gợi ý từ lịch sử và bookmarks khi gõ
- Chọn bằng Enter hoặc click
- Tab riêng không xuất hiện trong gợi ý

### Khôi phục tab đã đóng
- Nhấn Ctrl+Shift+Z hoặc nút "Khôi phục" trên toolbar
- Lưu tối đa 20 tab gần nhất (không tính tab riêng và trang chủ)
- Empty stack: hiện status "Không có tab nào để khôi phục"

### Danh sách tải xuống
- Nhấn Ctrl+J để mở danh sách
- Lưu tối đa 100 bản ghi gần nhất vào `~/.local/share/kbrowser/downloads.json`
- Mỗi bản ghi: filename, path, source URL, size, thời gian, trạng thái (done/failed)
- Hành động: mở file (xdg-open), mở thư mục, xoá mục, xoá tất cả
- Double-click để mở file

## Phím tắt

| Phím | Chức năng |
|------|-----------|
| Ctrl+T | Tab mới |
| Ctrl+Shift+T | Tab riêng (private tab) |
| Ctrl+W | Đóng tab |
| Ctrl+Tab | Tab tiếp theo |
| Ctrl+Shift+Tab | Tab trước |
| Ctrl+L | Focus thanh địa chỉ |
| Ctrl+R / F5 | Tải lại |
| Alt+Left | Quay lại |
| Alt+Right | Tới |
| Ctrl+F | Tìm trong trang |
| Ctrl+D | Thêm/bỏ dấu trang |
| Ctrl+H | Mở lịch sử |
| Ctrl+J | Mở danh sách tải xuống |
| Ctrl+Shift+Z | Khôi phục tab đã đóng |
| Esc | Dừng tải / đóng find bar |
| Ctrl++ | Zoom in |
| Ctrl+- | Zoom out |
| Ctrl+0 | Reset zoom |

## Dữ liệu lưu trữ

Tất cả dữ liệu nằm trong `~/.local/share/kbrowser/`:

| File | Mô tả |
|------|-------|
| `cookies.sqlite` | Cookies |
| `tabs.json` | Session tabs (không lưu tab riêng) |
| `settings.json` | Cài đặt (ad blocking) |
| `bookmarks.json` | Dấu trang |
| `history.json` | Lịch sử duyệt web (không ghi tab riêng) |
| `downloads.json` | Lịch sử tải xuống |
| `content-filters/` | Content filter cache |

## Cách xoá lịch sử

### Qua giao diện
1. Nhấn Ctrl+H
2. Nhấn "Xoá toàn bộ lịch sử"
3. Xác nhận

### Xoá thủ công
```bash
rm ~/.local/share/kbrowser/history.json
```

### Xoá tất cả dữ liệu
```bash
rm -rf ~/.local/share/kbrowser/
```

## Chạy

```bash
python3 kbrowser.py [URL...]
python3 kbrowser.py --check      # Kiểm tra môi trường
python3 kbrowser.py --no-restore # Không restore session cũ
python3 kbrowser.py --version    # In phiên bản rồi thoát
```

KBrowser chạy single-instance: nếu đang mở và chạy lại `python3 kbrowser.py <URL>`, URL được mở thành tab mới trong cửa sổ hiện có và cửa sổ đó được đưa lên trước, không tạo tiến trình thứ hai. Chạy lại không có URL thì chỉ đưa cửa sổ hiện có lên trước. `--check` và `--version` hoạt động headless và thoát ngay, không phụ thuộc display hay phiên đang chạy.

## Yêu cầu

- Python 3.10+ (máy Mint hiện tại 3.12)
- PyGObject
- GTK 3
- WebKit2GTK 4.1

Trên Linux Mint:
```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

## Lưu ý

- User agent Safari để YouTube phát video đúng cách (Chrome UA làm YouTube gửi format không tương thích)
- Ad-skip script chỉ detect qua class `ad-showing` của player, seek 1 lần đến 1.5s trước khi hết quảng cáo để tránh player bị đen
- Tab riêng: dữ liệu hoàn toàn trong RAM, không ghi disk, tự đóng sau thời gian chờ không dùng



## Bộ lọc quảng cáo EasyList

Chặn quảng cáo dùng danh sách EasyList + EasyPrivacy chuyển đổi sang định dạng bộ lọc WebKit, lưu ở `filters.json` (14.369 quy tắc: 7.764 chặn, 1.605 ngoại lệ, 5.000 ẩn khung quảng cáo). Quy tắc biểu thức phức tạp mà WebKit không diễn đạt được bị bỏ qua, nên không phủ toàn bộ EasyList như uBlock Origin. Cập nhật danh sách: chạy `python3 tools/build_filter.py` rồi mở lại KBrowser — trình duyệt tự tính hash nội dung `filters.json` (SHA-256 rút gọn làm `FILTER_IDENTIFIER`) nên bản đệm WebKit chỉ biên dịch lại MỘT LÚC khi file thay đổi, không cần tăng `FILTER_VERSION` tay. Nếu `filters.json` thiếu hoặc hỏng, trình duyệt tự quay về danh sách miền nhúng sẵn (hash ổn định của danh sách nhúng).
