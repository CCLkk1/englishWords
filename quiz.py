"""測驗：檢查題目、計分、錯題紀錄（固定規則，屬於「Python 程式」）。

AI 出的題目不一定正確。這裡擋掉「格式上」有問題的題目；
「意思上」有沒有第二個正確答案，只有人看得出來。
"""

import csv
import io
import json
import random
import re
from dataclasses import dataclass

BLANK = "_____"


@dataclass
class Question:
    word: str         # 考的單字（原形）
    question: str     # 含一個空格的句子
    options: list     # 4 個選項
    answer: str       # 正確選項
    explanation: str = ""


def check_question(item, targets: dict):
    """檢查一題。targets = {原形: [各種寫法]}。

    通過回傳 (Question, "")，不通過回傳 (None, 原因)。
    """
    if not isinstance(item, dict):
        return None, "格式不對"
    text = re.sub(r"_{2,}", BLANK, str(item.get("question", "")).strip())
    word = str(item.get("word", "")).strip().lower()
    answer = str(item.get("answer", "")).strip()
    options = item.get("options")

    if text.count(BLANK) != 1:
        return None, "題目必須剛好有一個空格"
    if not isinstance(options, list) or len(options) != 4:
        return None, "選項必須是 4 個"
    options = [str(o).strip() for o in options]
    if any(not o for o in options):
        return None, "有空白選項"
    lowered = [o.lower() for o in options]
    if len(set(lowered)) != 4:
        return None, "選項重複"
    if answer.lower() not in lowered:
        return None, "答案不在選項裡"
    if word not in targets:
        return None, "考了指定以外的單字"

    forms = {word, answer.lower(), *targets[word]}
    if any(re.search(rf"\b{re.escape(f)}\b", text, re.IGNORECASE) for f in forms):
        return None, "題目裡直接出現答案"

    answer = options[lowered.index(answer.lower())]
    return Question(word, text, options, answer,
                    str(item.get("explanation", "")).strip()), ""


def build_quiz(items, targets: dict, size: int = 5):
    """回傳 (通過檢查的題目, 被擋掉的 [(題目文字, 原因)])。"""
    if not isinstance(items, list):
        return [], [("", "AI 沒有回傳題目清單")]
    good, bad, used = [], [], set()
    for item in items:
        question, reason = check_question(item, targets)
        if question and question.word in used:
            question, reason = None, "同一個單字重複出題"
        if question:
            used.add(question.word)
            random.shuffle(question.options)  # 避免答案老是在同一個位置
            good.append(question)
        else:
            text = item.get("question", "") if isinstance(item, dict) else str(item)
            bad.append((str(text), reason))
    return good[:size], bad


def simple_quiz(words: list, size: int = 5) -> list:
    """不用 AI 的備用測驗：把原文句子挖空，選項用其他生字。"""
    if len(words) < 4:
        return []
    quiz = []
    for w in words:
        forms = sorted(w.surfaces, key=len, reverse=True)
        pattern = re.compile(
            r"\b(" + "|".join(map(re.escape, forms)) + r")(?:['’]s)?\b", re.IGNORECASE)
        text, found = pattern.subn(BLANK, w.sentence)
        if not found:
            continue
        text = text.replace(BLANK, "\0", 1).replace(BLANK, "……").replace("\0", BLANK)
        others = [o.lemma for o in words if o.lemma != w.lemma
                  and not any(f in w.sentence.lower() for f in o.surfaces)]
        if len(others) < 3:
            others = [o.lemma for o in words if o.lemma != w.lemma]
        options = random.sample(others, 3) + [w.lemma]
        random.shuffle(options)
        quiz.append(Question(w.lemma, text, options, w.lemma, f"原文：{w.sentence}"))
        if len(quiz) == size:
            break
    return quiz


# ---------------------------------------------------------------- 學習紀錄

HEADER = ["類型", "單字", "中文解釋", "題目", "選項", "答案", "答錯次數", "備註"]
KNOWN, WRONG, FLAGGED, FAVORITE = "認識", "錯題", "有問題的題目", "收藏"


def empty_record() -> dict:
    return {"known": set(), "wrong": {}, "flagged": [], "favorite": {}}


def grade(record: dict, questions: list, choices: list, skipped: set,
          meanings: dict) -> tuple:
    """計分並更新錯題紀錄。skipped 是使用者回報有問題、不計分的題號。

    回傳 (答對題數, 計分題數)
    """
    right = total = 0
    for number, (q, choice) in enumerate(zip(questions, choices)):
        if number in skipped:
            continue
        total += 1
        old = record["wrong"].get(q.word)
        if choice == q.answer:
            right += 1
            if old:
                old["corrected"] = True  # 訂正成功，保留紀錄
        else:
            record["wrong"][q.word] = {
                "question": q, "meaning": meanings.get(q.word, ""),
                "times": (old["times"] if old else 0) + 1,
                "corrected": False,
            }
    return right, total


def _safe(text) -> str:
    """避免試算表把內容當公式執行。"""
    text = str(text)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def to_csv(record: dict) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(HEADER)
    # 收藏沿用原本的欄位（原文句子放在「題目」欄），舊的紀錄檔才能照樣匯入
    for word, f in record["favorite"].items():
        writer.writerow([FAVORITE, word, _safe(f["meaning"]), _safe(f["sentence"])]
                        + [""] * 4)
    for word in sorted(record["known"]):
        writer.writerow([KNOWN, word] + [""] * 6)
    for word, w in record["wrong"].items():
        q = w["question"]
        writer.writerow([WRONG, word, _safe(w["meaning"]), _safe(q.question),
                         json.dumps(q.options, ensure_ascii=False), _safe(q.answer),
                         w["times"], "已訂正" if w["corrected"] else ""])
    for q, meaning in record["flagged"]:
        writer.writerow([FLAGGED, q.word, _safe(meaning), _safe(q.question),
                         json.dumps(q.options, ensure_ascii=False), _safe(q.answer),
                         "", ""])
    return buffer.getvalue().encode("utf-8-sig")


def from_csv(data: bytes) -> dict:
    """讀回學習紀錄。格式不對時丟出 ValueError。"""
    try:
        rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        if rows.fieldnames != HEADER:
            raise ValueError("欄位名稱不符")
        record = empty_record()
        for r in rows:
            if r["類型"] == KNOWN:
                record["known"].add(r["單字"])
                continue
            if r["類型"] == FAVORITE:
                record["favorite"][r["單字"]] = {
                    "meaning": r["中文解釋"], "sentence": r["題目"]}
                continue
            q = Question(r["單字"], r["題目"], json.loads(r["選項"]), r["答案"])
            if r["類型"] == WRONG:
                record["wrong"][q.word] = {
                    "question": q, "meaning": r["中文解釋"],
                    "times": int(r["答錯次數"]), "corrected": r["備註"] == "已訂正"}
            elif r["類型"] == FLAGGED:
                record["flagged"].append((q, r["中文解釋"]))
        return record
    except (UnicodeDecodeError, KeyError, TypeError, csv.Error) as error:
        raise ValueError(str(error)) from error


def merge(record: dict, other: dict) -> None:
    """把匯入的紀錄併進目前的紀錄。"""
    record["known"] |= other["known"]
    record["wrong"].update(other["wrong"])
    for word, item in other["favorite"].items():
        old = record["favorite"].get(word)
        if not old or item["meaning"]:  # 匯入的空白解釋不蓋掉現有的
            record["favorite"][word] = item
    seen = {q.question for q, _ in record["flagged"]}
    record["flagged"] += [x for x in other["flagged"] if x[0].question not in seen]
