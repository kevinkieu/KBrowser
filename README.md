# KBrowser

Trình duyệt web nhẹ cho Linux Mint, sử dụng Python 3 + GTK3 + WebKit2GTK 4.1.

## Ảnh chụp màn hình

Ảnh chụp thật giao diện KBrowser mở trang example.com (`docs/screenshot.png`):

![KBrowser mở example.com](docs/screenshot.png)

## Tính năng

### Duyệt web cơ bản
- Tab, thanh địa chỉ, điều hướng (lùi/tới/tải lại/dừng)
- Tìm trong trang (Ctrl+F)
- Tải xuống file
- Persist cookies, localStorage, session

### Treo tab nền (tiết kiệm RAM)
- Tab bình thường không được xem quá **5 phút** (mặc định) sẽ bị gỡ hẳn WebView; URL, tiêu đề, favicon vẫn được giữ trong trạng thái tab
- **Cấu hình qua menu ⚙ trên thanh công cụ**: chọn thời gian ngủ đông `Tắt ngủ đông` (0), `1 phút`, `5 phút` (mặc định) hoặc `15 phút`. Lựa chọn lưu vào `settings.json` (`suspend_minutes`), áp dụng ngay cho các bộ đếm đang chạy mà không cần khởi động lại
- Khi chọn `Tắt ngủ đông`: không còn tự treo tab nền; nút `Cho tab nền ngủ ngay` trong cùng menu vẫn hoạt động và khôi phục phiên lười (các tab nền vẫn bắt đầu ở trạng thái treo) vẫn áp dụng
- Nút `Cho tab nền ngủ ngay`: treo ngay mọi tab nền đủ điều kiện, không chạm tab đang xem, tab riêng, tab trang chủ, tab đang phát âm thanh
- Biến môi trường `KBROWSER_SUSPEND_SECONDS` (chỉ dùng khi test) vẫn ghi đè giá trị thời gian; nếu đặt, tự ngủ đông luôn bật (chỉ ghi đè độ trễ, không tắt được bằng env)
- Nhãn tab đang treo mờ đi, in nghiêng và có tiền tố `💤`; nội dung tab là trang giữ chỗ nhẹ
- Chuyển tới hoặc bấm vào tab đang treo sẽ tạo lại WebView và tải lại URL; thanh địa chỉ hiện URL đã lưu ngay khi chọn tab (trước khi tải lại xong)
- **Không bao giờ treo**: tab đang xem, tab riêng, tab trang chủ, tab đang phát âm thanh (`WebKitWebView.is_playing_audio()`). Lưu ý: API WebKit chỉ báo âm thanh, nên video đang phát nhưng đã tắt tiếng có thể bị coi là im và bị treo
- **Khôi phục phiên lười (lazy restore)**: khi mở lại app, chỉ tab đầu tiên (đang hoạt động) được tải ngay; các tab còn lại bắt đầu ở trạng thái treo
- Tab treo vẫn đóng được (Ctrl+W/nút đóng), vào stack khôi phục tab đã đóng (Ctrl+Shift+Z), được lưu trong `tabs.json` để khôi phục phiên; dấu trang và lịch sử không bị ảnh hưởng
- **Tắt page cache** (`set_enable_page_cache(False)`) trên mọi WebView để bớt RAM; đánh đổi: nút Lùi/Tới có thể phải tải lại trang từ mạng thay vì lấy từ bộ nhớ đệm
- **Cache đĩa**: đặt cache model của WebKit về `DOCUMENT_BROWSER` (chế độ nhỏ nhất), cache nằm ở `~/.cache/kbrowser/`. WebKitGTK không có API giới hạn dung lượng cache theo byte, nên KBrowser tự dọn các file cache cũ lúc khởi động để giữ thư mục cache tối đa khoảng 100 MB
- **Chặn tự phát media nền**: bật `set_media_playback_requires_user_gesture(True)` trên mọi WebView (kể cả tab riêng) — video/âm thanh chỉ phát sau khi người dùng bấm; YouTube click-to-play và script tua quảng cáo không đổi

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
- **Tự động thu gọn khung quảng cáo trống** sau khi chặn mạng (collapse blank ad containers) — áp dụng các selector phổ biến như `ins.adsbygoogle`, `[id^="google_ads"]`, `[class*="ad-container"]`, iframe quảng cáo; không áp dụng trên youtube.com, github.com, google.com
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

## Cài lối tắt vào Menu

Repo có mẫu `kbrowser.desktop.in` và script `install.sh` để tạo lối tắt theo đường dẫn thật của repo (không hardcode đường dẫn máy nào):

```bash
./install.sh          # cài icon và tạo ~/.local/share/applications/kbrowser.desktop
./install.sh --force  # ghi đè lối tắt đã có nội dung khác
```

Script chỉ ghi trong thư mục người dùng (`${XDG_DATA_HOME:-~/.local/share}`), không cần sudo. Nếu đã có `kbrowser.desktop` với nội dung khác, script dừng và không ghi đè trừ khi truyền `--force`.

## Chạy test

Năm test không cần giao diện:

```bash
python3 test_store.py
python3 test_completion.py
python3 test_filter.py
python3 test_downloads.py
python3 test_suspension.py
```

Có thể kiểm tra thêm `python3 kbrowser.py --check` và `python3 -m py_compile kbrowser.py`.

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
- **Thu gọn khung quảng cáo trống**: CSS collapse chỉ áp dụng khi bật chặn quảng cáo, không đảm bảo phủ mọi site; nếu một site vẫn chừa khoảng trắng, đó là do selector chưa khớp
- Tab riêng: dữ liệu hoàn toàn trong RAM, không ghi disk, tự đóng sau thời gian chờ không dùng, không bao giờ bị treo
- Treo tab nền chỉ áp dụng cho tab bình thường; tab đang phim/âm thanh (có tiếng) không bị treo, còn video tắt tiếng có thể bị treo do giới hạn của `is_playing_audio()`
- Tắt page cache làm Lùi/Tới có thể tải lại từ mạng; cache đĩa được dọn còn tối đa ~100 MB lúc khởi động vì WebKitGTK không có API giới hạn byte



## Bộ lọc quảng cáo EasyList

Chặn quảng cáo dùng danh sách EasyList + EasyPrivacy chuyển đổi sang định dạng bộ lọc WebKit, lưu ở `filters.json` (14.369 quy tắc: 7.764 chặn, 1.605 ngoại lệ, 5.000 ẩn khung quảng cáo). Quy tắc biểu thức phức tạp mà WebKit không diễn đạt được bị bỏ qua, nên không phủ toàn bộ EasyList như uBlock Origin. Cập nhật danh sách: chạy `python3 tools/build_filter.py` rồi mở lại KBrowser — trình duyệt tự tính hash nội dung `filters.json` (SHA-256 rút gọn làm `FILTER_IDENTIFIER`) nên bản đệm WebKit chỉ biên dịch lại MỘT LÚC khi file thay đổi, không cần tăng `FILTER_VERSION` tay. Nếu `filters.json` thiếu hoặc hỏng, trình duyệt tự quay về danh sách miền nhúng sẵn (hash ổn định của danh sách nhúng).
