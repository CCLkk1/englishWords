"""讀前單字測驗機 — 網頁畫面。執行方式：streamlit run app.py"""

import re
import uuid
from pathlib import Path

import streamlit as st

import ai
import quiz
import words

SAMPLE = """Photosynthesis is the process by which plants convert light energy into chemical energy. Inside each chloroplast, pigments called chlorophyll absorb sunlight. The absorbed energy drives the synthesis of glucose from carbon dioxide and water.

Scientists have studied photosynthesis for centuries. Early experiments demonstrated that plants release oxygen. Later research revealed that the oxygen originates from water rather than from carbon dioxide. Chlorophyll reflects green light, which explains why most leaves appear green. When chlorophyll degrades in autumn, other pigments become visible."""

st.set_page_config(page_title="讀前單字測驗機", page_icon="📖")

state = st.session_state
state.setdefault("record", quiz.empty_record())
state.setdefault("analysis", None)   # (生字排序, 統計)
state.setdefault("article", "")
state.setdefault("meanings", {})
state.setdefault("quiz", None)       # {"id", "questions", "bad", "source"}
state.setdefault("result", None)
state.setdefault("raw", "")
state.setdefault("model", "")
record = state.record


@st.cache_data
def cached_wordlist(data: bytes):
    return words.load_wordlist(data)


def find_wordlist_file():
    """找和 app.py 放在一起的 NGSL 檔案。"""
    files = sorted(Path(__file__).parent.glob("*.csv"))
    named = [f for f in files if f.name.lower().startswith("ngsl")]
    lemmatized = [f for f in named if "lemmatized" in f.name.lower()]
    return (lemmatized or named or [None])[0]


def secret_key():
    try:
        return st.secrets.get("GEMINI_API_KEY", "")
    except FileNotFoundError:
        return ""


def escape(text: str) -> str:
    """避免文章裡的符號被當成排版指令。"""
    return re.sub(r"([\\`*_{}\[\]<>()#+\-.!|$~:])", r"\\\1", text)


def highlight(text: str, targets: list) -> str:
    forms = sorted({f for w in targets for f in w.surfaces}, key=len, reverse=True)
    if not forms:
        return escape(text)
    pattern = re.compile(r"(?<![A-Za-z])(" + "|".join(map(re.escape, forms))
                         + r")(?![A-Za-z])", re.IGNORECASE)
    pieces = pattern.split(text)
    return "".join(f"**:orange[{escape(p)}]**" if i % 2 else escape(p)
                   for i, p in enumerate(pieces))


def mark_known(lemma: str):
    record["known"].add(lemma)


def toggle_favorite(lemma: str, meaning: str, sentence: str):
    if record["favorite"].pop(lemma, None) is None:
        record["favorite"][lemma] = {"meaning": meaning, "sentence": sentence}


def remove_favorite(lemma: str):
    record["favorite"].pop(lemma, None)


def new_quiz(questions: list, bad: list, source: str):
    state.quiz = {"id": uuid.uuid4().hex[:8], "questions": questions,
                  "bad": bad, "source": source}
    state.result = None


# ---------------------------------------------------------------- 側欄

with st.sidebar:
    st.header("設定")
    limit = st.slider("每次學幾個生字", 5, 15, 10)

    api_key = secret_key()
    if not api_key:
        api_key = st.text_input(
            "Gemini API 金鑰", type="password",
            help="到 aistudio.google.com/apikey 免費申請").strip()

    with st.expander(f"⭐ 收藏（{len(record['favorite'])}）"):
        if not record["favorite"]:
            st.caption("在單字卡按「☆ 收藏」，就會列在這裡。")
        for word, item in record["favorite"].items():
            st.markdown(f"**{escape(word)}**　{escape(item['meaning'])}")
            st.caption(escape(item["sentence"][:250]))
            st.button("移除", key=f"unfav-{word}",
                      on_click=remove_favorite, args=(word,))

    st.header("學習紀錄")
    st.caption(f"認識 {len(record['known'])} 字｜錯題 {len(record['wrong'])} 字｜"
               f"回報 {len(record['flagged'])} 題｜收藏 {len(record['favorite'])} 字")
    st.caption("關掉網頁後紀錄會消失，離開前請下載，下次再匯入。")
    st.download_button("下載學習紀錄", quiz.to_csv(record), "learning.csv", "text/csv")
    backup = st.file_uploader("上次的學習紀錄", type=["csv"])
    if st.button("匯入紀錄", disabled=backup is None):
        try:
            quiz.merge(record, quiz.from_csv(backup.getvalue()))
        except ValueError:
            st.error("這個檔案不是本 App 下載的學習紀錄。")
        else:
            st.rerun()

