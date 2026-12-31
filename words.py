"""文字前處理與篩字（全部是固定規則，在分工表裡屬於「Python 程式」）。

流程：切出單字 → 還原成字典原形 → 去掉基礎字和專有名詞等 → 依出現次數排序
"""

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass, field

import simplemma

# NGSL 1.2 的官方字數，載入後用來檢查檔案是否完整
NGSL_SIZE = 2809

# NGSL 不收星期、月份和數字（官方另列補充字表），這裡自行列出，一樣視為基礎字
SUPPLEMENT = set("""
monday tuesday wednesday thursday friday saturday sunday january february march
april may june july august september october november december zero one two
three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy
eighty ninety hundred thousand million billion first second third
""".split())

# 論文常見、但不需要測驗的縮寫字
SKIP = {"etc", "et", "al", "fig", "figs", "eq", "vs", "ie", "eg", "doi", "http",
        "https", "www"}

# 單字：字母開頭，中間可以有數字、撇號、連字號（p53、don't、well-known）
TOKEN = re.compile(r"[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*")


def load_wordlist(data: bytes):
    """讀 NGSL 的 CSV。回傳 (原形集合, {任一字形: 原形})。

    支援官方的 lemmatized 檔（每列：原形,變化形,...）和 stats 檔（第一欄是原形）。
    以 # 開頭的是說明文字。
    """
    text = data.decode("utf-8-sig", errors="replace")
    heads, forms = set(), {}
    for row in csv.reader(io.StringIO(text)):
        if not row or row[0].lstrip().startswith("#"):
            continue
        head = row[0].strip().lower()
        if head in ("lemma", "word", "headword") or not re.fullmatch(r"[a-z][a-z'\-]*", head):
            continue
        heads.add(head)
        forms[head] = head
        for cell in row[1:]:
            form = cell.strip().lower()
            if re.fullmatch(r"[a-z][a-z'\-]*", form):
                forms.setdefault(form, head)
    return heads, forms


def base_form(word: str, forms: dict) -> str:
    """詞形還原：studies → study。先查 NGSL 字表，查不到再用 simplemma。"""
    word = word.lower()
    if word in forms:
        return forms[word]
    lemma = simplemma.lemmatize(word, lang="en").lower()
    return forms.get(lemma, lemma)


def split_sentences(text: str) -> list:
    """用句號、問號、驚嘆號和空行切句子。"""
    text = re.sub(r"(?<=[A-Za-z])-\n(?=[a-z])", "", text)  # 接回 PDF 斷行的字
    text = re.sub(r"\b(e\.g|i\.e|et al|Fig|vs)\.", lambda m: m.group(1).replace(".", "") , text)
    parts = re.split(r"(?<=[.!?])[\"'”’)\]]*\s+|\n\s*\n", text)
    return [" ".join(p.split()) for p in parts if p.strip()]


@dataclass
class Word:
    lemma: str                                    # 字典原形
    count: int = 0                                # 出現次數
    order: int = 0                                # 第一次出現的順序
    surfaces: list = field(default_factory=list)  # 文章裡實際的寫法
    sentence: str = ""                            # 第一個出現的句子


def analyze(text: str, forms: dict):
    """找出 NGSL 以外的生字。

    回傳 (依出現次數排序的 Word 清單, 統計資料 Counter)
    """
    found = {}
    stats = Counter()
    lower_seen, mid_capital = set(), set()  # 用來判斷專有名詞
    position = 0

    for sentence in split_sentences(text):
        for index, match in enumerate(TOKEN.finditer(sentence)):
            raw = match.group().replace("’", "'")
            stats["總字數"] += 1

            if any(ch.isdigit() for ch in raw):
                stats["略過：含數字"] += 1
                continue
            if raw.lower().endswith("'s"):
                raw = raw[:-2]
            if "'" in raw:  # don't、we're 之類的縮寫都是基礎字
                stats["略過：基礎字"] += 1
                continue
            if sum(ch.isupper() for ch in raw) >= 2:  # DNA、mRNA
                stats["略過：縮寫"] += 1
                continue
            lower = raw.lower()
            if len(lower) < 3 or lower in SKIP:
                stats["略過：太短或常見縮寫"] += 1
                continue

            if "-" in lower:  # 每一段都是基礎字（well-known）就略過
                parts = lower.split("-")
                if all(len(p) < 3 or base_form(p, forms) in forms
                       or p in SUPPLEMENT for p in parts):
                    stats["略過：基礎字"] += 1
                    continue
                lemma = lower
            else:
                lemma = base_form(lower, forms)

            if lower in forms or lemma in forms or lower in SUPPLEMENT:
                stats["略過：基礎字"] += 1
                continue

            if raw[0].islower():
                lower_seen.add(lemma)
            elif index > 0:
                mid_capital.add(lemma)

            word = found.get(lemma)
            if word is None:
                position += 1
                word = found[lemma] = Word(lemma, order=position, sentence=sentence)
            word.count += 1
            if lower not in word.surfaces:
                word.surfaces.append(lower)

    # 句子中間出現過大寫、而且從沒用小寫出現過 → 當成人名、地名
    for lemma in mid_capital - lower_seen:
        stats["略過：專有名詞"] += found.pop(lemma).count

    ranked = sorted(found.values(), key=lambda w: (-w.count, w.order))
    return ranked, stats


def pick(ranked: list, known: set, limit: int) -> list:
    """排除使用者認識的字，取前 limit 個。"""
    return [w for w in ranked if w.lemma not in known][:limit]
