# KBrowser — bối cảnh dự án (đọc trước khi sửa code)

Trình duyệt nhẹ cho Linux Mint, lấy cảm hứng từ Madify (trình duyệt Windows mượn nhân Chromium của hệ điều hành). KBrowser mượn nhân WebKit của Mint nên vỏ app rất nhẹ. Repo public: github.com/kevinkieu/KBrowser. Chủ dự án: Kevin ("sếp"). Ngôn ngữ giao diện và tài liệu: tiếng Việt. Chú thích trong code: tiếng Anh.

## Lõi công nghệ

- **Python 3.12 + GTK3 + WebKit2GTK 4.1** qua PyGObject (`gi.repository`). Không phụ thuộc thư viện Python ngoài. Không cài thêm gói hệ thống, không sudo.
- Nhân duyệt web là WebKit hệ thống (bản 2.52.6 trên máy chủ dự án). Hệ thống cập nhật nhân, app không tự mang nhân.
- Toàn bộ app nằm trong **một file `kbrowser.py`** (khoảng 2.900 dòng). `test_store.py`, `test_completion.py`, `test_filter.py`, `test_downloads.py`, `test_suspension.py` là test không cần giao diện. `filters.json` là bộ lọc quảng cáo EasyList đã chuyển đổi, `tools/build_filter.py` là công cụ cập nhật nó. CI GitHub Actions (`.github/workflows/ci.yml`) tự chạy cả năm test mỗi lần đẩy lên main. `kbrowser.svg/png` là icon chữ K tím; `kbrowser.desktop.in` (mẫu) + `install.sh` tạo lối tắt Menu theo đường dẫn thật của repo, không hardcode; `LICENSE` là MIT; `docs/screenshot.png` là ảnh chụp màn hình thật.
- Chạy: `python3 kbrowser.py` (nhận URL làm tham số, `--no-restore` bỏ khôi phục tab, `--check` in phiên bản rồi thoát, `--version`). App chạy single-instance (Gtk.Application, `APP_ID = io.github.kevinkieu.KBrowser`): chạy lại khi đã mở thì URL được mở thành tab mới trong cửa sổ hiện có và cửa sổ được đưa lên trước, không tạo tiến trình thứ hai; chạy lại không có URL thì chỉ đưa cửa sổ hiện có lên trước. `--check`/`--version` vẫn headless, thoát ngay, không phụ thuộc display hay phiên đang chạy.
- Dữ liệu người dùng nằm NGOÀI repo: `~/.local/share/kbrowser/` (cookies.sqlite, tabs.json, settings.json, history.json, bookmarks.json, downloads.json, content-filters/) và đệm ở `~/.cache/kbrowser/`. Không bao giờ đưa dữ liệu này vào git.

## Tính năng đã có (đều đã kiểm chứng, phần lớn sếp đã test tay)

