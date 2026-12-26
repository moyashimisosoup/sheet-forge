"""From an analysed table to a finished result without any setting, plus the few questions worth asking.

Everything here runs locally. Questions may quote headings and formulas on screen; they are never exported.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from .core import ForgeError
from .formula import validate
from .inference import address_part, heading_period, heading_range, name_part
from .privacy import build_protected, risky_heading, standard_rules, ensure_exportable
from .generators import parameters
from .studio import Rule, build

KIND_NAMES = {
    "name": "氏名", "kana": "フリガナ", "email": "メール", "phone": "電話番号", "address": "住所", "postal": "郵便番号",
    "id": "ID・番号", "serial": "連番（1から）", "category": "選択肢", "number": "数値", "date": "日付", "datetime": "日時", "time": "時刻",
    "bool": "はい／いいえ（真偽値）", "text": "自由な文章", "sum": "合計式（合成列）", "formula": "元の計算式を残す", "retain": "元の値を残す（要承認）",
    "derived": "ほかの列から計算", "blank": "空欄にする", "remove": "この列を除く"}
ASK = {"name": "人の名前", "phone": "電話番号", "email": "メールアドレス", "postal": "郵便番号", "id": "ID・番号", "number": "数値", "text": "ふつうの文章", "address": "住所"}
OFFSET_KINDS = {"name", "kana", "email", "phone", "address", "postal", "text"}


@dataclass(frozen=True)
class Question:
    key: tuple
    title: str
    detail: str
    choices: tuple  # ((button text, value), ...); the first is the suggested answer
    place: tuple = ()  # (table key,) or (table key, column) to show while asking


def short(label, limit=28):
    text = " ".join(label.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def number_range(f):
    """From the heading, in the decimals of the column's own format. Percentages have no range."""
    places = {"General": 0, "0": 0, "#,##0": 0, "0.0": 1, "0.00": 2, "#,##0.00": 2}.get(f.fmt)
    found = heading_range(f.label) if places is not None else ""
    return found[:-1] + str(places) if found else ""


def options_for(f, kind, shown):
    """The range, or the part of a name or address, that the heading implies. A hidden heading hides these too."""
    if kind == "derived":
        return f.derived
    if kind == "address" and shown:
        return address_part(f.label)
    if not shown:
        return ""
    if kind in ("date", "datetime", "time"):
        return heading_period(f.label, kind)
    return number_range(f) if kind == "number" else name_part(f.label) if kind in ("name", "kana") else ""


def rule_for(f, kind, shown, **options):
    """A fresh rule for one column."""
    return Rule(kind, f.pattern if kind == "id" else "", shown, parameters=options_for(f, kind, shown), **options)


PARTS = {"family": "（姓）", "given": "（名）", "prefecture": "（都道府県）", "city": "（市区町村）", "street": "（番地）", "building": "（建物）"}
RESULTS = {"sum": "ほかの列の合計", "average": "ほかの列の平均", "product": "ほかの列の掛け算", "difference": "ほかの列の差"}


def kind_name(kind, parameters=()):
    """What the screen calls a column's content."""
    first = parameters[0].split(",")[0] if parameters and isinstance(parameters[0], str) else ""
    if kind == "derived":
        return RESULTS.get(first, KIND_NAMES[kind])
    return KIND_NAMES[kind] + (PARTS.get(first, "") if kind in ("name", "kana", "address") else "")


def settle(project, rules):
    """A total becomes an ordinary number when its heading is hidden or an operand is no longer a number."""
    rules = dict(rules)
    waiting = True
    while waiting:
        waiting = False
        for r in project.regions:
            for f in r.fields:
                rule = rules.get((r.key, f.column))
                if rule and rule.kind == "derived":
                    operands = [rules.get((r.key, c)) for c in parameters("derived", rule.parameters)[1:]]
                    if not rule.approved_label or not all(o and o.kind in ("number", "derived") for o in operands):
                        rules[(r.key, f.column)] = replace(rule_for(f, "number", rule.approved_label), blank_every=rule.blank_every)
                        waiting = True
    return rules


def natural(f, shown):
    """The kind to start with: a total follows from its columns, as long as its heading says that it is one."""
    return "derived" if shown and f.derived and f.kind == "number" else f.kind


def default_rules(project, keep=True):
    """Headings stay, except where the first row may be a record or a heading looks organisation-internal."""
    rules = {}
    for r in project.regions:
        for f in r.fields:
            shown = keep and bool(f.label) and not r.header_doubt and not risky_heading(f.label)
            rules[(r.key, f.column)] = rule_for(f, natural(f, shown), shown)
    return rules


def keep_formula(project, rules, key):
    """Approve one formula column. Its operands have to be generated as plain numbers."""
    rules = dict(rules)
    fields = {f.column: f for r in project.regions if r.key == key[0] for f in r.fields}
    f = fields[key[1]]
    rules[key] = rule_for(f, "formula", rules[key].approved_label, approved_formula=True)
    for column in validate(f.formula_template[1], f.formula_template[0], lambda c: True):
        other = fields.get(column)
        if other and not other.formula_template and rules[(key[0], column)].kind in ("serial", "id"):
            rules[(key[0], column)] = rule_for(other, "number", rules[(key[0], column)].approved_label)
    return rules


