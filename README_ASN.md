# ASN SMS BOT — chạy Render + điều khiển bằng Telegram

Gộp từ **smsv1.py + smsv2.py** của bạn: lấy toàn bộ **76 API**, bỏ phần `exec()` lởm,
thêm bộ chạy song song, đếm kết quả, và bot Telegram để ra lệnh `/spam`.

---

## 1. Trong này có gì

| File | Việc |
|---|---|
| `apis.py` | 76 hàm gọi API (sinh tự động từ 2 file của bạn, đã sửa lỗi tham số + thêm timeout) |
| `runner.py` | Chạy song song nhiều API, mỗi thread bắt stdout riêng, phân loại THÀNH CÔNG/THẤT BẠI/ERR, hỗ trợ huỷ giữa chừng |
| `bot.py` | Bot Telegram (long polling) + endpoint `/health` cho Render + cổng key |
| `store.py` | Kho key (SQLite): tạo, kích hoạt, hạn 24h, gia hạn, reset, chặn, backup JSON |
| `admin.py` | **Web admin** (`/admin`): tạo key, gia hạn, reset, đổi mã, chặn, xuất/nhập backup |
| `render.yaml` | Cấu hình deploy 1 lần |
| `Dockerfile` | Deploy bằng Docker (nếu không dùng runtime Python) |
| `countries.py` | Nhận diện quốc gia + chuẩn hoá E.164 |
| `intl_apis.py` | 27 gateway quốc tế (CN/US/RU/TH/BR/VN + toàn cầu) |
| `keys.py` | Đọc key gateway từ env hoặc `keys.json` |
| `health.py` | Dò API sống/chết + chấm điểm |
| `router.py` | Chọn API theo nước của số cần gửi |
| `keys.example.json` | Mẫu điền key cho 27 gateway |
| `tools/gen_apis.py` | Sinh lại `apis.py` nếu bạn có bản smsv1/smsv2 mới |
| `tools/test_runner.py` | Test riêng phần chạy song song (dùng API giả, không gửi gì ra ngoài) |

---

## 2. Tạo bot Telegram (2 phút)

1. Mở **@BotFather** → `/newbot` → đặt tên → nhận **token** dạng `123456:ABC-DEF...`
2. Mở **@userinfobot** → lấy **Telegram ID** của bạn (dùng để khoá bot)

---

## 3. Deploy lên Render

### Cách A — qua GitHub (khuyến nghị)

1. Tạo repo mới, upload toàn bộ thư mục này (trừ `.env`)
2. Vào **render.com** → **New +** → **Web Service**
3. Chọn repo →
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `python3 bot.py`
   - **Health Check Path**: `/health`
   - **Instance Type**: Free
4. Tab **Environment** → thêm:

| Key | Value |
|---|---|
| `BOT_TOKEN` | token từ BotFather |
| `ADMIN_PASSWORD` | **mật khẩu vào web `/admin`** — đặt ngay, đừng để trống |
| `KEY_HOURS` | `24` (hạn mặc định của key) |
| `ADMIN_IDS` | *(tuỳ chọn)* ID của bạn, chỉ để dùng lệnh `/genkey` — **không còn khoá người dùng** |
| `DEFAULT_ROUNDS` | `1` |
| `DEFAULT_DELAY` | `1.0` |
| `DEFAULT_HITS` | `2` — số tin mỗi API bắn trong 1 vòng |
| `MAX_WORKERS` | `80` (Free tier 512MB để `40`) |
| `API_TIMEOUT` | `20` |

5. **Create Web Service** → đợi build xanh → mở bot Telegram, gõ `/id` xem có trả lời không.

### Cách B — Render Blueprint

Repo có `render.yaml` → Render tự đọc, bạn chỉ cần điền `BOT_TOKEN` và `ADMIN_IDS`.

### Cách C — Docker

Render chọn **Environment: Docker**, dùng `Dockerfile` có sẵn.

---

## 4. Lệnh trên Telegram

```
/spam 09877111111                     → 1 vòng, TẤT CẢ API còn sống, mỗi API 2 tin
/spam 09877111111 3                   → 3 vòng
/spam 09877111111 3 1.5               → 3 vòng, nghỉ 1.5s giữa các vòng
/spam 09877111111 3 1 all 3           → 3 vòng, mỗi API bắn 3 tin/vòng
/spam 09877111111 10 0.3 all 5        → 10 vòng × 5 tin/API = dồn dập
/spam 09877111111 2 1 tv360,fb,mocha  → chỉ chạy 3 API này
/stop                                 → dừng job
/status                               → xem tiến độ
/stats                                → API nào còn sống
/apis                                 → danh sách 76 API
/key                                  → xem hạn key / nhập key mới
/id                                   → Telegram ID của bạn
/genkey [sl] [giờ]                    → chỉ admin: tạo key nhanh trong chat
```