1. **Tab**: nhiều tab, mỗi tab một WebView riêng; nhãn tab có favicon + tiêu đề + nút đóng; đóng tab cuối mở tab trang chủ mới; khôi phục tab cũ từ tabs.json khi mở lại.
2. **Thanh địa chỉ kiêm tìm kiếm**: miền trần tự thêm `https://`; `localhost`/IP nội bộ giữ `http://` (máy chủ nhà); cụm từ có khoảng trắng hoặc không có dấu chấm thì tìm Google. Gợi ý khi gõ từ lịch sử + dấu trang (dấu trang trước kèm ⭐, tối đa 8 dòng, hiện tiêu đề kèm URL, mũi tên/Enter/Esc).
3. **Phím tắt**: Ctrl+T tab mới, Ctrl+W đóng tab, Ctrl+Tab/Ctrl+Shift+Tab chuyển tab, Ctrl+L thanh địa chỉ, Ctrl+R/F5 tải lại, Alt+←/→ lùi/tiến, Ctrl+±/0 phóng to, Ctrl+F tìm trong trang, Ctrl+D dấu trang, Ctrl+H lịch sử, Ctrl+Shift+T tab riêng, Ctrl+Shift+Z khôi phục tab đã đóng, Ctrl+J danh sách tải xuống.
4. **Phiên đăng nhập bền**: WebsiteDataManager không ephemeral, cookie lưu sqlite xuống ổ cứng, đóng mở lại vẫn đăng nhập; chặn cookie bên thứ ba. Chủ dự án không đăng nhập tài khoản mua hàng/nhạy cảm trong KBrowser.
5. **Chặn quảng cáo**: bộ lọc gốc WebKit (`UserContentFilterStore`) nạp `filters.json` — EasyList + EasyPrivacy chuyển đổi, 14.369 quy tắc (7.764 chặn, 1.605 ngoại lệ, 5.000 ẩn khung quảng cáo), gồm 5 đường dẫn quảng cáo của youtube.com (pagead, ptracking, api/stats/ads, get_midroll_info, ad_break). Cập nhật danh sách bằng `python3 tools/build_filter.py` rồi mở lại KBrowser. `FILTER_IDENTIFIER` tự tính từ SHA-256 rút gọn của nội dung `filters.json` (hoặc danh sách nhúng khi file thiếu/hỏng), nên đổi danh sách thì bản đệm WebKit tự biên dịch lại đúng một lần, KHÔNG cần tăng `FILTER_VERSION` tay (hằng số này đã bỏ). File thiếu/hỏng thì quay về danh sách miền nhúng sẵn. Nút bật/tắt trên thanh công cụ, lưu settings.json, mặc định bật. KHÔNG chặn youtube.com, ytimg.com, googlevideo.com, google.com, gstatic.com, googleapis.com, github.com, githubusercontent.com. **Tự động thu gọn khung quảng cáo trống** (collapse blank ad containers) bằng CSS user style sheet — áp dụng selector phổ biến như `ins.adsbygoogle`, `[id^="google_ads"]`, `[class*="ad-container"]`, iframe quảng cáo; không áp dụng trên youtube.com, github.com, google.com; chỉ hoạt động khi bật chặn quảng cáo.
6. **Tua quảng cáo YouTube**: mã JavaScript chèn vào trang youtube.com (UserScript, cuối trang, khung chính): nhận diện quảng cáo bằng lớp `ad-showing` của trình phát, tắt tiếng, tua mỗi quảng cáo ĐÚNG MỘT LẦN tới trước điểm cuối 1,5 giây, tốc độ 16x khi còn xa cuối rồi về 1x để trình phát báo hết quảng cáo, tự bấm Bỏ qua, ẩn khung quảng cáo chồng. Xem mục "Quyết định không được đổi ngược".
7. **Dấu trang**: Ctrl+D/nút sao, thanh dấu trang dưới thanh công cụ (bấm mở tab hiện tại, chuột giữa/Ctrl+bấm mở tab mới, chuột phải mở tab mới/xóa, tràn thì có nút »), trang chủ hiện tối đa 9 dấu trang. Lưu bookmarks.json (chỉ tạo khi có dấu trang đầu tiên).
8. **Lịch sử**: tối đa 500 mục, mới nhất trước, gộp trùng liên tiếp, chỉ ghi khi tải thành công, bỏ qua trang lỗi/about:blank/trang chủ. Ctrl+H mở hộp thoại tìm kiếm/xóa từng mục/xóa hết có xác nhận.
9. **Tab riêng tự đóng** (kiểu Ember của Madify nhưng sếp chọn biến thể): Ctrl+Shift+T hoặc nút thanh công cụ, chọn 5/15/30/60 phút (mặc định 15). **Không đụng mới đóng**: tương tác với tab (chuyển tới, tải trang, bấm chuột, gõ phím, cuộn, điều hướng từ thanh địa chỉ) thì đồng hồ đếm lại từ đầu. Dữ liệu ephemeral (cookie chỉ trong RAM, chết theo tab), không ghi lịch sử, không lưu khôi phục phiên, không lọt vào gợi ý địa chỉ. Nhãn tab có 🔒, rê chuột thấy thời gian còn lại. Chặn quảng cáo vẫn áp dụng.
10. **Tải file** về ~/Downloads, không ghi đè (thêm hậu tố số), báo tiến độ/hoàn thành/lỗi trên thanh trạng thái. Ghi nhận cả thành công và thất bại vào `downloads.json` (tối đa 100 bản ghi, mới nhất trước).
11. **Danh sách tải xuống**: Ctrl+J mở dialog liệt kê file đã tải, kích thước, thời gian, trạng thái. Hành động: mở file (xdg-open), mở thư mục, xoá mục, xoá tất cả có xác nhận. Double-click mở file.
12. **Khôi phục tab đã đóng**: Ctrl+Shift+Z hoặc nút toolbar khôi phục tab gần nhất. Stack trong memory tối đa 20 tab (không tính tab riêng và trang chủ). Empty stack: status "Không có tab nào để khôi phục".
13. **An toàn mặc định**: quyền vị trí/thông báo/camera/micro bị từ chối kèm thông báo; lỗi chứng chỉ TLS hiện hộp thoại, mặc định dừng, người dùng có thể đi tiếp cho máy chủ đó; liên kết mở cửa sổ mới thành tab mới.
14. **Trang chủ** tự dựng bằng load_html: ô tìm kiếm + lối tắt + dấu trang, không tài nguyên ngoài.
15. **Treo tab nền tiết kiệm RAM**: tab bình thường không được xem quá thời gian cấu hình (mặc định 5 phút) bị gỡ WebView, giữ URL/tiêu đề/favicon trong tab state; nhãn tab mờ/in nghiêng có `💤`; chuyển tới hoặc bấm tab treo tạo lại WebView và tải URL, thanh địa chỉ hiện URL đã lưu ngay khi chọn. Thời gian chọn qua menu ⚙ trên thanh công cụ: Tắt ngủ đông (0) / 1 / 5 (mặc định) / 15 phút, lưu `settings.json` (`suspend_minutes`), áp dụng ngay không cần khởi động lại; env `KBROWSER_SUSPEND_SECONDS` khi test vẫn ghi đè độ trễ (chỉ bật, không tắt được bằng env). Nút "Cho tab nền ngủ ngay" trong cùng menu treo ngay mọi tab nền đủ điều kiện kể cả khi đang Tắt ngủ đông. Không treo: tab hiện tại, tab riêng, tab trang chủ, tab đang phát âm thanh (`is_playing_audio()`; giới hạn: video tắt tiếng có thể bị coi là im). Tab treo vẫn đóng được, vào stack khôi phục tab đã đóng, được lưu vào `tabs.json`, không ảnh hưởng dấu trang/lịch sử. **Khôi phục phiên lười**: chỉ tab đầu tiên tải ngay, các tab còn lại bắt đầu treo. **Tắt page cache** (`set_enable_page_cache(False)`) mọi WebView (đánh đổi Lùi/Tới có thể tải lại từ mạng). **Cache đĩa**: cache model `DOCUMENT_BROWSER`, thư mục `~/.cache/kbrowser`; WebKitGTK không có API giới hạn cache theo byte nên KBrowser tự dọn file cũ lúc khởi động còn tối đa ~100 MB. **Chặn tự phát media nền**: `set_media_playback_requires_user_gesture(True)` mọi WebView, trừ youtube.com tắt yêu cầu này trong `_on_uri_changed` để YouTube tự phát như cũ (chủ máy nghe nhạc, qua quảng cáo không bấm Play); ad-skip giữ nguyên.