def questions(project, answered=()):
    """Only what the evidence cannot settle, most consequential first."""
    if "decision_block" in project.notices:
        return []
    found = []
    for r in project.regions:
        if r.header_doubt:
            names = "、".join(short(f.label, 12) for f in r.fields[:4] if f.label)
            found.append(Question(("header", r.key), "1行目は項目名（見出し）ですか？", f"「{names}」" + ("など" if len(r.fields) > 4 else ""),
                                  (("いいえ、データです", False), ("はい、項目名です", True)), (r.key,)))
    risky = [(r.key, f) for r in project.regions if not r.header_doubt for f in r.fields if f.label and risky_heading(f.label)]
    if risky:
        names = "、".join(short(f.label, 14) for _, f in risky[:4])
        found.append(Question(("risky",), "組織内だけで使う項目名はありますか？", f"「{names}」は、ひとまず隠しています。",
                              (("隠したままにする", False), ("見せても問題ない", True)), (risky[0][0], risky[0][1].column)))
    formulas = [(r, f) for r in project.regions for f in r.fields if f.formula_template]
    if formulas:
        shown = "　".join(f"{short(f.label or '計算列', 12)}：{short(f.formula_template[1], 34)}" for _, f in formulas[:3])
        found.append(Question(("formula",), "計算式も残しますか？", shown,
                              (("数値だけにする", False), ("計算式を残す", True)), (formulas[0][0].key, formulas[0][1].column)))
    for r in project.regions:
        if r.header_doubt and ("header", r.key) not in answered:
            continue  # Settle the heading row first, or the next question would quote a record.
        for f in r.fields:
            if f.options:
                name = f"「{short(f.label)}」" if f.label else f"{f.column}列目"
                first = f.options[0]
                if len(f.options) == 2:
                    other = f.options[1]
                    choices = (("はい", first), (f"いいえ、{ASK.get(other, KIND_NAMES[other])}", other))
                    title = f"{name}は{ASK.get(first, KIND_NAMES[first])}ですか？"
                else:
                    choices = tuple((ASK.get(k, KIND_NAMES[k]), k) for k in f.options)
                    title = f"{name}には何が入りますか？"
                found.append(Question(("kind", r.key, f.column), title, "", choices, (r.key, f.column)))
    return [q for q in found if q.key not in answered]


def answer(project, rules, question, value):
    """Return changed rules. An explicit answer is the approval the generator asks for."""
    rules = dict(rules)
    kind = question.key[0]
    fields = {(r.key, f.column): f for r in project.regions for f in r.fields}
    if kind == "header":
        for key, f in fields.items():
            if key[0] == question.key[1]:
                shown = bool(value and f.label and not risky_heading(f.label))
                rules[key] = rule_for(f, natural(f, shown) if rules[key].kind in (f.kind, "derived") else rules[key].kind, shown)
    elif kind == "risky":
        for key, f in fields.items():
            if f.label and risky_heading(f.label):
                rules[key] = replace(rules[key], approved_label=bool(value), parameters=rules[key].parameters or options_for(f, rules[key].kind, bool(value)))
    elif kind == "formula":
        for key, f in fields.items():
            if f.formula_template:
                rules = keep_formula(project, rules, key) if value else {**rules, key: rule_for(f, "number", rules[key].approved_label)}
    elif kind == "kind":
        key = question.key[1:]
        rules[key] = rule_for(fields[key], value, rules[key].approved_label)
    return rules


def finish(project, rows, rules, sheets=(), *, mode="標準", coordinates=True, region_rows=None, palette=False):
    """Build, settling routine conflicts instead of stopping. Returns (raw, report, rules used, notes).

    Adjustments only ever reveal less (hide a heading, move away from source values) or change layout.
    Anything else still raises.
    """
    ensure_exportable(project)
    if mode == "機密構造保護":
        raw, report = build_protected(project)
        return raw, report, rules, []
    if mode == "標準":
        standard_rules(project, rules)
    rules, sheets, notes, push = settle(project, rules), set(sheets), [], False
    fields = {(r.key, f.column): (r, f) for r in project.regions for f in r.fields}
    for _ in range(300):
        try:
            raw, report = build(project, rows, rules, sheets, preserve_coordinates=coordinates, region_rows=region_rows, preserve_palette=palette, push_down=push)
            return raw, report, rules, list(dict.fromkeys(notes))
        except ForgeError as exc:
            key = exc.where
            name = f"「{short(fields[key][1].label, 16) or '名前のない列'}」" if key in fields else ""
            rule = rules.get(key) if key in fields else None
            if exc.code == "overlap" and coordinates and not push:
                push = True
                notes.append("行数が増えて表が重なるため、下の表を下げました。")
            elif exc.code in ("label_collision", "label_length") and rule and rule.approved_label:
                rules[key] = replace(rule, approved_label=False)
                notes.append(f"{name}は、" + ("表の中身と同じ文字を含むため、項目名を隠しました。" if exc.code == "label_collision" else "長すぎるため、項目名を隠しました。"))
            elif exc.code == "title_collision" and key and key[0] in sheets:
                sheets.discard(key[0])
                notes.append("表の中身と同じ文字を含むため、シート名を隠しました。")
            elif exc.code == "value_collision" and rule and rule.kind in OFFSET_KINDS and rule.offset < 8000:
                rules[key] = replace(rule, offset=rule.offset + 1000)
            elif exc.code == "id_capacity" and rule and not rule.link and len(rule.pattern) < (12 if set(rule.pattern) <= {"D"} else 32):
                rules[key] = replace(rule, pattern=rule.pattern + "D")
                notes.append(f"{name}は、元の番号を避けるため桁数を増やしました。")
            else:
                raise
    raise ForgeError("Unable to settle generation conflicts")
