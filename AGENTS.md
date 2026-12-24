# KBrowser — bối cảnh dự án (đọc trước khi sửa code)

Trình duyệt nhẹ cho Linux Mint, lấy cảm hứng từ Madify (trình duyệt Windows mượn nhân Chromium của hệ điều hành). KBrowser mượn nhân WebKit của Mint nên vỏ app rất nhẹ. Repo public: github.com/kevinkieu/KBrowser. Chủ dự án: Kevin ("sếp"). Ngôn ngữ giao diện và tài liệu: tiếng Việt. Chú thích trong code: tiếng Anh.

## Lõi công nghệ

- **Python 3.12 + GTK3 + WebKit2GTK 4.1** qua PyGObject (`gi.repository`). Không phụ thuộc thư viện Python ngoài. Không cài thêm gói hệ thống, không sudo.
- Nhân duyệt web là WebKit hệ thống (bản 2.52.6 trên máy chủ dự án). Hệ thống cập nhật nhân, app không tự mang nhân.
- Toàn bộ app nằm trong **một file `kbrowser.py`** (khoảng 2.700 dòng). `test_store.py` và `test_completion.py` là test không cần giao diện. `kbrowser.svg/png/desktop` là icon chữ K tím và lối tắt Menu.
- Chạy: `python3 kbrowser.py` (nhận URL làm tham số, `--no-restore` bỏ khôi phục tab, `--check` in phiên bản rồi thoát, `--version`).
- Dữ liệu người dùng nằm NGOÀI repo: `~/.local/share/kbrowser/` (cookies.sqlite, tabs.json, settings.json, history.json, bookmarks.json, content-filters/) và đệm ở `~/.cache/kbrowser/`. Không bao giờ đưa dữ liệu này vào git.

## Tính năng đã có (đều đã kiểm chứng, phần lớn sếp đã test tay)

1. **Tab**: nhiều tab, mỗi tab một WebView riêng; nhãn tab có favicon + tiêu đề + nút đóng; đóng tab cuối mở tab trang chủ mới; khôi phục tab cũ từ tabs.json khi mở lại.
2. **Thanh địa chỉ kiêm tìm kiếm**: miền trần tự thêm `https://`; `localhost`/IP nội bộ giữ `http://` (máy chủ nhà); cụm từ có khoảng trắng hoặc không có dấu chấm thì tìm Google. Gợi ý khi gõ từ lịch sử + dấu trang (dấu trang trước kèm ⭐, tối đa 8 dòng, hiện tiêu đề kèm URL, mũi tên/Enter/Esc).
3. **Phím tắt**: Ctrl+T tab mới, Ctrl+W đóng tab, Ctrl+Tab/Ctrl+Shift+Tab chuyển tab, Ctrl+L thanh địa chỉ, Ctrl+R/F5 tải lại, Alt+←/→ lùi/tiến, Ctrl+±/0 phóng to, Ctrl+F tìm trong trang, Ctrl+D dấu trang, Ctrl+H lịch sử, Ctrl+Shift+T tab riêng.
4. **Phiên đăng nhập bền**: WebsiteDataManager không ephemeral, cookie lưu sqlite xuống ổ cứng, đóng mở lại vẫn đăng nhập; chặn cookie bên thứ ba. Chủ dự án không đăng nhập tài khoản mua hàng/nhạy cảm trong KBrowser.
5. **Chặn quảng cáo**: bộ lọc gốc WebKit (`UserContentFilterStore`), quy tắc dạng Safari content-blocker JSON nhúng trong code, khoảng 91 miền quảng cáo/theo dõi + 5 đường dẫn quảng cáo của youtube.com (pagead, ptracking, api/stats/ads, get_midroll_info, ad_break). Bản biên dịch được đệm lại, đổi danh sách phải tăng `FILTER_VERSION`. Nút bật/tắt trên thanh công cụ, lưu settings.json, mặc định bật. KHÔNG chặn youtube.com, ytimg.com, googlevideo.com, google.com, gstatic.com, googleapis.com, github.com, githubusercontent.com.
6. **Tua quảng cáo YouTube**: mã JavaScript chèn vào trang youtube.com (UserScript, cuối trang, khung chính): nhận diện quảng cáo bằng lớp `ad-showing` của trình phát, tắt tiếng, tua mỗi quảng cáo ĐÚNG MỘT LẦN tới trước điểm cuối 1,5 giây, tốc độ 16x khi còn xa cuối rồi về 1x để trình phát báo hết quảng cáo, tự bấm Bỏ qua, ẩn khung quảng cáo chồng. Xem mục "Quyết định không được đổi ngược".
7. **Dấu trang**: Ctrl+D/nút sao, thanh dấu trang dưới thanh công cụ (bấm mở tab hiện tại, chuột giữa/Ctrl+bấm mở tab mới, chuột phải mở tab mới/xóa, tràn thì có nút »), trang chủ hiện tối đa 9 dấu trang. Lưu bookmarks.json (chỉ tạo khi có dấu trang đầu tiên).
8. **Lịch sử**: tối đa 500 mục, mới nhất trước, gộp trùng liên tiếp, chỉ ghi khi tải thành công, bỏ qua trang lỗi/about:blank/trang chủ. Ctrl+H mở hộp thoại tìm kiếm/xóa từng mục/xóa hết có xác nhận.
9. **Tab riêng tự đóng** (kiểu Ember của Madify nhưng sếp chọn biến thể): Ctrl+Shift+T hoặc nút thanh công cụ, chọn 5/15/30/60 phút (mặc định 15). **Không đụng mới đóng**: tương tác với tab (chuyển tới, tải trang, bấm chuột, gõ phím, cuộn, điều hướng từ thanh địa chỉ) thì đồng hồ đếm lại từ đầu. Dữ liệu ephemeral (cookie chỉ trong RAM, chết theo tab), không ghi lịch sử, không lưu khôi phục phiên, không lọt vào gợi ý địa chỉ. Nhãn tab có 🔒, rê chuột thấy thời gian còn lại. Chặn quảng cáo vẫn áp dụng.
10. **Tải file** về ~/Downloads, không ghi đè (thêm hậu tố số), báo tiến độ/hoàn thành/lỗi trên thanh trạng thái.
11. **An toàn mặc định**: quyền vị trí/thông báo/camera/micro bị từ chối kèm thông báo; lỗi chứng chỉ TLS hiện hộp thoại, mặc định dừng, người dùng có thể đi tiếp cho máy chủ đó; liên kết mở cửa sổ mới thành tab mới.
12. **Trang chủ** tự dựng bằng load_html: ô tìm kiếm + lối tắt + dấu trang, không tài nguyên ngoài.