## Quyết định không được đổi ngược (đều đã trả giá bằng lỗi thật)

- **Danh xưng trình duyệt (User-Agent) là Safari, không phải Chrome.** Hằng số `USER_AGENT` ở đầu file. Với danh xưng Chrome, YouTube phát 30–60 giây là báo lỗi "Something went wrong" ở mọi video; đổi sang Safari thì phát trọn bài. Đã kiểm chứng bằng test tay của sếp 23/12/2026. Không đổi ngược.
- **Giải mã video bằng card màn hình giữ nguyên.** Lỗi YouTube không phải do giải mã phần cứng; tắt nó không cứu được gì.
- **Tua quảng cáo YouTube chỉ một lần mỗi quảng cáo.** Bản đầu cứ nửa giây kéo quảng cáo về sát điểm cuối lặp lại làm trình phát treo đen không báo hết quảng cáo. Chỉ nhận diện quảng cáo bằng lớp `ad-showing` (phần tử `.ytp-ad-module` tồn tại cả khi không có quảng cáo, đừng dùng nó).
- **Đồng hồ tab riêng gắn theo đối tượng tab (WebView), không theo số thứ tự tab.** Đóng một tab đứng trước làm các tab sau đổi số; gắn theo số thứ tự sẽ canh/đóng nhầm tab.
- **Miền trần vào https, localhost/IP vào http.** Kiểm tra localhost TRƯỚC khi phân tích giao thức, vì `urlparse("localhost:8765")` hiểu "localhost" là giao thức.
- **Nạp bộ lọc quảng cáo đệm phải chờ xong mới quyết biên dịch lại**, nếu không mỗi lần mở app đều biên dịch lại từ đầu.
- **Tab tạo sau khi cửa sổ đã hiện phải gọi `webview.show()`**, nếu không trang trắng và không thấy tab.
- **Cập nhật trạng thái nút sao bằng mã phải chặn handler** (cờ `_updating_star_state`), nếu không chuyển trang sẽ hiện thông báo "Đã bỏ dấu trang" sai.
- **Tab treo không được là tab hiện tại, tab riêng, tab trang chủ hay tab đang phát âm thanh**, và tab treo phải giữ URL/tiêu đề/favicon trong state để đóng tab, khôi phục tab đã đóng, lưu phiên và hiện URL trên thanh địa chỉ trước khi tải lại xong. Không đổi ngược thành treo cả tab hiện tại hay tab riêng.
- **Khôi phục phiên phải lười** (chỉ tab đầu tải ngay, tab khác dựng placeholder treo) để mở lại 4 tab không ngốn hơn 1 GB RAM.
- **Không bật lại page cache hay tự phát media nền**: page cache tắt mọi WebView; tự phát chỉ ngoại lệ youtube.com như mục 15, trang khác vẫn cần bấm.
- **Gỡ WebView khi treo phải giữ đúng thứ tự trang Notebook** (remove_page rồi insert_page placeholder cùng vị trí, giữ nguyên label_box) và khi resume phải chống đệ quy switch-page bằng cờ `_resuming_tab_idx`.
- README phải khớp tính năng thật. Đã có lần README ghi tính năng chưa làm như đã có; kiểm chứng phải đối chiếu README với code.

