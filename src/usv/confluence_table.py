"""Doc bang HTML cua Confluence thanh LUOI chu nhat.

Vi sao phai co module nay thay vi tach chuoi: bang that dung `rowspan`, nen
hang thu hai cua mot event chi co 2 the <td> trong khi bang rong 8 cot - sau o
kia bi o rowspan phia tren chiem cho. Dem o theo tung dong se ra "2 cot, can 8"
va bao loi oan tren mot bang hoan toan hop le.

Do tren trang that (SDK Widget V 1.0.0):
  - header nam trong <td><strong>, KHONG phai <th> - dung doi hoi <th>
  - o chua <p><span>..</span></p> long nhau, co ca &nbsp; va &quot;
  - bang long trong bang (muc Requirements) -> phai theo doi do sau
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

_CELL = {"td", "th"}
_SPACES = re.compile(r"\s+")

# Cot toi thieu de nhan ra "day la bang spec event", khong phai bang khac tren
# cung trang (Requirements, List Remote Key...).
# Da chuan hoa: bo gach duoi/khoang trang, ha hoa-thuong.
_MARKERS = ("eventname", "params")


def _clean(text: str) -> str:
    """Gom khoang trang, bo &nbsp; thua. Giu nguyen dau phay - danh sach gia
    tri cho phep duoc tach bang dau phay o tang tren."""
    return _SPACES.sub(" ", text.replace("\xa0", " ")).strip()


def _span(value: str | None) -> int:
    try:
        number = int((value or "1").strip())
    except ValueError:
        return 1
    return number if number > 0 else 1


class _Tables(HTMLParser):
    """Gom tung bang thanh danh sach o kem rowspan/colspan.

    Bang long nhau: moi khi gap <table> thi day mot bang moi vao ngan xep, o
    van duoc gan cho bang tren cung. Nho vay bang ngoai khong nuot o cua bang
    trong.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.done: list[list[list[tuple[str, int, int]]]] = []
        self._stack: list[list[list[tuple[str, int, int]]]] = []
        self._cell: list[str] | None = None
        self._span: tuple[int, int] = (1, 1)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._stack.append([])
            return
        if not self._stack:
            return
        if tag == "tr":
            self._stack[-1].append([])
        elif tag in _CELL:
            self._flush()
            attr = dict(attrs)
            self._span = (_span(attr.get("rowspan")), _span(attr.get("colspan")))
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in _CELL:
            self._flush()
        elif tag == "table" and self._stack:
            self._flush()
            self.done.append(self._stack.pop())

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def _flush(self) -> None:
        if self._cell is None or not self._stack:
            return
        rows = self._stack[-1]
        if not rows:                     # <td> ngoai <tr> - markup hong
            rows.append([])
        rows[-1].append((_clean("".join(self._cell)), *self._span))
        self._cell = None
        self._span = (1, 1)


# Cot cua tung PARAM (khong phai cua ca event): o gop doc o day nghia "cac param
# duoi deu mang kieu/gia tri nay", nen chu phai chay xuong. Cot Param (ten) khong
# nam trong danh sach: lap ten se thanh khai trung param.
_CARRY_HEADERS = {"paramdescription", "valuetype", "type", "value", "values",
                  "valuedescription"}


def _key(cell: str) -> str:
    return "".join(ch for ch in cell.casefold() if ch.isalnum())


def _grid(rows: list[list[tuple[str, int, int]]]) -> list[list[str]]:
    """Trai rowspan/colspan ra thanh luoi chu nhat.

    O NOI TIEP CUA rowspan o cot cap EVENT (Event_Name, Screen, Triggered) DE
    RONG, khong lap lai chu. Trong bang spec, o gop doc mang nghia "van la event
    nay" - dung y het o Event_Name de trong o ban TSV. Lap lai chu thi mot event
    bi dem thanh hai event trung ten.

    O cot cap PARAM (Value Type, Value, ...) thi nguoc lai: chu chay xuong, neu
    de rong thi param ke tiep mat kieu va thanh free-form (gia tri nao cung qua).

    `carry[cot] = (con lai bao nhieu hang, chu)` - o rowspan phu xuong cac hang
    duoi, va cac hang do khong khai lai o nao cho nhung cot ay.
    """
    carry: dict[int, tuple[int, str]] = {}
    out: list[list[str]] = []
    cont: list[list[bool]] = []
    for row in rows:
        line: list[str] = []
        flags: list[bool] = []
        pos = 0
        queue = list(row)
        while queue or any(left > 0 for left, _ in carry.values()):
            left, text = carry.get(pos, (0, ""))
            if left > 0:
                line.append(text)
                flags.append(True)
                carry[pos] = (left - 1, text)
                pos += 1
                continue
            if not queue:
                break
            text, rowspan, colspan = queue.pop(0)
            for _ in range(colspan):
                line.append(text)
                flags.append(False)
                if rowspan > 1:
                    carry[pos] = (rowspan - 1, text)
                pos += 1
        out.append(line)
        cont.append(flags)
    width = max((len(r) for r in out), default=0)
    grid = [r + [""] * (width - len(r)) for r in out]
    keep = _carry_columns(grid)
    for r, flags in enumerate(cont):
        for c, is_cont in enumerate(flags):
            if is_cont and c not in keep:
                grid[r][c] = ""
    return grid


def _carry_columns(grid: list[list[str]]) -> set[int]:
    """Cot param-level theo header (hang 1 hoac 2). Khong thay header spec thi
    khong cot nao chay chu - giu hanh vi cu cho bang la."""
    for row in grid[:2]:
        keys = [_key(cell) for cell in row]
        if all(marker in keys for marker in _MARKERS):
            return {i for i, k in enumerate(keys) if k in _CARRY_HEADERS}
    return set()


def tables_of(page_html: str) -> list[list[list[str]]]:
    """Moi bang tren trang, da trai thanh luoi chu nhat."""
    parser = _Tables()
    parser.feed(page_html)
    parser.close()
    return [_grid(rows) for rows in parser.done if rows]


def find_spec_table(page_html: str) -> list[list[str]] | None:
    """Bang spec event tren trang, hoac None neu trang khong co bang nao khop.

    Nhan dien bang CHU O HEADER chu khong theo thu tu: mot trang that con co
    bang Requirements va List Remote Key, lay nham bang la cham sai toan bo.
    """
    for grid in tables_of(page_html):
        for row in grid[:2]:      # header co the o hang 1 hoac hang 2
            keys = {"".join(ch for ch in cell.casefold() if ch.isalnum())
                    for cell in row}
            if all(marker in keys for marker in _MARKERS):
                return grid
    return None