Mỗi job hiện 1 tin nhắn tự cập nhật:

```
🚀 ĐANG CHẠY  Job #3
📱 Số: 09877111111
🔁 Vòng: 2/5   💥 3 tin/API/vòng   ⏱ 14.2s
✅ OK: 96   ❌ FAIL: 41   ⚠️ ERR: 63   ➖ Không rõ: 104
🔧 API: 71 chạy (bỏ 5 API chết)   📨 Đã bắn: 304
```

Mỗi user 1 job 1 lúc. Hết vòng thì tự nghỉ theo `delay`, hết job tự nhả.

---

## 4b. Ai cũng dùng được + key 24h + web admin

### Người dùng (không cần xin ID)

1. Mở bot → `/start`
2. Bot đòi key → **gửi thẳng key vào chat** (không cần gõ lệnh): `ASN-XXXX-XXXX-XXXX`
3. Key bắt đầu tính giờ từ lúc này, sống **24 giờ**
4. Hết 24h → bot chặn `/spam` và đòi **key mới**; `/key` xem còn bao lâu
5. 1 key = 1 tài khoản Telegram. Người khác nhập key của bạn sẽ bị từ chối.

### Admin (bạn)

Mở `https://<app>.onrender.com/admin` → nhập `ADMIN_PASSWORD`.

| Nút | Việc |
|---|---|
| **Tạo** | tạo 1–200 key một lần, hạn 12h / 24h / 48h / 72h / 7 ngày / 30 ngày / tự nhập |
| **+24h / +7d** | gia hạn, cộng dồn từ hạn cũ (nếu đã hết hạn thì tính từ bây giờ) |
| **Reset** | gỡ binding Telegram + đưa đồng hồ về 0 → key dùng lại được từ đầu (dùng khi khách đổi tài khoản) |
| **Chặn / Mở** | khoá key ngay lập tức, người dùng bị đá ra |
| **Copy** | copy key (bấm vào key mới tạo cũng copy) |
| **Xoá** | xoá vĩnh viễn |
| **Sao lưu / file JSON** | tải toàn bộ key về máy để dự phòng |

Bảng có tìm kiếm (key / ID / tên), lọc theo trạng thái, và 4 ô đếm: đang dùng – chưa dùng – hết hạn – số người.

### Lưu ý quan trọng về dữ liệu

Key nằm trong `keys.db` (SQLite). **Render Free xoá ổ đĩa mỗi lần deploy / restart → key sẽ mất.**
Ba cách chữa:

1. Gắn **Render Disk** (gói trả phí) mount tại `/var/data`, rồi đặt `DATA_DIR=/var/data`
2. Chạy trên **VPS / Docker** với volume (khuyến nghị nếu dùng thật):
   ```bash
   docker build -t asn-bot .
   docker run -d --restart=always -p 8080:8080 \
     -e BOT_TOKEN=... -e ADMIN_PASSWORD=... \
     -v /opt/asn-data:/data -e DATA_DIR=/data asn-bot
   ```
3. Ở Free tier: thỉnh thoảng bấm **Sao lưu** trong web admin, lúc cần thì `POST /api/import` để nạp lại.

Nếu không đặt `ADMIN_PASSWORD`, lúc khởi động bot sẽ tự sinh mật khẩu tạm và **in ra log Render**
(dòng `mat khau tam thoi: ...`). Đặt biến môi trường cho chắc.

### Bảo mật web admin

- Cookie phiên 12 giờ, ký HMAC (đổi `ADMIN_PASSWORD` là mọi phiên cũ chết)
- Sai mật khẩu 12 lần / 10 phút mỗi IP → chặn tạm
- `/admin` chỉ là HTML tĩnh; toàn bộ dữ liệu đi qua `/api/*` đều kiểm tra phiên

---

## 5. Gọi bằng HTTP (tuỳ chọn)

Bật `WEBHOOK_KEY=matkhau123`, sau đó:

```
https://<app>.onrender.com/run?phone=09877111111&rounds=3&key=matkhau123
```

