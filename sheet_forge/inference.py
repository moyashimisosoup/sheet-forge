"""Column type inference. Local only; decides how to imitate a column, never whether it is safe.

``classify`` returns (kind, options). ``options`` is empty when the evidence is clear.
When it is not, it lists the plausible kinds, best guess first, so the UI can ask one
short question. A wrong guess affects realism only: source values are replaced anyway.
"""
from __future__ import annotations
import re
import unicodedata
from collections import Counter
from datetime import date, datetime, time

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+\Z")
PHONE = re.compile(r"(?:\+81[- ]?[1-9]|0)[0-9]{0,4}[-() ]{0,2}[0-9]{1,4}[-() ]{0,2}[0-9]{3,4}\Z")
POSTAL = re.compile(r"〒?\s*[0-9]{3}-[0-9]{4}\Z")
ADDRESS = re.compile(r"(?:都|道|府|県).*(?:市|区|町|村)|.{1,6}(?:市|区|町|村).*[0-9]")

# Longer, more specific words first. ASCII words must stand alone ("Video" is not an ID).
HINTS = (
    ("postal", ("郵便番号", "〒"), ("postal code", "postcode", "zip code", "zip")),
    ("kana", ("フリガナ", "ふりがな", "ヨミガナ", "よみがな", "読み仮名", "氏名カナ", "カナ氏名", "カナ"), ("kana",)),
    ("email", ("メール",), ("email", "e-mail", "mail")),
    ("phone", ("電話", "携帯"), ("phone", "tel", "fax", "mobile")),
    ("name", ("氏名", "姓名", "お名前"), ("name", "full name")),
    ("address", ("住所", "所在地"), ("address",)),
    ("id", ("番号", "コード", "ＩＤ"), ("id", "code")),
    ("category", ("区分", "分類", "所属", "種別", "性別", "部署", "クラス"), ("category",)),
)
NOT_HINT = ("カナダ",)
AMOUNT = ("年齢", "金額", "料金", "売上", "費用", "会費", "請求額", "給与", "予算", "単価", "価格", "定価", "数量", "個数", "人数", "件数", "回数", "枚数", "冊数", "在庫", "点数", "得点", "合計", "小計")
PERSON = ("保護者", "記入者", "申請者", "申込者", "参加者", "名前", "お客様", "顧客")
MAYBE_PERSON = ("担当", "代表", "責任者", "窓口")
CONTACT = ("連絡先", "contact")
HEADING_WORDS = tuple(w for _, words, _ in HINTS for w in words) + PERSON + MAYBE_PERSON + CONTACT + AMOUNT + (
    "品名", "商品", "年月日", "日付", "時刻", "時間", "年齢", "学年", "点数", "得点", "数量", "件数", "人数", "金額", "合計", "平均", "備考", "メモ", "内容",
    "項目", "感想", "意見", "回答", "理由", "評価", "満足", "タイムスタンプ", "単価", "価格", "状態", "部門",
    "希望", "有無", "可否", "場所", "会場", "国語", "数学", "英語", "理科", "社会", "no", "no.", "date", "total", "memo", "note", "status")
NUMERIC_FUNCTIONS = {"SUM", "SUMIF", "SUMIFS", "SUMPRODUCT", "SUBTOTAL", "AVERAGE", "AVERAGEIF", "AVERAGEIFS", "COUNT", "COUNTA",
                     "COUNTIF", "COUNTIFS", "ROUND", "ROUNDUP", "ROUNDDOWN", "INT", "ABS", "MAX", "MIN", "MEDIAN", "RANK",
                     "RANK.EQ", "RANK.AVG", "STDEV", "STDEV.P", "STDEV.S", "PRODUCT", "MOD", "LEN", "ROW", "YEAR", "MONTH", "DAY", "DATEDIF"}
TEXT_FUNCTIONS = {"TEXT", "CONCAT", "CONCATENATE", "TEXTJOIN", "LEFT", "RIGHT", "MID", "ASC", "JIS", "PHONETIC", "TRIM", "SUBSTITUTE", "UPPER", "LOWER"}


