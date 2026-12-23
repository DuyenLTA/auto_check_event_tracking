# Auto Check Event Tracking

Đối chiếu **event Firebase Analytics app Android thật bắn ra** với **bảng spec event tracking**, ra report pass/fail và note rõ sai ở đâu.

📋 **[Sổ tay cho team](https://claude.ai/code/artifact/429439ba-4eb4-4a7a-8c46-d307dd964afb)**
— bản hướng dẫn ngắn cho người mới: cài đặt, ba bước chạy, cách đọc report,
cạm bẫy và lỗi thường gặp. Đọc trang đó trước; README này là bản chi tiết hơn
cho người sửa code.

> Đối chiếu **UI** với design Figma/pen.dev là tool khác: [ui-spec-verifier](https://github.com/DuyenLTA/ui-spec-verifier).

## Kiểm được gì

Với mỗi dòng trong bảng spec:

| Tiêu chí | Kết luận |
|---|---|
| Event có bắn ra trong phiên ghi không | `Khớp` / `Thiếu` |
| Param spec khai mà app không gửi | `Thiếu` |
| Giá trị ngoài danh sách spec cho phép | `Sai giá trị` |
| Kiểu: spec `Number` mà app gửi chữ | `Sai kiểu` |
| App gửi param spec không khai | `Thừa param` |
| Kiểu: spec `String` mà app gửi số | `Chưa kết luận` — logcat in Long `3` và chuỗi `"3"` y hệt nhau |
| Số lần bắn | in ra ở cột *App gửi* (`bắn 2 lần: …`) — **không** chấm fail, xem dưới |

**Bắn trùng không bị chấm fail.** Một phiên ghi dài vào ra cùng một màn thì
event đó bắn lại là đúng, tool không biết bạn vào mấy lần nên không kết luận
thay bạn được. Nó in số lần bắn kèm giờ, bạn tự so với số lần mình thật sự vào
màn đó.

Chỉ chấm **event có trong bảng spec**. Event khác app bắn ra (`ad_load`,
`track_ad_request`, `screen_view`…) không được liệt kê: một phiên thật có hàng
chục event như vậy, in hết ra thì thứ cần đọc bị chìm.

## Cần gì trước khi chạy

1. **Python 3.12+** (`python3 --version`)
2. **adb** — cài Android platform-tools. Không nằm trong PATH thì:
   ```bash
   export ADB_PATH=$HOME/Android/Sdk/platform-tools/adb
   ```
3. **Điện thoại Android** bật *USB debugging*, cắm cáp, bấm **Allow** trên máy.
   Kiểm tra: `adb devices` phải hiện `device` (không phải `unauthorized`).

Không cần token gì để chấm. Chỉ khi nạp spec **bằng link Confluence** mới cần
hai biến môi trường — xem mục *Bảng spec*; dán tay thì không cần.

## Cách nó đọc được event

Bật log Firebase rồi đọc logcat:

```bash
adb shell setprop log.tag.FA-SVC VERBOSE
adb logcat -s FA-SVC:V USV_MARK:I
```

Event in ra dạng:

```
V/FA-SVC: Logging event: origin=app,name=rating_placement_viewed,
          params=Bundle[{placement_name=home, ga_event_origin(_o)=app}]
```

Ba điều đã đo trên máy thật, không phải suy luận:

- Event nằm ở tag **`FA-SVC`**, không phải `FA`. Tag `FA` in `Logging telemetry` nhưng **không kèm params**.
- `origin` phân loại nguồn: `app` (app tự gọi — phạm vi spec), `auto` (`screen_view`, `session_start`), `am` (nội bộ App Measurement).
- Param hệ thống mang tiền tố **`ga_`**, in dạng `ga_screen_class(_sc)=...`. Chúng có ở 42/42 event nên **luôn bị lọc** trước khi chấm "thừa param".

⚠️ `setprop` **không sống qua reboot**, và app phải **khởi động lại** sau khi set (property đọc lúc process start). Tool tự làm cả hai việc này mỗi lần Ghi.

## Vì sao không chia phiên theo từng bước

Bản đầu có panel đánh dấu: tester bấm nút của bước sắp làm, tool chèn một dòng
mốc `USV_MARK` vào chính logcat rồi cắt phiên thành các cửa sổ theo mốc đó.

Đã bỏ. Mốc do **tester** bấm còn event do **app** bắn, hai cái không đồng bộ
được. Đo trên máy thật: app bật màn daily checkin ngay khi mở, event
`daily_checkin_screen_view` bắn lúc `16:54:10` trong khi mốc đầu tiên bấm được
là `16:54:15` — event rơi ra ngoài mọi cửa sổ và bị báo `Thiếu`. Cùng app cùng
log, không bấm mốc thì `2 pass`, bấm mốc thì `1 pass 1 fail`. Một verdict đổi
theo thứ tự bấm nút thì không dùng được.

Nên giờ tool chấm trên **cả phiên ghi**: mất khả năng kết luận "bắn đúng lúc",
đổi lại không còn fail oan. Cơ chế mốc vẫn còn ở tầng API (`POST /event/mark`)
cho kịch bản tự động, chỉ là giao diện không dùng.

## Bảng spec

Hai cách nạp. Cột bắt buộc ở cả hai: `Event_Name`, `Params`, `Value Type`.

### Cách 1 — link Confluence (nên dùng)

Dán link trang có bảng event tracking rồi bấm *Đọc từ link*. Tool tự tìm bảng
trên trang bằng **tên cột**, không theo thứ tự — một trang thường có thêm bảng
Requirements và List Remote Key, lấy nhầm bảng là chấm sai toàn bộ.

Hơn hẳn dán tay ở chỗ **ô gộp** (`rowspan`). Bảng thật hay gộp ô Event_Name cho
nhiều dòng param; khi đó hàng thứ hai chỉ có 2 thẻ `<td>` trong khi bảng rộng 8
cột. Đếm ô theo dấu tab sẽ ra "2 cột, cần 8" và báo lỗi oan trên một bảng hoàn
toàn hợp lệ. Lấy ranh giới ô từ lưới HTML thì chuyện đó biến mất.

Cần hai biến môi trường (đặt trong `~/.bashrc`):

```bash
export CONFLUENCE_BASE_URL=https://confluence.cong-ty.vn
export CONFLUENCE_TOKEN=<personal access token>
```

Nhiều trang Confluence **không** chứa bảng mà chỉ trỏ sang Google Sheet — tool
không đọc được Sheet, lúc đó dùng cách 2.

### Cách 2 — dán TSV

Dán trực tiếp từ Excel/Google Sheet.

```
Screen Name  Event_Name               Triggered              Params          Param Description  Value Type  Value                                   Value Description
Home         rating_placement_viewed  Khi màn rating hiện    placement_name                     String      result, exit_click, app_shortcut, home  Vị trí màn rating
Home         rating_star_clicked      Khi user click rate    star_value                         Number      1,2,3,4,5                               Số sao
                                                             placement_name                     String      result, exit_click, app_shortcut, home  Vị trí
```

- Cột `Event_Name` để trống = param tiếp của event phía trên.
- Cột `Value` để trống = free-form, chỉ kiểm có mặt + kiểu.
- Cột `Triggered` là văn xuôi cho người đọc, in kèm tên event trong report — **không** chạm verdict.

**Một hàng một dòng.** Hàng sai số cột bị báo lỗi kèm số dòng chứ không tự ghép lại: ghép theo số cột làm **mất ô rỗng** ở điểm gãy và sinh ra spec sai mà không báo gì.

## Chạy

Một lệnh, chạy từ đầu đến report:

```bash
usv-check --spec <link Confluence> --package com.example.app
usv-check --spec-tsv spec.tsv --package com.example.app --flows flows/com.example.app.yaml
usv-check --spec-tsv spec.tsv --package com.example.app --serial 29301FDH2006K7
```

Lần đầu trong repo: `.venv/Scripts/python.exe -m pip install -e .` (Windows) hoặc
`.venv/bin/python -m pip install -e .`.

Tool tự làm đủ vòng: nạp spec → mở logcat (đặt `setprop` **trước** khi mở app) →
lái máy theo từng case trong file flow → cắt cửa sổ theo mốc → chấm → ghi report HTML
vào `out/`.

- **stdout chỉ đúng một dòng JSON**: `{report, generated_at, package, app_version,
  metrics, pass, fail, not_tested, cases, results}`. Tiến độ từng case đi ra stderr.
- Cắm nhiều máy mà không có `--serial` → dừng và liệt kê serial, **không chọn bừa**:
  chấm nhầm máy thì cả báo cáo nói về một máy không ai định kiểm.
- Chưa có file flow → mọi event ra `NOT_TESTED` kèm "chưa có flow", **không** FAIL.
- **Khoá máy suốt lượt** (`may_khoa.py`): `usv-check` giữ `out/.may-<serial>.lock` của repo rc-check (env `RC_CHECK_REPO`,
  mặc định `~/Desktop/check_remote_config`) từ lúc chọn máy tới hết các lần chạy lại case hụt, cùng file khoá với bot rc-check. Máy đang có
  lượt khác giữ → báo lỗi ngay (không chờ). Không thấy repo rc-check thì khoá trong `out/` của check-event (chỉ chặn được hai lượt
  check-event với nhau).

### Chạy không cần Claude — `--khong-claude`

Trên Windows, chạy đúng một lệnh trên máy đang cắm điện thoại:

```bat
chay-khong-claude.bat com.example.app "<link Confluence hoặc tên chức năng>"
```

Lệnh này tương đương `usv-check --khong-claude --package … --spec …`. So với lượt chạy qua `/check-event`:

| | Có Claude (`/check-event`) | `--khong-claude` |
|---|---|---|
| Case lái hụt | agent sửa flow rồi chạy lẻ lại | tool tự chạy lại 1 lần (`--tu-chay-lai N` để đổi) qua `--case` + `--base`, **không sửa flow** |
| Event vẫn chưa ra Khớp/Sai | băng đỏ "Lượt chưa xong", cấm publish | khối **"Cần người xem"**, report vẫn gửi đi được |
| Gửi report | Claude publish artifact | tin Discord **đính kèm file HTML** (file > 9 MB thì chỉ ghi đường dẫn local) |

Không cờ thì hành vi y như cũ. Những việc vẫn cần người (hoặc Claude) làm: ghi flow cho
app mới (`usv-record` / `/record-flow`), thêm case cho event chưa có case, sửa
selector sai, phân xử dòng Sai thời điểm theo cột Triggered của spec.

### Ghi flow — `usv-record`

Đường duy nhất sinh flow, và cố ý có người ngồi xem: `check` không bao giờ tự mò UI
để bấm (bấm loạn trên máy thật có thể mua hàng, gửi form, đăng xuất).

```bash
usv-record --package com.example.app launch
usv-record --package com.example.app dump
usv-record --package com.example.app tap --id btnResult --index 0
usv-record --package com.example.app wait-text "Widget" --timeout 10
usv-record --package com.example.app save --event widget_show --label "placement=result" --expect placement_name=result
```

`dump` in cây UI rút gọn (chỉ node bấm được hoặc có chữ, mỗi dòng kèm `index=`).
`save` nối case vào `flows/<package>.yaml`, giữ bản `.bak` trước khi ghi đè.
Format file flow: [`flows/README.md`](flows/README.md).

### Link artifact

Tool chạy ở `127.0.0.1`, không có đường tới claude.ai, nên **Claude publish** report
rồi ghi lại link:

```bash
usv-artifact --url <link artifact> --generated-at "<generated_at trong JSON>"
```

Republish cùng file giữ nguyên URL — link gửi team chỉ cần nhớ một lần.

## Thông báo Discord

Tool gửi tin vào Discord qua Webhook: cuối mỗi lượt `usv-check` (xong / chưa
xong / có dòng Sai cần tester xác nhận) và khi ghi link artifact. Gửi hỏng chỉ in
một dòng cảnh báo ra stderr, không đổi kết quả hay exit code của lượt chấm.

1. Discord: Server Settings → Integrations → Webhooks → New Webhook, chọn kênh,
   Copy Webhook URL (dạng `https://discord.com/api/webhooks/<id>/<token>`).
2. Đặt `DISCORD_WEBHOOK_URL=<url>` trong env hoặc `.env` ở thư mục chạy (xem
   `.env.example`). URL là bí mật, đừng commit.
3. `DISCORD_NOTIFY=0` để tắt hẳn (test/CI). Chưa đặt URL thì tool bỏ qua.

`usv-notify --kind stop|done|bug --title "..." --line "..." [--action "..."] [--link URL]`
gửi tay một tin (slash command dùng khi phải dừng hỏi người dùng).

## Gọi từ Python

Không cần giao diện thì dùng trực tiếp:

```python
from usv import event_check_runner, report_event_html
from usv.check_config import load
from usv.event_spec_parse import parse_paste
from usv.event_window import whole_session
from usv.fa_event_parse import parse_log

spec = parse_paste(open("spec.tsv").read())
assert not spec.errors, spec.errors

events = [e for e in parse_log(open("capture.log").read())[0] if e.from_app]
windows = whole_session(tuple(e.name for e in spec.events), events)
config = load().with_option("event_presence", "duplicate", False)
results, summary = event_check_runner.run(
    spec, windows, config, session_events=tuple(events))
open("report.html", "w", encoding="utf-8").write(
    report_event_html.build(spec, results, summary, package="com.x", quick=True))
```

## Test

Cài kèm thư viện test:

```bash
.venv/bin/python -m pip install -e ".[dev]"   # lần đầu (Windows: .venv/Scripts/python.exe)
.venv/bin/python -m pytest                    # vài giây, không cần cắm máy
```

Cả suite chạy **không cần cắm máy** — adb được thay bằng bản giả trong test.
Marker `device` để dành cho test cần điện thoại thật (`pytest -m device`,
`addopts` trong `pyproject.toml` mặc định loại chúng ra); hiện chưa có test nào
mang marker đó.

Ba việc test bắt được mà `curl` không bắt được, nên đừng bỏ:

| Kiểm | Bắt được gì |
|---|---|
| `test_skill_md_lenh_co_that.py` | lệnh nêu trong SKILL.md/README lệch với parser thật |
| `test_readme_vi_du_chay_duoc.py` | đoạn code trong README này lệch API |

## Soi nguyên nhân lỗi bằng agent (tuỳ chọn)

Tool chỉ nói được *"spec đòi X, app gửi Y"*. Câu hỏi kế tiếp — app thiếu thật,
app đổi tên event, spec cũ rồi, hay đơn giản là phiên test chưa đi tới màn đó —
phải đọc thêm trang spec và log thô mới trả lời được.

Việc đó do **agent** làm, chạy bên ngoài tool. Tool chỉ nhận kết quả và hiển thị:

```
POST /event/triage   ← agent gửi ghi chú vào (phải khớp generated_at của lượt)
GET  /event/run      ← kết quả lượt chấm, dạng JSON, CHỈ ĐỌC
GET  /event/observed ← event app THẬT SỰ bắn: bảng tên + số lần + giờ
```

Ghi chú hiện thành khối riêng dưới mỗi dòng lỗi, kèm số phiếu phản biện
(`2/3 agent đồng ý`). **Không có agent thì report y như cũ** — tool không cần
API key, không thêm thư viện.

Năm kết luận, đúng năm: `app_thieu`, `app_doi_ten`, `spec_cu`,
`chua_thao_tac`, `khong_do_duoc`.

Ba chốt chặn, vì đây là **suy luận** chứ không phải đo được:

| Chốt | Chặn điều gì |
|---|---|
| Chỉ gắn được vào dòng **đang FAIL** (chặn ở cả tầng nhận lẫn tầng vẽ) | Ghi chú trên dòng PASS làm người đọc tưởng dòng đó cũng lỗi |
| Phải khớp `generated_at` | Ghi chú lượt cũ dán vào lượt mới — sai im lặng |
| `bo_sot` luôn in ra | Soi 3/15 lỗi mà im thì report trông như đã soi hết |

Chạy bằng Claude Code: `.claude/workflows/triage-event-fail.js` — fan-out một
agent mỗi dòng lỗi, mỗi kết luận có 2 agent độc lập thử bác bỏ, quá bán mới
được ghi.

## Sinh khung case từ trang spec (tuỳ chọn)

Bảng Event tracking chỉ nói event **tên gì**. Điều kiện để nó bắn — "từ session 2
trở đi", "hiện 1 lần/1 session", "không hiện lại khi user đã bấm rate" — nằm ở
mục Requirements dưới dạng văn xuôi, và ở bảng Remote Key. Bỏ qua chúng thì case
thiếu tiền đề, và lượt chạy báo `Chưa test` hàng loạt mà không ai biết vì sao.

Đọc văn xuôi là việc của **agent**; đối chiếu lại với bảng là việc của Python:

```bash
usv-cases dump "<link Confluence>"
usv-cases check out/cases.json --url "<link>"
```

Chưa `pip install -e .` thì gọi thẳng module:
`PYTHONPATH=src .venv/bin/python -m usv.spec_cases_cli dump "<link>"`.

`dump` đổ trang ra text (đã tách mục, bảng thành TSV, ô gộp không làm lệch cột).
`check` trả exit code 0/1 — agent tự đọc kết luận của mình thì lúc nào cũng thấy
mình đúng, nên chốt chặn phải là con số.

Ba thứ `check` chặn được:

| Chặn | Vì sao |
|---|---|
| Event / param / giá trị không có trong bảng spec | Agent đọc nhầm mục khác của trang là sinh ra event không tồn tại |
| `burns_popup` mà `reset` chưa phải `pm_clear` | Spec nói đã bấm rate là popup tắt vĩnh viễn; `relaunch` không gỡ được, các case sau `Chưa test` im lặng |
| Remote key không có trong trang | Case đặt tiền đề lên một key không tồn tại thì tiền đề đó không bao giờ thành |
| Đổi remote config mà `reset` là `none` | App chỉ đọc giá trị mới lúc process start — không mở lại thì case chạy trên giá trị cũ, sai im lặng |
| `reset: none` mà không khai `sau` | Case chạy tiếp trạng thái case trước để lại; không khai thì thứ tự chạy nằm ở thứ tự dòng trong file, đổi chỗ hai dòng là case chạy trên màn khác rồi báo `Chưa test` — hỏng mà không báo lỗi |
| `sau` trỏ tới id không có, trỏ vào chính nó, hoặc tạo vòng tròn | Dây case không chạy được nhưng vẫn trông hợp lệ |
| Giá trị spec khai mà không case nào phủ | In ra **Bỏ sót**, kể cả khi rỗng — soi 3/15 mà im thì báo cáo trông như đã soi hết |

Thứ tự chạy **suy ra từ chuỗi `sau`**, không lấy theo thứ tự dòng — `check` in ra
dây đã sắp xếp. Case độc lập giữ nguyên thứ tự xuất hiện cho dễ đọc diff.

`remote_config` trong case là **tiền đề**, không phải thứ đem đi kiểm — dùng khi
trang nói rõ một vị trí bị remote key chặn. Đừng với tay tới nó khi một thao tác
trên màn hình đã đủ: đo trên máy thật, popup ở `home` tự hiện, tap **ra ngoài**
cho nó tắt rồi bấm back thì popup ở `exit_click` hiện ra — một phiên ghi, hai
cửa sổ, không đổi cấu hình gì.

Đo trên máy thật (Pixel 4, `ai.photogenerator.aivideo.aivideogenerator.aiart`
3.1.0), vì nó quyết định `reset` của cả nhóm case: `rating_star_clicked` bắn
**ngay khi chạm sao**, không đợi bấm RATE. Chạm đủ 5 sao trong **một** popup thì
ra đủ 5 giá trị `star_value`, popup vẫn còn, và phiên sau popup vẫn lên — tức
nhóm star **không cần `pm_clear`**. Chỉ nút **RATE** mới tắt popup vĩnh viễn
(spec: *"Không hiện pop-up rating khi user đã bấm rate"*), nên flow phải chạm
sao rồi dừng, đừng bấm RATE.

Khung case **không chứa `steps`**. Spec không nói nút Continue nằm ở đâu; bước bấm
phải dò trên máy thật mới biết. Chạy cả hai bước bằng workflow:
`.claude/workflows/spec-to-cases.js`.

Trang spec thường là tài liệu **SDK dùng chung** cho nhiều app, nên khung case
sinh ra xài lại được cho mọi app dùng SDK đó — chỉ `steps` mới riêng từng app.

## Cấu hình

`config/event-check-rules.yaml` — bật/tắt từng check. Sửa xong có hiệu lực ngay, không phải khởi động lại.

## Nguyên tắc

1. **`Chưa kết luận`, `Chưa test` và `Spec không khai` không bao giờ tính vào fail.** Tool chưa đo được thì không kết luận về app. Fail oan một loạt là cách nhanh nhất để tester bỏ không dùng tool nữa.
2. **Không verify được thì nói không verify được**, không pass giả.
3. Sai cú pháp config hay spec thì **báo lỗi rõ** chứ không chạy bừa — kiểu im lặng nguy hiểm hơn crash.