## Giới hạn đã biết (ghi trung thực, đừng hứa hơn)

- Không có tiện ích mở rộng Chrome/Firefox. Không phát video DRM (Netflix...) vì WebKitGTK thiếu Widevine. Passkey gần như không dùng được.
- Chặn quảng cáo là bản chuyển đổi rút gọn của EasyList + EasyPrivacy (14.369 quy tắc), quy tắc biểu thức phức tạp WebKit không diễn đạt được bị bỏ qua nên không phủ toàn bộ như uBlock Origin; quảng cáo trong luồng video YouTube chỉ tua/bỏ qua được, không gỡ khỏi luồng.
- **Thu gọn khung quảng cáo trống** không đảm bảo phủ mọi site; nếu một site vẫn chừa khoảng trắng, đó là do selector chưa khớp.
- **Treo tab nền** nhận diện media đang phát bằng `WebKitWebView.is_playing_audio()`; API chỉ báo âm thanh nên video đang phát nhưng tắt tiếng vẫn có thể bị treo, và tab chưa bấm play thì bị treo bình thường. WebKitGTK không có API chặn dung lượng cache theo byte; KBrowser chỉ dọn cache cũ còn ~100 MB lúc khởi động.
- **RAM tab YouTube khi phát lâu** chủ yếu là heap JavaScript (JavaScriptCore), không phải media: đo thực tế trên máy chủ, renderer YouTube đạt ~925 MiB PSS (RSS ~1046 MiB), trong đó ~686 MiB là anonymous memory (heap JS, PrivateDirty), còn thư viện media/GStreamer chỉ ~2 MiB; GPU cao (~2,5 GiB) đến từ giải mã video/phối cảnh phần cứng. WebKitGTK **không có** setting nào giới hạn heap JS hay buffer media; `hardware_acceleration_policy ON_DEMAND` trong bản 2.52.6 thực tế không có hiệu lực (đặt ON_DEMAND rồi đọc lại vẫn ra ALWAYS), còn `NEVER` buộc giải mã mềm (tốn CPU, tăng RAM hệ thống, rủi ro phát mượt). Vì vậy không giảm được RAM renderer bằng WebKit2.Settings; cách giảm thiểu thực tế là tải lại tab để reset heap, hoặc thử `enable_webgl=False` (chưa kiểm chứng không vỡ YouTube, và là bỏ khả năng toàn cục).
- Chưa có quản lý mật khẩu/tự điền (lát lớn còn lại của bản Mint).
- Chưa kiểm chứng tay đầy đủ: đăng nhập giữ phiên sau đóng/mở, gõ tiếng Việt fcitx5, tải file, dấu trang/tab riêng trên máy thật.