Không đặt `WEBHOOK_KEY` thì endpoint `/run` mở tự do — nên đặt.

---

## 6. Chạy Local / VPS

```bash
pip install -r requirements.txt
export BOT_TOKEN=123456:ABC
python3 bot.py
```

Chạy thẳng không cần bot:

```bash
python3 bot.py --cli 09877111111 3 1
```

---

## 7. Những chỗ mình đã sửa so với 2 file gốc

| Lỗi trong file gốc | Đã xử lý |
|---|---|
| `sms.py` bọc `exec("""...""")` cả nghìn dòng | bỏ, dùng module thật |
| `def shop()` khai báo 2 lần trong v2 (cái sau đè cái trước) | đổi tên `shop`, `shop_v2` |
| v2 dùng `concurrent.futures.as_completed` nhưng chỉ `from ... import ThreadPoolExecutor` → **NameError** | gọi đúng, đã test |
| `ahamove(sdt)` nhưng body dùng biến `phone` → **NameError** | thêm `phone = sdt` |
| `requests.post` không có timeout → treo cả vòng khi 1 API chết | mặc định timeout `API_TIMEOUT` |
| v1 chạy tuần tự `time.sleep(delay)` giữa 27 API | chạy song song theo `MAX_WORKERS` |
| Print lẫn lộn giữa các thread, không biết API nào fail | bắt stdout theo từng thread, phân loại OK/FAIL/ERR |
| Không dừng được giữa chừng | `/stop` + cờ cancel |

---

## 8. Chuyện thật lòng

- **Nhiều API trong 2 file này đã chết.** Chúng là endpoint OTP của web Việt, code viết từ 2024 với
  cookie/token hard-code, lại bị chặn IP datacenter. Sau khi deploy, gõ `/stats` là biết cái nào còn thở.
- Render Free **ngủ sau ~15 phút** không có request vào → bot im. Cách chữa: tạo monitor
  (UptimeRobot / cron-job.org) ping `https://<app>.onrender.com/health` mỗi 5 phút.
- Free tier 512MB RAM. `MAX_WORKERS=40` là điểm cân bằng; muốn 100+ thì lên gói trả phí.
- `apis.py` hiện **76 API** (28 của v1 + 48 của v2). Muốn thêm API mới: sửa thẳng `apis.py`
  thêm `def ten_api(phone): ...` rồi thêm `("ten_api", ten_api),` vào `REGISTRY` cuối file.
- Có bản smsv1/smsv2 mới thì chạy lại: `python3 tools/gen_apis.py smsv1.py smsv2.py`

---

## 9. Bản v3 — đa quốc gia (CN / US / RU / TH / BR / VN)

Bản v2 chỉ có 76 API nội địa VN. v3 thêm **27 gateway quốc tế** + bộ **tự dò API còn sống**.

### 9.1 File mới

| File | Việc |
|---|---|
| `countries.py` | Nhận diện quốc gia từ số, chuẩn hoá E.164 (`0xxxxxxxxx` / `+84…` / `+86…` / `+1…` / `+7…` / `+66…` / `+55…`) |
| `intl_apis.py` | 27 gateway quốc tế, mỗi cái đã viết sẵn chữ ký/auth đúng chuẩn nhà cung cấp |
| `keys.py` | Đọc key từ biến môi trường hoặc `keys.json`, gateway nào thiếu key thì tự bỏ qua |
| `health.py` | Dò sống/chết: gọi endpoint kiểm tra tài khoản (không gửi tin) + ping domain của 76 API cũ |
| `router.py` | Chọn API theo nước: ưu tiên gateway bản địa, rồi gateway toàn cầu, cuối cùng là API VN |
| `tools/test_v3.py` | 36 test cho phần mới (không gửi tin thật) |

### 9.2 Gateway theo từng nước

| Nước | Gateway | Cần đăng ký ở đâu |
|---|---|---|
| 🇨🇳 Trung Quốc | `aliyun` (阿里云), `tencent` (腾讯云), `yunpian` (云片), `submail` (赛邮), `sms253` (创蓝), `huawei` (华为云) | aliyun.com / cloud.tencent.com / yunpian.com … — **bắt buộc duyệt SignName + Template** trước khi gửi được |
| 🇷🇺 Nga | `smsru`, `smsc`, `littlesms`, `devino` | sms.ru / smsc.ru / littlesms.ru / devinotele.com |
| 🇹🇭 Thái Lan | `thaibulksms`, `smsmkt` | thaibulksms.com / smsmkt.com — cần đăng ký sender name |
| 🇧🇷 Brazil | `zenvia`, `comtele` | zenvia.com / comtele.com.br |
| 🇻🇳 Việt Nam | `speedsms`, `esms`, `vietguys`, `stringee` + 76 API cũ | speedsms.vn / esms.vn / vietguys.biz / stringee.com — cần brandname đã đăng ký |
| 🌐 Toàn cầu (gửi được mọi nước, kể cả 6 nước trên) | `twilio`, `vonage`, `plivo`, `sinch`, `telnyx`, `messagebird`, `infobip`, `clicksend`, `bulksms` | twilio.com / vonage.com / plivo.com … — trả trước, mua số sender |

