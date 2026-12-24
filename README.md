# KBrowser

Trình duyệt web nhẹ cho Linux Mint, sử dụng Python 3 + GTK3 + WebKit2GTK 4.1.

## Tính năng

### Duyệt web cơ bản
- Tab, thanh địa chỉ, điều hướng (lùi/tới/tải lại/dừng)
- Tìm trong trang (Ctrl+F)
- Tải xuống file
- Persist cookies, localStorage, session

### Chặn quảng cáo
- Chặn 91+ domain quảng cáo/tracking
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

## Phím tắt

| Phím | Chức năng |
|------|-----------|
| Ctrl+T | Tab mới |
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
| Esc | Dừng tải / đóng find bar |
| Ctrl++ | Zoom in |
| Ctrl+- | Zoom out |
| Ctrl+0 | Reset zoom |

## Dữ liệu lưu trữ

Tất cả dữ liệu nằm trong `~/.local/share/kbrowser/`:

| File | Mô tả |
|------|-------|
| `cookies.sqlite` | Cookies |
| `tabs.json` | Session tabs |
| `settings.json` | Cài đặt (ad blocking) |
| `bookmarks.json` | Dấu trang |
| `history.json` | Lịch sử duyệt web |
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
```

## Yêu cầu

- Python 3.8+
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