## Quyết định không được đổi ngược (đều đã trả giá bằng lỗi thật)

- **Danh xưng trình duyệt (User-Agent) là Safari, không phải Chrome.** Hằng số `USER_AGENT` ở đầu file. Với danh xưng Chrome, YouTube phát 30–60 giây là báo lỗi "Something went wrong" ở mọi video; đổi sang Safari thì phát trọn bài. Đã kiểm chứng bằng test tay của sếp 23/12/2026. Không đổi ngược.
- **Giải mã video bằng card màn hình giữ nguyên.** Lỗi YouTube không phải do giải mã phần cứng; tắt nó không cứu được gì.
- **Tua quảng cáo YouTube chỉ một lần mỗi quảng cáo.** Bản đầu cứ nửa giây kéo quảng cáo về sát điểm cuối lặp lại làm trình phát treo đen không báo hết quảng cáo. Chỉ nhận diện quảng cáo bằng lớp `ad-showing` (phần tử `.ytp-ad-module` tồn tại cả khi không có quảng cáo, đừng dùng nó).
- **Đồng hồ tab riêng gắn theo đối tượng tab (WebView), không theo số thứ tự tab.** Đóng một tab đứng trước làm các tab sau đổi số; gắn theo số thứ tự sẽ canh/đóng nhầm tab.
- **Miền trần vào https, localhost/IP vào http.** Kiểm tra localhost TRƯỚC khi phân tích giao thức, vì `urlparse("localhost:8765")` hiểu "localhost" là giao thức.
- **Nạp bộ lọc quảng cáo đệm phải chờ xong mới quyết biên dịch lại**, nếu không mỗi lần mở app đều biên dịch lại từ đầu.
- **Tab tạo sau khi cửa sổ đã hiện phải gọi `webview.show()`**, nếu không trang trắng và không thấy tab.
- **Cập nhật trạng thái nút sao bằng mã phải chặn handler** (cờ `_updating_star_state`), nếu không chuyển trang sẽ hiện thông báo "Đã bỏ dấu trang" sai.
- README phải khớp tính năng thật. Đã có lần README ghi tính năng chưa làm như đã có; kiểm chứng phải đối chiếu README với code.

## Giới hạn đã biết (ghi trung thực, đừng hứa hơn)