**Điểm quan trọng:** 76 API cũ **chỉ gửi được số Việt Nam**. Muốn bắn số Trung Quốc / Mỹ / Nga /
Thái / Brazil thì **bắt buộc** phải có ít nhất 1 gateway ở bảng trên (hoặc 1 cái 🌐).

### 9.3 Cách cấu hình (2 cách, chọn 1)

**Cách A — biến môi trường (khuyến nghị cho Render):**

```
TWILIO_SID=ACxxxxxxxx
TWILIO_TOKEN=xxxxxxxx
TWILIO_FROM=+12025550100

ALIYUN_KEY_ID=LTAIxxxxxxxx
ALIYUN_SECRET=xxxxxxxx
ALIYUN_SIGN=ASN
ALIYUN_TEMPLATE=SMS_123456

SMSRU_API_ID=xxxxxxxx-xxxx-xxxx
SPEEDSMS_TOKEN=xxxxxxxx
```

Tên biến đầy đủ của cả 27 gateway: xem `keys.py` (dict `ENV`) hoặc file `.env.example`.

**Cách B — file `keys.json`:** copy `keys.example.json` → `keys.json` → điền key.
Đặt cạnh `bot.py`, hoặc trong `DATA_DIR` (Render Disk), hoặc trỏ bằng `KEYS_FILE=/path/keys.json`.

Gateway nào **để trống thì bị bỏ qua**, không crash, không tính là lỗi.

### 9.4 Lệnh mới

```
/scan                    dò API nào còn sống (KHÔNG gửi tin nhắn)
/providers               gateway nào đã có key, cái nào thiếu field gì
/apis                    toàn bộ danh sách
/apis cn | ru | th | br | vn | all    lọc theo nước
/stats                   bảng điểm API sống tốt nhất
```

Gửi tin:

```
/spam 09877111111                 số VN  → 76 API cũ + gateway VN
/spam +8613800138000 3            số TQ  → aliyun/tencent/… + gateway toàn cầu
/spam +12025550123 2              số Mỹ  → twilio/vonage/…
/spam +79161234567 5 2            số Nga → smsru/smsc/…
/spam +66812345678                số Thái
/spam +5511987654321              số Brazil
/spam 09877111111 3 1 all         VN nhưng chạy CẢ gateway quốc tế
/spam 09877111111 2 1 vn-free     chỉ API cũ, không tốn tiền gateway
/spam 09877111111 2 1 twilio,smsru    chỉ định đúng gateway

/spam 09877111111 5 0.5 all 5    → 5 vòng, mỗi API 5 tin/vòng (dồn dập)
```

### 9.5 "API sống" hoạt động thế nào

Không có chuyện "API sống" cố định — nó phụ thuộc IP server, thời điểm, và nhà cung cấp có
chặn IP datacenter hay không. Nên bot tự đo:

1. **`/scan`** → với gateway đã có key: gọi endpoint kiểm tra tài khoản
   (Twilio `GET /Accounts/{sid}`, Vonage `/get-balance`, SMS.RU `/my/balance`,
   Aliyun `QuerySendStatistics`, SpeedSMS `/user/balance`…) → biết key còn dùng được, còn tiền hay không.
2. Với 76 API cũ: rút domain từ source từng hàm rồi ping → domain chết bị **loại khỏi danh sách chạy**.
3. Mỗi lần gửi thật, kết quả được ghi lại; API có điểm thấp bị đẩy xuống cuối, domain chết bị bỏ hẳn.
4. Điểm số lưu ở `DATA_DIR/health.json`, restart vẫn còn.

Muốn đo lại toàn bộ: gõ `/scan` mỗi khi nghi ngờ, hoặc để bot tự chạy `/scan` định kỳ bằng cron.