# ---------------------------------------------------------------- 字表

st.title("📖 讀前單字測驗機")
st.caption("讀文章之前，先掌握你不熟的單字。")

path = find_wordlist_file()
if path:
    data = path.read_bytes()
else:
    st.warning("找不到 NGSL 字表。請到官方網站下載 "
               "[NGSL 1.2 lemmatized for research]"
               "(https://www.newgeneralservicelist.com/new-general-service-list)，"
               "和 app.py 放在一起，或先在這裡上傳。")
    upload = st.file_uploader("上傳 NGSL CSV", type=["csv"], key="ngsl")
    if upload is None:
        st.stop()
    data = upload.getvalue()

heads, forms = cached_wordlist(data)
if len(heads) == words.NGSL_SIZE:
    st.caption(f"✅ 基礎字表：NGSL 1.2（{len(heads)} 字，CC BY-SA 4.0）")
else:
    st.warning(f"這個字表讀到 {len(heads)} 字，NGSL 1.2 應該是 {words.NGSL_SIZE} 字，"
               "請確認下載的檔案。")
if not heads:
    st.stop()

tab_read, tab_quiz, tab_review = st.tabs(["① 讀前單字", "② 測驗", "③ 錯題複習"])

# ---------------------------------------------------------------- ① 讀前單字

with tab_read:
    if st.button("放入範例文章"):
        state.text = SAMPLE
    text = st.text_area("貼上想讀的英文段落", key="text", height=220,
                        max_chars=20000)
    if st.button("分析單字", type="primary"):
        if not text.strip():
            st.error("請先貼上文章。")
        else:
            state.analysis = words.analyze(text, forms)
            state.article = text
            state.meanings, state.quiz, state.result, state.raw = {}, None, None, ""

    if state.analysis:
        if text != state.article:
            st.info("文章改過了，請再按一次「分析單字」。")
        ranked, stats = state.analysis
        chosen = words.pick(ranked, record["known"], limit)

        with st.expander("篩選過程（全部由 Python 完成）"):
            for name, number in stats.items():
                st.text(f"{name}：{number}")
            st.text(f"NGSL 以外的不同單字：{len(ranked)}")

        if not chosen:
            st.success("沒有需要學的生字，可以直接開始讀。")
        else:
            st.subheader(f"讀之前先看這 {len(chosen)} 個字")
            st.caption("認識的字請按「我認識」，下一個生字會自動補上。想留下來複習的字按「☆ 收藏」。")
            for w in chosen:
                with st.container(border=True):
                    left, right = st.columns([4, 1])
                    meaning = state.meanings.get(w.lemma)
                    left.markdown(f"**{escape(w.lemma)}**　出現 {w.count} 次"
                                  + (f"　→　{escape(meaning)}" if meaning else ""))
                    left.caption(escape(w.sentence[:250]))
                    right.button(
                        "★ 已收藏" if w.lemma in record["favorite"] else "☆ 收藏",
                        key=f"fav-{w.lemma}", on_click=toggle_favorite,
                        args=(w.lemma, meaning or "", w.sentence))
                    right.button("我認識", key=f"known-{w.lemma}",
                                 on_click=mark_known, args=(w.lemma,))

            st.write("---")
            st.caption("按下下面的 AI 按鈕後，這些生字和所在句子會傳給 Google。"
                       "免費方案的內容可能被用來改進產品，不要貼機密或未發表的文章。")
            if not api_key:
                st.info("要看中文解釋和 AI 題目，請在左側欄貼上 Gemini API 金鑰"
                        "（手機請點左上角 >>）。")
            if st.button("AI 解釋單字並出 5 題", disabled=not api_key):
                targets = {w.lemma: w.surfaces for w in chosen}
                try:
                    with st.spinner("Gemini 出題中…"):
                        reply, state.model = ai.ask_gemini(
                            ai.build_prompt(chosen, min(5, len(chosen))), api_key)
                    state.raw = reply
                    meanings, items = ai.parse_reply(reply, set(targets))
                except ValueError as error:
                    st.error(f"看不懂 AI 的回答，請再按一次。（{error}）")
                except Exception as error:
                    st.error(ai.friendly_error(error))
                else:
                    state.meanings = meanings
                    for w in chosen:  # 先收藏、後解釋的字，補上中文
                        item = record["favorite"].get(w.lemma)
                        if item and not item["meaning"] and item["sentence"] == w.sentence:
                            item["meaning"] = meanings.get(w.lemma, "")
                    new_quiz(*quiz.build_quiz(items, targets), "Gemini")
                    st.rerun()
            if st.button("不用 AI，用原文句子出題", disabled=len(chosen) < 4):
                new_quiz(quiz.simple_quiz(chosen), [], "原文挖空")
                st.success("題目出好了，請點上面的「② 測驗」。")

            if state.quiz and state.quiz["source"] == "Gemini":
                st.success("解釋和題目出好了。看完單字、讀完文章，再到「② 測驗」。")

        if state.raw:
            with st.expander(f"原始回答，模型 {state.model}（做測試紀錄時截這裡）"):
                st.code(state.raw, language="json")

        with st.expander("開始閱讀（生字會標成橘色）", expanded=False):
            for paragraph in re.split(r"\n\s*\n", state.article):
                st.markdown(highlight(paragraph, chosen))