- Không có tiện ích mở rộng Chrome/Firefox. Không phát video DRM (Netflix...) vì WebKitGTK thiếu Widevine. Passkey gần như không dùng được.
- Chặn quảng cáo là danh sách miền nhúng sẵn, không phải EasyList đầy đủ; quảng cáo trong luồng video YouTube chỉ tua/bỏ qua được, không gỡ khỏi luồng.
- Chưa có quản lý mật khẩu/tự điền (lát lớn còn lại của bản Mint).
- Chưa kiểm chứng tay đầy đủ: đăng nhập giữ phiên sau đóng/mở, gõ tiếng Việt fcitx5, tải file, dấu trang/tab riêng trên máy thật.

## Lộ trình

1. Hoàn thiện bản Mint trước: sếp test tay, sửa lỗi phát sinh, quản lý mật khẩu nếu sếp muốn.
2. Sau đó mới làm bản APK Android (Kotlin + WebView hệ thống, vỏ mỏng). Code Python không bê qua được, chỉ bê tính năng và danh sách chặn quảng cáo. Lưu ý: đăng nhập Google trong WebView thường bị Google chặn; YouTube có thể ép mở app, phải chặn và test thật.

## Luật làm việc cho model/agent

- Đọc file này trước khi sửa. Sửa đúng lát được giao, không tự mở rộng phạm vi.
- **Làm xong báo cáo kết quả, KHÔNG tự commit/push.** Sếp duyệt mới commit. Thông điệp commit tiếng Việt.
- Kiểm chứng thật trước khi báo xong, không chỉ kiểm tra cú pháp: `python3 -m py_compile kbrowser.py`, `python3 kbrowser.py --check`, `python3 test_store.py`, `python3 test_completion.py`, và mở giao diện thật `DISPLAY=:0 timeout 12 python3 -u kbrowser.py --no-restore https://example.com` (sống tới hết giờ, mã thoát 124, không traceback), tương tự một URL YouTube. Test giao diện cần `DISPLAY=:0`.
- Không để tiến trình nền còn sót sau khi xong (worker, test, trình duyệt thử). Tắt hết.
- Không cài gói, không sudo, không đưa key/mật khẩu/token vào code hay tài liệu.
- Báo cáo mặc định tiếng Anh; tài liệu trong dự án (README, file này) tiếng Việt.


## Bộ lọc quảng cáo EasyList

Chặn quảng cáo dùng danh sách EasyList + EasyPrivacy chuyển đổi sang định dạng bộ lọc WebKit, lưu ở  (14.369 quy tắc: 7.764 chặn, 1.605 ngoại lệ, 5.000 ẩn khung quảng cáo). Quy tắc biểu thức phức tạp mà WebKit không diễn đạt được bị bỏ qua, nên không phủ toàn bộ EasyList như uBlock Origin. Cập nhật danh sách: chạy ============================================================
KBrowser Filter Converter
============================================================
Downloading https://easylist.to/easylist/easylist.txt...
Downloading https://easylist.to/easylist/easyprivacy.txt...
EasyList size: 2221433 bytes
EasyPrivacy size: 1534377 bytes

Parsing EasyList...
  Network rules: 60182
  Cosmetic rules: 8379
  Skipped: 2596

Parsing EasyPrivacy...
  Network rules: 57030
  Cosmetic rules: 0
  Skipped: 144

Combined: 117212 network, 8379 cosmetic

Converting network rules...
  Converted: 9364 rules
  Added 5 YouTube path rules

Filtering never-block exceptions...
  Removed 0 rules blocking exceptions

Converting cosmetic rules...
  Converted: 8379
  Capping cosmetic rules from 8379 to 5000

Testing compile limit...
Testing compile limit with 14369 rules...

============================================================
Final Rule Counts:
  Network (block): 7764
  Exceptions (ignore-previous-rules): 1605
  Cosmetic (css-display-none): 5000
  Total: 14369

Skipped Rules by Reason:
  unsupported_regex: 104276
  unsupported_resource_type_raw: 3550
  complex_cosmetic_selector: 2378
  unrecognized_format: 156
  too_generic_substring: 105
  invalid_cosmetic_format: 62
  unsupported_modifier: 39
  negated_resource_type: 26

Writing filters.json...
  Uncompressed size: 2.18 MB

Written: /home/kevin/Huan Projects/KBrowser/filters.json

Completed in 1.6 seconds
============================================================ rồi mở lại KBrowser. Nếu  thiếu hoặc hỏng, trình duyệt tự quay về danh sách miền nhúng sẵn.
