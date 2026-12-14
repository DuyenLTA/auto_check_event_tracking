# CLAUDE.md — Auto Check Event Tracking

Tài liệu cho Claude Code khi làm việc trong repo này. Cập nhật tay khi trạng thái đổi.

## Đọc trước

| File | Nội dung |
|---|---|
| `SKILL.md` | Điểm vào cho agent: 2 lệnh CLI (`usv-check`, `usv-record`), quy ước chạy nền, đọc JSON ở stdout |
| `README.md` | Tài liệu đầy đủ: verdict, format bảng spec, cách đọc logcat, sinh khung case từ spec |
| `flows/README.md` | Format file flow YAML — đường đi để lái app |
| `.claude/workflows/triage-event-fail.js` | Fan-out agent soi nguyên nhân từng dòng FAIL |
| `.claude/workflows/spec-to-cases.js` | Sinh khung case từ trang spec + dò bước bấm trên máy thật |
| `.claude/commands/check-event.md` | Slash command `/check-event <pkg> <link spec>`: chạy cả lượt, publish artifact |
| `.claude/commands/record-flow.md` | Slash command `/record-flow <pkg>`: dò đường lái app rồi chốt case vào `flows/` |
| `.claude/commands/spec-cases.md` | Slash command `/spec-cases <link spec>`: sinh khung case từ trang spec |

## Ba lệnh, theo thứ tự dùng

`/spec-cases <link>` sinh khung case từ trang spec (không có `steps`) →
`/record-flow <pkg>` dò `steps` trên máy thật, chốt vào `flows/<pkg>.yaml` →
`/check-event <pkg> <link>` chấm thật rồi publish artifact.

Trang spec là tài liệu SDK dùng chung nhiều app: khung case xài lại được, chỉ
`steps` mới riêng từng app.

## Lệnh hay dùng

`<venv>` = `.venv/Scripts` trên Windows (file lệnh có đuôi `.exe`), `.venv/bin` nơi khác.

```bash
<venv>/python -m pip install -e .                   # lần đầu
usv-check --spec <link Confluence> --package <pkg>  # chạy nền, stdout = 1 dòng JSON
usv-record --package <pkg> dump                     # ghi flow
usv-cases dump "<link Confluence>"                  # spec -> text cho agent doc
usv-cases check out/cases.json --url "<link>"       # doi chieu case voi bang spec
PYTHONPATH=src <venv>/python -m pytest -q           # test (hiện 678 passed)
```

## Slash command

`.claude/commands/check-event.md` là bản nguồn, version cùng tool. Claude Code chỉ
đọc `~/.claude/commands/`, nên máy mới phải nối vào đó một lần:

```bash
ln -sf "$PWD/.claude/commands/check-event.md" ~/.claude/commands/check-event.md
ln -sf "$PWD/.claude/commands/record-flow.md" ~/.claude/commands/record-flow.md
ln -sf "$PWD/.claude/commands/spec-cases.md" ~/.claude/commands/spec-cases.md
```

Symlink chứ không copy: sửa command trong repo là máy dùng ngay, không phải copy lại
rồi quên mất bản nào mới hơn. Command mới chỉ hiện ở **phiên Claude Code mới**.

Trên Windows, `ln -sf` trong Git Bash chỉ tạo symlink thật khi bật Developer Mode
(hoặc `MSYS=winsymlinks:nativestrict`); không có thì nó copy im lặng. Copy vẫn chạy
được, nhưng sửa command trong repo sẽ **không** tự sang `~/.claude/commands/` —
phải copy lại tay sau mỗi lần sửa.

## Trạng thái git (18/09/2026)

- `main` = `4ae2ee0`, **đã push, khớp `origin/main`**. Đã fast-forward 22 commit từ
  một remote cũ (cùng root commit) — remote đó nay không còn dùng.
- Remote: `origin` (DuyenLTA/auto_check_event_tracking), `archive`
  (DuyenLTA/ui-spec-verifier — history cũ).
- Code được publish lên Test-Chill/IAA-Tester, thư mục `iaa/check-event-tool`,
  bằng git subtree.
- Plan `plans/260908-1521-event-tracking-auto-verify/`: **cả 7 phase completed**.

## Lượt chấm thật đầu tiên (18/09/2026)

App `com.nxl.aiphotocreator.aivideogenerator.texttoimage` 2.1.0 (14), Pixel 7
`29301FDH2006K7`, spec SDK Widget → **2/2 khớp**.
Artifact: https://claude.ai/artifact/2mkNh33qpZrNk9tVgKHjia

Mất 7 lượt mới ra, 4 bản sửa: `ad_close` hai bậc mẫu · mở app đúng 1 lần sau mốc ·
`wait_text` tự dọn màn chắn · ảnh bằng chứng đúng lúc. Chi tiết ở cuối
`plans/260908-1521-event-tracking-auto-verify/phase-07-driver-tu-dong-lai-app.md`.

**Bài học:** không màn nào trong app này lên đúng giờ — mọi bước ghim cứng thời gian
đều là xúc xắc. Chốt chặn phải là "thấy gì xử cái đó".

## Nguyên tắc

- Không verify được thì nói không verify được — đừng đổi thành lỗi selector.
- Chốt chặn phải là **exit code / con số**, không phải agent tự đọc kết luận của mình.
- Không mock, không fake data chỉ để CI xanh.
