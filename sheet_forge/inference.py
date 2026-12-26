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

# Longer, more specific words first. ASCII words must stand alone ("Video" is not an ID).
HINTS = (
    ("postal", ("郵便番号", "〒"), ("postal code", "postcode", "zip code", "zip")),
    ("kana", ("フリガナ", "ふりがな", "ヨミガナ", "よみがな", "読み仮名", "氏名カナ", "カナ氏名", "カナ"), ("kana",)),
    ("email", ("メール",), ("email", "e-mail", "mail")),
    ("phone", ("電話", "携帯"), ("phone", "tel", "fax", "mobile")),
    ("name", ("氏名", "姓名", "お名前"), ("name", "full name", "surname")),
    ("address", ("住所", "所在地"), ("address",)),
    ("id", ("番号", "コード", "ＩＤ"), ("id", "code")),
    ("category", ("区分", "分類", "所属", "種別", "性別", "部署", "クラス"), ("category",)),
)
NOT_HINT = ("カナダ", "ip address", "mac address")
# "Product name" is not a person: the bare English word counts only on its own or with one of these.
ENGLISH_NAME = re.compile(r"(?:(?:full|first|last|family|given|middle|student|customer|employee|member|staff|teacher|contact|your)[ _-]?)*name\Z|surname\Z")
# Headings that are a person's name only when they stand alone ("生徒会" and "職員室" are not).
PERSON_ALONE = frozenset(("姓", "名", "氏", "苗字", "名字", "生徒", "児童", "園児", "学生", "職員", "社員", "従業員", "教員", "教師", "講師", "担任", "患者",
                          "利用者", "customer", "student", "teacher", "guardian", "employee", "受講者", "受験者", "選手", "部員", "会員", "作成者", "承認者", "登録者", "発表者"))
PERSON_NAME = re.compile(r"(?:生徒|児童|園児|学生|職員|社員|従業員|教員|教師|先生|講師|担任|会員|患者|利用者|受講者|受験者|選手|部員|メンバー|スタッフ|担当者|保護者|代表者|責任者"
                         r"|記入者|申請者|申込者|参加者|作成者|承認者|登録者|名義人|本人|子ども|子供)の?名\Z")