## Lộ trình

1. Hoàn thiện bản Mint trước: sếp test tay, sửa lỗi phát sinh, quản lý mật khẩu nếu sếp muốn.
2. Sau đó mới làm bản APK Android (Kotlin + WebView hệ thống, vỏ mỏng). Code Python không bê qua được, chỉ bê tính năng và danh sách chặn quảng cáo. Lưu ý: đăng nhập Google trong WebView thường bị Google chặn; YouTube có thể ép mở app, phải chặn và test thật.

## Luật làm việc cho model/agent

- Đọc file này trước khi sửa. Sửa đúng lát được giao, không tự mở rộng phạm vi.
- **Làm xong báo cáo kết quả, KHÔNG tự commit/push.** Sếp duyệt mới commit. Thông điệp commit tiếng Việt.
- Kiểm chứng thật trước khi báo xong, không chỉ kiểm tra cú pháp: `python3 -m py_compile kbrowser.py`, `python3 kbrowser.py --check`, `python3 test_store.py`, `python3 test_completion.py`, `python3 test_filter.py`, `python3 test_downloads.py`, `python3 test_suspension.py`, và mở giao diện thật `DISPLAY=:0 timeout 12 python3 -u kbrowser.py --no-restore https://example.com` (sống tới hết giờ, mã thoát 124, không traceback), tương tự một URL YouTube. Test giao diện cần `DISPLAY=:0`.
- Không để tiến trình nền còn sót sau khi xong (worker, test, trình duyệt thử). Tắt hết.
- Không cài gói, không sudo, không đưa key/mật khẩu/token vào code hay tài liệu.
- Báo cáo mặc định tiếng Anh; tài liệu trong dự án (README, file này) tiếng Việt.



## Bộ lọc quảng cáo EasyList

Chặn quảng cáo dùng danh sách EasyList + EasyPrivacy chuyển đổi sang định dạng bộ lọc WebKit, lưu ở `filters.json` (14.369 quy tắc: 7.764 chặn, 1.605 ngoại lệ, 5.000 ẩn khung quảng cáo). Quy tắc biểu thức phức tạp mà WebKit không diễn đạt được bị bỏ qua, nên không phủ toàn bộ EasyList như uBlock Origin. Cập nhật danh sách: chạy `python3 tools/build_filter.py` rồi mở lại KBrowser để biên dịch lại bản đệm (không cần tăng `FILTER_VERSION` tay nữa). Nếu `filters.json` thiếu hoặc hỏng, trình duyệt tự quay về danh sách miền nhúng sẵn.