def normal(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def _word(text, word):
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None


def hint(label):
    text = normal(label)
    for skip in NOT_HINT:
        text = text.replace(normal(skip), " ")
    for kind, words, ascii_words in HINTS:
        if any(normal(w) in text for w in words) or any(_word(text, w) for w in ascii_words):
            return kind
    return ""


def heading_like(label):
    text = normal(label)
    return any((_word(text, normal(w)) if w.isascii() else normal(w) in text) for w in HEADING_WORDS)


def share(values, test):
    return sum(bool(test(v)) for v in values) / len(values) if values else 0


def digits(value):
    return sum(c.isdigit() for c in value)


def formula_kind(formulas):
    """Result type from the outermost function only; the expression itself is not kept here."""
    kinds = Counter()
    for value in formulas:
        text = value if isinstance(value, str) else getattr(value, "text", "") or ""
        head = re.match(r"=\s*[+-]?\s*([A-Za-z.]+)\(", text)
        name = head.group(1).upper() if head else ""
        if name in NUMERIC_FUNCTIONS:
            kinds["number"] += 1
        elif name in {"TODAY", "DATE", "EDATE", "EOMONTH"}:
            kinds["date"] += 1
        elif name == "NOW":
            kinds["datetime"] += 1
        elif name in TEXT_FUNCTIONS or '"' in text or "&" in text:
            kinds["text"] += 1
        else:
            kinds["number"] += 1
    return kinds.most_common(1)[0][0] if kinds else "text"


def _category(values):
    distinct = len({normal(v) for v in values})
    return len(values) >= 8 and 1 < distinct <= min(8, len(values) // 2) and all(len(v) <= 24 for v in values)


def _choices(values):
    """A handful of repeated short answers, such as yes/no, whatever the heading says."""
    distinct = len({normal(v) for v in values})
    return len(values) >= 4 and distinct <= max(1, min(3, len(values) // 2)) and all(len(v) <= 12 for v in values)


def _text(label, values, shape):
    said = hint(label)
    fold = [normal(v) for v in values]
    if share(fold, EMAIL.match) >= (0.5 if said == "email" else 0.9):
        return "email", ()
    if said == "postal" and share(fold, lambda v: digits(v) >= 6) >= 0.5:
        return "postal", ()
    if said != "id" and share(fold, POSTAL.match) >= 0.9:
        return ("postal", ()) if any("〒" in v for v in fold) else ("postal", ("postal", "id"))
    phones = share(fold, lambda v: PHONE.match(v) and 10 <= digits(v) <= 12)
    if said == "phone" and share(fold, lambda v: digits(v) >= 7) >= 0.5:
        return "phone", ()
    if said not in ("id", "postal") and phones >= 0.9:
        # Hyphenated numbers are recognisable; a bare run of digits could be an ID.
        contact = said == "phone" or any(w in normal(label) for w in CONTACT)
        return ("phone", ()) if contact or all(re.search(r"[-() ]", v) for v in fold) else ("phone", ("phone", "id"))
    if any(w in normal(label) for w in CONTACT):
        return "phone", ("phone", "email", "text")
    if said in ("name", "kana") and not _choices(values):
        return said, ()
    if said == "address" and not _choices(values):
        return "address", ()
    if said != "address" and share(fold, lambda v: re.search(r"(?:都|道|府|県).*(?:市|区|町|村)", v)) >= 0.9:
        return "address", ()
    if said == "id" and share(fold, lambda v: len(v) <= 32 and digits(v) and " " not in v) >= 0.5:
        return "id", ()
    if said == "category":
        return "category", ()
    if not said and shape and all(digits(v) for v in values):
        return "id", ()
    if _category(values) or (said and _choices(values)):
        return "category", ()
    if share(fold, lambda v: 2 <= len(v) <= 20 and not digits(v)) >= 0.8:
        if any(w in normal(label) for w in PERSON):
            return "name", ()
        if any(w in normal(label) for w in MAYBE_PERSON):
            return "name", ("name", "text")
    return "text", ()


def _number(label, values, comma=False):
    said = hint(label)
    if not said and (comma or any(w in normal(label) for w in AMOUNT)):
        return "number", ()  # A quantity, even when it happens to run 1, 2, 3 or has many digits.
    whole = all(isinstance(v, int) or float(v).is_integer() for v in values)
    if said in ("phone", "postal"):
        return said, ()
    if whole and len(values) >= 3 and [int(v) for v in values] == list(range(1, len(values) + 1)):
        return "serial", ()
    if whole and all(0 <= v < 10**12 for v in values):
        if said == "id":
            return "id", ()
        size = {len(str(int(v))) for v in values}
        if not said and len(values) >= 3 and len(set(values)) == len(values) and len(size) == 1 and min(size) >= 6:
            return "id", ("id", "number")
    return "number", ()


def classify(label, cells, shape=""):
    values = [c.value for c in cells if c.value is not None and c.data_type not in ("f", "e")]
    formulas = [c.value for c in cells if c.data_type == "f"]
    if not values:
        return (formula_kind(formulas), ()) if formulas else (hint(label) or "text", ())
    if len(formulas) > len(values):
        return formula_kind(formulas), ()
    kinds = Counter()
    for v in values:
        kinds["bool" if isinstance(v, bool) else "date" if isinstance(v, (date, datetime)) else "time" if isinstance(v, time)
              else "number" if isinstance(v, (int, float)) else "text"] += 1
    main = kinds.most_common(1)[0][0]
    if main == "date":
        return ("datetime" if any(isinstance(v, datetime) and v.time() != time() for v in values) else "date"), ()
    if main == "number":
        return _number(label, [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)],
                       any("," in (c.number_format or "") for c in cells if c.value is not None))
    if main == "text":
        return _text(label, [v for v in values if isinstance(v, str)], shape)
    return main, ()


# --- number formats -------------------------------------------------------------------
def simple_format(fmt, allowed):
    """Map common built-in and Japanese formats to an allowed plain one. Never returns source text."""
    if not isinstance(fmt, str) or fmt in allowed or re.fullmatch(r"0{2,12}", fmt):
        return fmt or "General"
    first = re.sub(r"\[[^\]]*\]", "", fmt).split(";")[0]
    plain = re.sub(r'"[^"]*"|\\.|_.|\*.', "", first).strip().casefold()
    if re.search(r"[0#]e[+-]", plain):
        return "General"
    if re.search(r"[ymdge]", plain) and "0" not in plain and "#" not in plain:
        if "h" in plain:
            return "yyyy-mm-dd hh:mm" if "d" in plain else "hh:mm"
        if "y" in plain or "e" in plain or "g" in plain:
            return "yyyy/mm/dd"
        return "m/d" if "d" in plain else "General"
    if re.fullmatch(r"h+:m+(?::s+)?", plain):
        return "hh:mm"
    number = re.sub(r"[^#0,.%]", "", plain)
    decimals = len(number.split(".")[1].rstrip("%")) if "." in number else 0
    if number.endswith("%"):
        return ("0%", "0.0%", "0.00%")[min(decimals, 2)]
    if "," in number:
        return "#,##0.00" if decimals else "#,##0"
    return ("0", "0.0", "0.00", "0.000")[min(decimals, 3)] if number else "General"
