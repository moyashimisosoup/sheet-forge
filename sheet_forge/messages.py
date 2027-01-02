"""What to tell the user when something stops: the reason and the next step. No source text."""
from .core import MAX_ARCHIVE, MAX_CELLS, MAX_COLS, MAX_ROWS
from .version import NAME

LIMITS = f"表が大きすぎます（{MAX_ROWS:,}行・{MAX_COLS}列・全体で{MAX_CELLS // 10000}万セル・{MAX_ARCHIVE // 1024 // 1024}MBまで）。必要な部分だけをコピーして貼り付けてください。"
CODES = {
    "too_large": LIMITS,
    "not_table": "表が見つかりませんでした。Excelで2行以上の表を選んでコピーしてから、もう一度貼り付けてください。",
    "one_file": "ファイルは1つだけコピーしてください。",
    "clipboard_busy": "ほかのアプリがクリップボードを使っています。少し待ってから、もう一度お試しください。",
    "overlap": "表どうしが重なるため作れません。行数を減らすか、「細かい設定」で「セルの位置を保つ」を外してください。",
    "id_capacity": "元の番号と重ならないIDを作れません。「細かい設定」でID形式の桁数を増やしてください。",
    "value_collision": "元の値と同じ文字列ができるため停止しました。「細かい設定」で、その列の種類を変えてください。",
}
TEXTS = {
    "Admissions decision workbook blocked": "合否判定や入学選考にかかわる語が含まれるため、この表は出力できません。",
    "Archive size limit": LIMITS, "Archive expansion limit": LIMITS, "Grid limit": LIMITS, "Total grid limit": LIMITS, "Cell limit": LIMITS,
    "Selected area limit": LIMITS, "Merge range limit": LIMITS,
    "Sheet limit": "シートが多すぎます（20枚まで）。必要な表をコピーして貼り付けてください。",
    "Synthetic row limit": "一度に作れるのは1つの表につき1,000行までです。行数を指定してください。",
    "Output cell limit": "作る範囲が大きすぎます。行数を減らしてください。",
    "No visible supported region": "表示されているシートに表が見つかりませんでした。",
    "Formula retention requires approved uniform numeric formula": "計算式を残せるのは、同じ行の数値だけを使う、そろった式の列だけです。",
    "Formula requires same-row generated numeric operands": "計算式が使う列を「数値」にしてください。別の行・別の表・ほかの計算式を使う式には対応していません。",
    "Source retention requires custom mode": "元の値を残す設定が残っています。「カスタム」にするか、種類を選び直してください。",
    "Retention requires explicit approval, safe literal values and matching original row count": "元の値を残す列があるときは、行数を「元と同じ」にしてください。",
    "Each relational group requires one nonempty primary": "連動グループごとに、主キーの列を1つだけ指定してください。",
    "Inconsistent linked ID pattern or storage type": "連動グループの中で、ID形式をそろえてください。",
    "Invalid generator settings": "詳細規則を確認してください。数値は「最小,最大,小数桁」、日付は「開始日,終了日」、合計は「A,B」の形です。",
    "Sum requires numeric generated columns in the same table": "合計式には、同じ表の中で種類が「数値」の列だけを指定してください。",
    "All columns removed": "すべての列が除かれています。1列以上残してください。",
    "Invalid relationship or missingness rule": "ID以外の連動や、連動と空欄の組み合わせは使えません。設定を確認してください。",
}
REMARKS = {
    "caption": "表の外にある題名や注記は、出力に含めていません。",
    "total": "合計などの集計行は、出力に含めていません。",
    "data_merges": "表の中身のセル結合は、解除して作っています。",
    "many_tables": "表の数が多いため、シート全体を1つの表として扱いました。範囲は「細かい設定」で選べます。",
    "own_output": f"{NAME}で作ったファイルのようです。",
}


def blocked_reason(places):
    """Why every mode stops, and where to look."""
    text = "合否判定や入学選考にかかわる語が含まれているため、設定を変えても出力できません。"
    if not places:
        return text
    rest = f"など、{len(places)}か所" if len(places) > 3 else ""
    return f"{text}\n見つかった場所：{'、'.join(places[:3])}{rest}"


def explain(exc):
    return CODES.get(getattr(exc, "code", "")) or TEXTS.get(str(exc)) or "この設定では作れませんでした。「細かい設定」で、表の範囲と列の種類を確認してください。"


def file_problem(path):
    """A quick look at why a chosen file cannot be used. Returns text or ''."""
    suffix = path.suffix.lower()
    copy = "Excelで開いて、表をコピーして貼り付けてください。"
    try:
        with path.open("rb") as f:
            head = f.read(8)
        size = path.stat().st_size
    except PermissionError:
        return "ファイルを開けませんでした。使用中でないか、開く権限があるかを確認してください。"
    except OSError:
        return "ファイルを読み込めませんでした。場所と名前を確認してください。"
    if suffix == ".json":
        return ""
    if suffix != ".xlsx":
        return f"読み込めるのは .xlsx と構造JSONです。それ以外の形式は、{copy}"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return f"パスワード付き、または古い形式のファイルです。{copy}"
    if size > MAX_ARCHIVE:
        return LIMITS
    return "" if head.startswith(b"PK") else f"Excelファイルとして読み取れませんでした。{copy}"