# ---------------------------------------------------------------- ② 測驗

with tab_quiz:
    current = state.quiz
    if not current or not current["questions"]:
        st.write("先到「① 讀前單字」分析文章並出題。")
    else:
        questions, qid = current["questions"], current["id"]
        st.caption(f"題目來源：{current['source']}，共 {len(questions)} 題")
        choices, skipped = [], set()
        for n, q in enumerate(questions):
            st.markdown(f"**第 {n + 1} 題**　{escape(q.question)}")
            choices.append(st.radio(
                f"第 {n + 1} 題選項", q.options, index=None,
                key=f"a-{qid}-{n}", label_visibility="collapsed",
                disabled=state.result is not None))
            if st.checkbox("這題有問題（不計分，存進紀錄）", key=f"f-{qid}-{n}",
                           disabled=state.result is not None):
                skipped.add(n)

        if state.result is None and st.button("交卷", type="primary"):
            if any(c is None and n not in skipped for n, c in enumerate(choices)):
                st.error("還有題目沒作答。")
            else:
                right, total = quiz.grade(record, questions, choices, skipped,
                                          state.meanings)
                record["flagged"] += [
                    (questions[n], state.meanings.get(questions[n].word, ""))
                    for n in sorted(skipped)]
                state.result = (right, total, choices, skipped)
                st.rerun()

        if state.result:
            right, total, picked, ignored = state.result
            st.subheader(f"得分：{right} / {total}")
            for n, q in enumerate(questions):
                if n in ignored:
                    st.info(f"第 {n + 1} 題：已回報，不計分")
                elif picked[n] == q.answer:
                    st.success(f"第 {n + 1} 題：答對（{q.answer}）")
                else:
                    st.error(f"第 {n + 1} 題：答錯，正解是 {q.answer}")
                if q.explanation:
                    st.caption(escape(q.explanation))

    if current and current["bad"]:
        with st.expander(f"Python 擋掉了 {len(current['bad'])} 題"
                         "（可當 AI 出錯紀錄）"):
            for text_, reason in current["bad"]:
                st.text(f"{reason}：{text_}")

# ---------------------------------------------------------------- ③ 錯題複習

with tab_review:
    pending = {k: v for k, v in record["wrong"].items() if not v["corrected"]}
    if not pending:
        st.write("目前沒有需要訂正的錯題。")
    for word, item in pending.items():
        q = item["question"]
        with st.container(border=True):
            st.markdown(f"答錯 {item['times']} 次　{escape(q.question)}")
            answer = st.radio("再選一次", q.options, index=None,
                              key=f"r-{word}-{item['times']}")
            if answer == q.answer:
                st.success(f"答對了！{escape(word)}　{escape(item['meaning'])}")
                st.button("從複習清單移除", key=f"done-{word}",
                          on_click=item.update, kwargs={"corrected": True})
            elif answer:
                st.error("再想想看。")