# A name split over two columns. Checked only on columns that hold names.
FAMILY = re.compile(r"(?<!同)姓\Z|(?:苗字|名字|surname)\Z|\A(?:氏|せい|セイ)\Z|(?<![a-z])(?:last|family)[ _-]?name\Z")
GIVEN = re.compile(r"\A(?:名|めい|メイ)\Z|下の(?:お?名前|名)\Z|(?<![a-z])(?:first|given)[ _-]?name\Z")
READING = re.compile(r"[ _-]?の?(?:フリガナ|ふりがな|ヨミガナ|よみがな|読み仮名|読み|よみ|カナ|かな|kana)[ _-]?の?")
KANA_ALONE = frozenset(("せい", "めい", "セイ", "メイ", "かな"))
AMOUNT = ("年齢", "金額", "料金", "売上", "費用", "会費", "請求額", "給与", "予算", "単価", "価格", "定価", "数量", "個数", "人数", "件数", "回数", "枚数", "冊数", "在庫", "点数", "得点", "合計", "小計")
PERSON = ("保護者", "記入者", "申請者", "申込者", "参加者", "名前", "お客様", "顧客")
MAYBE_PERSON = ("担当", "代表", "責任者", "窓口")
MAYBE_PERSON_END = re.compile(r"(?:者|宛名|(?:受取|依頼|代理|保証|相続|管理|発起)人)\Z")
CONTACT = ("連絡先", "contact")
HEADING_WORDS = tuple(w for _, words, _ in HINTS for w in words) + PERSON + MAYBE_PERSON + CONTACT + AMOUNT + (
    "品名", "商品", "年月日", "日付", "時刻", "時間", "年齢", "学年", "点数", "得点", "数量", "件数", "人数", "金額", "合計", "平均", "備考", "メモ", "内容",
    "科目", "摘要", "支払先", "品番", "書名", "著者", "役職", "曜日", "都道府県", "市区町村", "項目", "感想", "意見", "回答", "理由", "評価", "満足", "タイムスタンプ", "単価", "価格", "状態", "部門",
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
    if text in KANA_ALONE:
        return "kana"
    for skip in NOT_HINT:
        text = text.replace(normal(skip), " ")
    for kind, words, ascii_words in HINTS:
        if any(normal(w) in text for w in words) or any(_word(text, w) for w in ascii_words):
            if kind != "name" or any(normal(w) in text for w in words) or ENGLISH_NAME.match(bare(label)):
                return kind
    return ""


def bare(label):
    """The heading without a unit or note in brackets at its end."""
    return re.sub(r"\s*[(\[][^()\[\]]*[)\]]\Z", "", normal(label)).strip()


def name_part(label):
    """"family" or "given" when the heading names one part of a person's name, else ""."""
    noted = re.search(r"[(\[]([^()\[\]]*)[)\]]\Z", normal(label))
    for text in (bare(label), noted[1].strip() if noted else ""):
        text = re.sub(r"[ _-]?[0-9]+\Z", "", READING.sub("", text)).strip()
        if FAMILY.search(text):
            return "family"
        if GIVEN.search(text):
            return "given"
    return ""


ADDRESS = (("prefecture", re.compile(r"\A(?:都道)?府県名?\Z")), ("city", re.compile(r"\A市区?町村名?\Z|\A市区郡?名?\Z")),
           ("street", re.compile(r"(?:番地|丁目|町名|町域)\Z")), ("building", re.compile(r"(?:建物|ビル|マンション|アパート)名?\Z|住所[ _-]?2\Z|(?<![a-z])address[ _-]?(?:line[ _-]?)?2\Z")))


def address_part(label):
    """Which part of an address split over several columns the heading names, else ""."""
    text = bare(label)
    return next((part for part, pattern in ADDRESS if pattern.search(text)), "")


def whose(label):
    """What is left of a name's heading without the words for a name: "保護者" of both "保護者名" and "保護者（カナ）"."""
    text = re.sub(r"[\s()\[\]_・-]", " ", READING.sub("", normal(label)))
    text = re.sub(r"氏名|姓名|お?名前|苗字|名字|surname|(?<![a-z])(?:full|first|last|family|given)?[ ]?name(?![a-z])", "", text).replace(" ", "")
    return re.sub(r"の?(?:姓|名|氏|せい|めい|セイ|メイ)(?=[0-9]*\Z)", "", text)


def person_heading(label):
    text = bare(label)
    return text in PERSON_ALONE or PERSON_NAME.search(text) is not None or bool(name_part(label))


def ends_with_person(label):
    """"参加者" and "参加者2", but not "参加者の声"."""
    return re.sub(r"[ _-]?[0-9]+\Z", "", bare(label)).endswith(PERSON)


# Plausible sizes by heading alone; the numbers in the source are never consulted. The first match counts.
RANGES = tuple((re.compile(pattern), value) for pattern, value in (
    (r"学年\Z", "1,6,0"),
    (r"人口|世帯数|(?:来場|来館|訪問|利用)者数|(?:アクセス|閲覧|再生|表示|歩)数|ポイント", "100,50000,0"),
    (r"(?<![a-z])score(?![a-z])", "0,100,0"),
    (r"(?<![a-z])age(?![a-z])", "18,79,0"),
    (r"(?<![a-z])price(?![a-z])", "100,9800,0"),
    (r"(?<![a-z])(?:amount|fee|cost|salary|sales)(?![a-z])", "1000,98000,0"),
    (r"体温", "35,38,1"),
    (r"最高血圧|収縮期", "100,150,0"),
    (r"最低血圧|拡張期", "55,95,0"),
    (r"脈拍|心拍", "55,100,0"),
    (r"(?<![a-z])(?:qty|quantity|count)(?![a-z])", "1,60,0"),
    (r"年齢|年令", "18,79,0"),
    (r"満足度|評価(?![額損益])|5段階", "1,5,0"),
    (r"単価|価格|定価|値段", "100,9800,0"),
    (r"金額|料金|売上|費用|会費|請求|給与|予算|残[高額]|差引|収入|支出|手当|保険料|税額?\Z|額\Z|(?<!消)費\Z|(?<![資材試原飲肥塗])料\Z", "1000,98000,0"),
    (r"(?<![拠地観要視論焦起終時頂交利難弱欠])点(?![検灯滴字線在呼])|国語|数学|算数|英語|理科|社会(?!人)|スコア", "0,100,0"),
    (r"数量|在庫|(?<![係指変関])数\Z", "1,60,0"),
    (r"身長", "145,190,0"),
    (r"体重", "40,95,0"),
    (r"年度|西暦|\A年\Z|(?:出版|発行|刊行|製造|設立|入学|卒業|入社)年\Z", "2015,2025,0"),
    (r"\A月\Z", "1,12,0"),
))


def heading_range(label):
    text = bare(label)
    if re.search(r"率|比\Z|割合|指数|番号|コード|順位", text):
        return ""
    return next((value for pattern, value in RANGES if pattern.search(text)), "")


# Born, joined, anything else (2000 to 2009), due: one row reads in this order, and no year looks like a current record.
PERIODS = tuple((re.compile(pattern), value) for pattern, value in (
    (r"生年月日|誕生日|(?<![a-z])(?:birth[a-z]*|dob)(?![a-z])", "1960-01-01,1989-12-31"),
    (r"期限|締め?切|〆切|終了|返却|満了|完了|卒業|退[会社職院]|解約|納[期品]|発送|出荷|到着|入金|支払[予日]|次回|廃棄|まで\Z|(?<![a-z])(?:due|end|deadline|ship[a-z]*|deliver[a-z]*)(?![a-z])", "2010-01-01,2014-12-31"),
    (r"入[会社学]|採用|着任|設立|開設|(?<![a-z])(?:joined|hired)(?![a-z])", "1990-01-01,1999-12-31"),
))
CLOCKS = tuple((re.compile(pattern), value) for pattern, value in (
    (r"休憩|残業|所要|遅刻|早退|延長", "00:15,02:00"),
    (r"実働|(?:勤務|労働|利用|学習|滞在)時間", "04:00,08:00"),
    (r"終了|終業|退[勤社室館]|閉[店館場]|帰|まで\Z|(?<![a-z])(?:end|finish|out)(?![a-z])", "16:00,20:00"),
    (r"開始|始業|出[勤社]|入[室館場]|開[店館場演]|登校|から\Z|(?<![a-z])(?:start|begin|in)(?![a-z])", "08:00,11:00"),
))


def heading_period(label, kind):
    """A range of dates or times by heading alone, like heading_range."""
    text = bare(label)
    if kind == "datetime" and not any(pattern.search(text) for pattern, _ in PERIODS):
        hours = heading_period(label, "time")
        return "2000-01-01,2009-12-31," + hours if hours else ""
    return next((value for pattern, value in (CLOCKS if kind == "time" else PERIODS) if pattern.search(text)), "")


def quantity_heading(label):
    return any(w in normal(label) for w in AMOUNT) or bool(heading_range(label))


def heading_like(label):
    text = normal(label)
    return bool(name_part(label)) or any((_word(text, normal(w)) if w.isascii() else normal(w) in text) for w in HEADING_WORDS)


# --- values kept as text ----------------------------------------------------------------
ERAS = {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988, "令和": 2018, "M": 1867, "T": 1911, "S": 1925, "H": 1988, "R": 2018}
WEEKDAY = re.compile(r"\s*[(（][日月火水木金土](?:曜日?)?[)）]")
WESTERN = re.compile(r"([0-9]{4})[/\-.年]([0-9]{1,2})[/\-.月]([0-9]{1,2})日?(?:[ T]+([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?)?")
JAPANESE = re.compile(r"(明治|大正|昭和|平成|令和)([0-9]{1,2}|元)年([0-9]{1,2})月([0-9]{1,2})日|([MTSHR])([0-9]{1,2})[./]([0-9]{1,2})[./]([0-9]{1,2})")
UNIT = re.compile(r"(-?[0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:円|点|人|名|個|回|件|枚|冊|台|本|歳|才|cm|kg)\Z")


def _date(text):
    text = WEEKDAY.sub("", text)
    try:
        m = WESTERN.fullmatch(text)
        if m:
            day = date(int(m[1]), int(m[2]), int(m[3]))
            if m[4] is None:
                return day, "yyyy/mm/dd"
            return datetime.combine(day, time(int(m[4]), int(m[5]), int(m[6] or 0))), "yyyy-mm-dd hh:mm"
        m = JAPANESE.fullmatch(text)
        if m:
            era, year, month, day = m.groups()[:4] if m[1] else m.groups()[4:]
            return date(ERAS[era] + (1 if year == "元" else int(year)), int(month), int(day)), "yyyy/mm/dd"
    except ValueError:
        pass
    return None


def displayed(s):
    """(value, format) of a number, date or time as Excel displays it. None for anything else."""
    if re.fullmatch(r"-?(?:0|[1-9][0-9]{0,14})", s):
        return int(s), "General"
    if re.fullmatch(r"-?(?:0|[1-9][0-9]{0,11})\.[0-9]{1,8}", s):
        return float(s), "0." + "0" * min(3, len(s.split(".")[1]))
    if re.fullmatch(r"[¥\\￥$]?-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?", s) or re.fullmatch(r"[¥\\￥]-?[0-9]+", s):
        number = float(re.sub(r"[^0-9.\-]", "", s))
        return int(number) if number.is_integer() else number, "#,##0.00" if "." in s else "#,##0"
    if re.fullmatch(r"-?[0-9]{1,6}(?:\.[0-9]{1,4})?%", s):
        return float(s[:-1]) / 100, "0.00%" if "." in s else "0%"
    if s in ("TRUE", "FALSE"):
        return s == "TRUE", "General"
    found = _date(s)
    if found:
        return found
    m = re.fullmatch(r"([01]?[0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9]))?", s)
    return (time(int(m[1]), int(m[2]), int(m[3] or 0)), "hh:mm") if m else None


def _year_month(s):
    m = re.fullmatch(r"[0-9]{4}(?:年([0-9]{1,2})月|[/\-.]([0-9]{1,2}))", s)
    return bool(m) and 1 <= int(m[1] or m[2]) <= 12


def _month_day(s):
    m = re.fullmatch(r"([0-9]{1,2})(?:/|月)([0-9]{1,2})日?", WEEKDAY.sub("", s))
    return bool(m) and 1 <= int(m[1]) <= 12 and 1 <= int(m[2]) <= 31


def written(label, cells):
    """(kind, format) when a text column consists of dates, times or amounts typed as text, else None.

    Only the kind and a plain format are returned. The cells stay text for the residue check.
    """
    values = [unicodedata.normalize("NFKC", c.value).strip() for c in cells if isinstance(c.value, str) and c.data_type not in ("f", "e")]
    values = [v for v in values if v]
    if not values or hint(label) in ("id", "phone", "postal", "email", "name", "kana", "address", "category"):
        return None
    if re.search(r"日(?!数)|月日", bare(label)) and share(values, _month_day) >= 0.9:
        return "date", "m/d"
    if re.search(r"月|時期", bare(label)) and share(values, _year_month) >= 0.9:
        return "date", "yyyy/mm/dd"
    read = [displayed(v) for v in values]
    days = [x[0] for x in read if x and isinstance(x[0], date)]
    if len(days) >= 0.9 * len(values):
        return ("datetime", "yyyy-mm-dd hh:mm") if any(isinstance(x, datetime) and x.time() != time() for x in days) else ("date", "yyyy/mm/dd")
    if sum(bool(x) and isinstance(x[0], time) for x in read) >= 0.9 * len(values):
        return "time", "hh:mm"
    quantity = quantity_heading(label)
    united = [displayed(m[1]) if (m := UNIT.match(v)) else None for v in values]
    quantity = quantity or sum(map(bool, united)) >= 0.5 * len(values)
    read = [x or y for x, y in zip(read, united)]
    formats = [x[1] for x in read if x and isinstance(x[0], (int, float)) and not isinstance(x[0], bool)]
    # Plain digits could be a code or a class: they need a heading that says quantity.
    if len(formats) >= 0.9 * len(values) and (quantity or any(f != "General" for f in formats)):
        return "number", Counter(f for f in formats if f != "General" or quantity).most_common(1)[0][0]
    return None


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


# What the heading promises, recognisable even when only a few different values repeat: the visits of
# two people, or the addresses of one building. Short answers such as "あり" do not look like this.
SHAPES = {"kana": re.compile(r"(?=.{4})[ぁ-ゖァ-ヺー・\s]+\Z"), "name": re.compile(r"[^\s0-9０-９]{1,10}\s+[^\s0-9０-９]{1,10}\Z"),
          "address": re.compile(r"[都道府県].*[市区町村郡]|[市区町村郡].*[0-9０-９]")}


def _as_said(said, values):
    return said in SHAPES and share([v.strip() for v in values], SHAPES[said].search) >= 0.8


def _marks(values):
    """One character each, such as a circle for every day attended."""
    distinct = len({normal(v) for v in values})
    return len(values) >= 3 and distinct <= max(1, len(values) // 2) and all(len(normal(v)) == 1 for v in values)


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
    if said in ("name", "kana") and (not _choices(values) or _as_said(said, values)):
        return said, ()
    if said in ("", "address") and address_part(label):
        return "address", ()
    if name_part(label) and share(fold, lambda v: len(v) <= 20 and not digits(v)) >= 0.8:
        return said if said == "kana" else "name", ()  # The same family name may well repeat.
    if said == "address" and (not _choices(values) or _as_said(said, values)):
        return "address", ()
    if said != "address" and share(fold, lambda v: re.search(r"(?:都|道|府|県).*(?:市|区|町|村)", v)) >= 0.9:
        return "address", ()
    if said == "id" and share(fold, lambda v: len(v) <= 32 and digits(v) and " " not in v) >= 0.5:
        return "id", ()
    if said == "category":
        return "category", ()
    if not said and shape and all(digits(v) for v in values):
        return "id", ()
    if person_heading(label) and not _choices(values) and share(fold, lambda v: 1 <= len(v) <= 20 and not digits(v)) >= 0.8:
        return "name", ()
    if _category(values) or _marks(values) or (said and _choices(values)):
        return "category", ()
    if share(fold, lambda v: 2 <= len(v) <= 20 and not digits(v)) >= 0.8:
        if ends_with_person(label):
            return "name", ()
        if any(w in normal(label) for w in MAYBE_PERSON) or MAYBE_PERSON_END.search(bare(label)):
            return "name", ("name", "text")
    return "text", ()


def _number(label, values, comma=False):
    said = hint(label)
    if not said and (comma or quantity_heading(label)):
        return "number", ()  # A quantity, even when it happens to run 1, 2, 3 or has many digits.
    whole = all(isinstance(v, int) or float(v).is_integer() for v in values)
    if said in ("phone", "postal"):
        return said, ()
    if whole and len(values) >= 3 and [int(v) for v in values] == list(range(1, len(values) + 1)):
        return "serial", ()
    if whole and all(0 <= v < 10**15 for v in values):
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
        found = written(label, cells)
        if found:
            return found[0], ()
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