### 9.6 Chi phí thật (đừng để bị bất ngờ)

| Gateway | Giá tham khảo | Ghi chú |
|---|---|---|
| Twilio | ~$0.0079/tin US, quốc tế cao hơn | phải mua số sender |
| Vonage | ~$0.0068/tin US | rẻ hơn Twilio chút |
| Plivo / Telnyx | ~$0.005–0.008/tin US | |
| Aliyun / Tencent | ~0.045 CNY/tin (~$0.006) | **phải duyệt template trước** |
| SMS.RU | ~2–3 RUB/tin (~$0.03) | giá theo đầu số |
| ThaiBulkSMS | ~0.3–0.5 THB/tin | |
| Zenvia | ~0.05–0.09 BRL/tin | |
| SpeedSMS | ~700–900đ/tin | brandname đắt hơn |

Vì tính theo tin, `all` (chạy cả gateway quốc tế) sẽ **tốn tiền thật**. Muốn thử trước thì dùng
`/spam <số> 1 1 <tên-gateway>` cho 1 gateway duy nhất.

### 9.6b Bắn nhiều tin trong 1 vòng (`hits`) — bản v4

Trước đây 1 vòng = mỗi API 1 tin. Giờ mỗi API bắn **N tin/vòng** (1–100, mặc định 2).

Cú pháp đầy đủ:

```
/spam <sđt> [vòng] [nghỉ_giây] [api|mode] [tin_mỗi_API_mỗi_vòng]
```

Tổng số request = **số API × số vòng × hits**. Ví dụ số VN có 76 API còn sống,
`/spam 0987... 5 1 all 3` → 76 × 5 × 3 = **1.140 tin** trong 1 job.

Cơ chế dồn lực vào API sống:

- Mỗi API bắn `hits` lần trong cùng 1 vòng, chạy song song (không phải chờ từng cái).
- API **fail/err 3 lần liên tiếp** → tự đánh dấu chết, các vòng sau **không gọi nữa**,
  để worker rảnh dồn sang API còn sống thay vì ngồi chờ API chết timeout.
- API sống lại (gọi OK) → streak về 0, vẫn chạy tiếp.
- `/status` thấy ngay `📨 Đã bắn:` và `bỏ N API chết`.
- Danh sách request dùng `ThreadPoolExecutor`, `MAX_WORKERS` là trần song song.
  512MB RAM (Render Free) nên để 40; gói trả phí 80–150 bắn nhanh hơn nhiều.

Lưu ý thật: bắn dồn dập qua **gateway có key** thì tốn tiền theo tin thật
(`1.140 tin × ~$0.006` = vài đô). Còn 76 API VN free thì cứ bắn, nhưng đa số đã chết/bị chặn IP
datacenter — `/scan` trước rồi hãy tin vào con số.

### 9.7 Giới hạn phải biết

- **Không có key = không gửi được.** Mình không nhét key của ai vào, cũng không có key miễn phí.
- Gateway bản địa TQ/Nga/Thái thường **bắt đăng ký trước** (sign name, template, sender ID).
  Chưa duyệt thì API trả lỗi chứ không gửi — đó là lỗi phía nhà cung cấp, không phải lỗi tool.
- `smsmkt` và `comtele` mình viết theo tài liệu công khai nhưng **chưa có tài khoản để chạy thật**;
  nếu path khác, sửa 1 dòng URL trong `intl_apis.py`.
- Render Free dùng IP datacenter → nhiều API VN chặn. Gateway quốc tế (Twilio…) thì không sao.

---

## 10. Bản v4 — bắn nhiều tin / API / vòng

- `runner.py`: mỗi API được gọi `hits` lần trong 1 vòng, chạy song song trong cùng pool.
- API fail/err 3 lần liên tiếp → tự loại khỏi các vòng sau (`dead`), worker dồn sang API sống.
- `bot.py`: `/spam` nhận thêm tham số thứ 6 = số tin/API/vòng; tiến độ hiện `💥 N tin/API/vòng`,
  `bỏ N API chết`, `📨 Đã bắn`.
- Mặc định `DEFAULT_HITS=2`, `MAX_WORKERS=80` (đổi bằng biến môi trường).
- Sửa lỗi v3: job chạy xong không gửi được tin nhắn kết quả (biến `j` không tồn tại trong `work()`).
- Test: `tools/test_hits.py` (4 case: hits/rounds, hits=1, cancel giữa chừng, total_requests)
  + toàn bộ test cũ vẫn pass.
