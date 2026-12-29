"""Local disclosure presets. No source text or risk findings exported."""
from dataclasses import replace
from .studio import Project, Field, Region, Rule, build, internal_heading
from .styles import SafeStyle
from .core import ForgeError

NOTICE_TEXT={
 "decision_block":"出力禁止：合否判定・入学選考等を示す明示的な語を検出しました。このブックは全モードで出力停止です。",
 "business_rules":"原価率・非公開製品等の語があります。構造の共有可否を確認してください。",
 "formulas":"元の数式は通常除去します。必要な通常の計算式は列ごとに保持を選択できます。",
 "labels":"注意語を含む見出し・シート名：内部名称や非公開情報、連絡先などの可能性があります。名称を一般化するか共有を見送ってください。",
 "choices":"入力規則：内部区分や分類体系が含まれる可能性があります。元の選択肢の値はコピーしません。",
 "hidden":"非表示行・列・シート：元情報を含む可能性があります。出力対象外です。",
 "external":"外部参照・リンク：元の参照先は出力しません。",
 "comments":"コメント：元のコメントや作成者は出力しません。",
 "defined_names":"名前定義：内部の参照構造が含まれる可能性があります。元の名前定義は出力しません。",
 "embedded":"埋め込み・接続・図形等：元の内部パーツをコピーしません。",
 "conditional":"条件付き書式：評価条件などが含まれる可能性があります。元の条件式はコピーしません。"
}
RISK_KEYS=frozenset({"decision_block","labels","business_rules"})
risky_heading=internal_heading
def notices(project):
    return [text for key,text in NOTICE_TEXT.items() if key in project.notices]

def risks(project):
    return [text for key,text in NOTICE_TEXT.items() if key in project.notices and key in RISK_KEYS]

def ensure_exportable(project):
    if "decision_block" in project.notices:raise ForgeError("Admissions decision workbook blocked")

def protected_kind(kind):
    """What the protected mode puts in a column of this kind."""
    return kind if kind in {"number","date","datetime","time","bool"} else "text"

def protected_project(project):
    """Keep only sheet/table grouping, field count and broad storage families.
    No source names, offsets, styles, choices, ID formats, relationships or row counts.
    Still not a guarantee of safe disclosure.
    """
    regions=[]
    for r in project.regions:
        fields=[]
        for i,f in enumerate(r.fields,1):
            kind=protected_kind(f.kind)
            fields.append(Field(i,kind,"General","",15,"",header_style=SafeStyle(bold=True)))
        regions.append(Region(r.sheet,1,1,len(fields),11,"",tuple(fields),header_depth=1,
                              visible_rows=10,region_id=r.key,header_heights=(15,),data_height=15))
    return replace(project,regions=tuple(regions))

def build_protected(project):
    ensure_exportable(project)
    safe=protected_project(project)
    # A separate build path, independent of all editable custom settings.
    offset=0
    while True:
        # Same way out as the standard mode when a dummy value contains source text.
        rules={(r.key,f.column):Rule(f.kind,offset=offset) for r in safe.regions for f in r.fields}
        try:return build(safe,10,rules,preserve_coordinates=False,preserve_palette=False)
        except ForgeError as exc:
            if exc.code!="value_collision" or offset>=8000:raise
            offset+=1000

def standard_rules(project,rules):
    for r in project.regions:
        for f in r.fields:
            rule=rules.get((r.key,f.column),Rule(f.kind,f.pattern))
            if rule.kind=="retain" or rule.approved_retention:
                raise ForgeError("Source retention requires custom mode")
    return rules
