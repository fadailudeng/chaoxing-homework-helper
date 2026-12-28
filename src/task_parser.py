"""从作答页提取题干、选项、示例、代码模板和附件要求。"""
from __future__ import annotations

import copy
import re
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag

from parser import looks_like_login_page, looks_like_verify_page  # noqa: F401

# 以下控件标记题干结束。
_STEM_END_ID_PREFIX = ("answertype", "answer", "procedural-", "answerInfo")
_STEM_END_CLASS = ("clear", "stem_answer2")

_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")

_RE_SCORE = re.compile(r"(\d+(?:\.\d+)?)\s*分")
_RE_NUMBER = re.compile(r"^\s*(\d+)\s*[.、]")

_KIND_RULES = (
    ("代码题", ("程序题", "编程题", "代码题")),
    ("单选", ("单选题", "单选")),
    ("多选", ("多选题", "多选")),
    ("判断", ("判断题", "判断")),
    ("填空", ("填空题", "填空")),
    ("简答", ("简答题", "简答", "论述题", "名词解释")),
)


# 中文句子里的行内代码不能被拆到下一行。
_BLOCK_TAGS = frozenset((
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol",
    "pre", "table", "thead", "tbody", "tr", "td", "th",
    "section", "article", "blockquote", "hr", "br",
))


def _extract_text(root: Tag) -> str:
    """保留块级元素之间的换行，连接行内文本。"""
    parts: list[str] = []
    for node in root.descendants:
        if isinstance(node, NavigableString):
            parts.append(re.sub(r"[ \t]+", " ", str(node)))
        elif isinstance(node, Tag) and node.name in _BLOCK_TAGS:
            parts.append("\n")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in "".join(parts).splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _clean_pre(el: Tag) -> str:
    """保留示例代码的缩进和换行。"""
    clone = copy.copy(el)
    for junk in clone.select(".code-tool-wrap"):
        junk.decompose()
    return clone.get_text().strip("\n")


def _text(el: Any) -> str:
    """按元素类型读取可见文字。"""
    if el is None:
        return ""
    if not isinstance(el, Tag):
        return str(el).strip()
    if el.name == "pre":
        return _clean_pre(el)

    clone = copy.copy(el)
    stash: list[str] = []
    for pre in clone.select("pre"):
        stash.append(_clean_pre(pre))
        pre.replace_with(f"\x00{len(stash) - 1}\x00")

    out = _extract_text(clone)
    for i, code in enumerate(stash):
        out = out.replace(f"\x00{i}\x00", code)
    return out


def _is_stem_end(el: Tag) -> bool:
    """识别题干后的作答控件。"""
    if el.name == "input":
        eid = str(el.get("id") or "")
        if eid.startswith(_STEM_END_ID_PREFIX):
            return True
    eid = str(el.get("id") or "")
    if eid.startswith("procedural-") or eid.startswith("answerInfo"):
        return True
    return bool(set(el.get("class") or []) & set(_STEM_END_CLASS))


def _collect_stem(header: Tag | None) -> list[Any]:
    """收集题目标题与作答区之间的内容。"""
    if header is None:
        return []
    out: list[Any] = []
    for sib in header.next_siblings:
        if isinstance(sib, NavigableString):
            if str(sib).strip():
                out.append(sib)
            continue
        if not isinstance(sib, Tag):
            continue
        if _is_stem_end(sib):
            break
        out.append(sib)
    return out


def _split_sections(stem: list[Any]) -> tuple[dict[str, str], str]:
    """按小节标题拆分题干。"""
    sections: dict[str, list[str]] = {}
    current = "_intro"
    sections[current] = []

    for el in stem:
        if isinstance(el, Tag) and el.name in _HEADING_TAGS:
            title = _text(el)
            if title:
                current = title
                sections.setdefault(current, [])
                continue
        piece = _text(el)
        if piece:
            sections.setdefault(current, []).append(piece)

    merged = {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}
    body = "\n".join(p for p in merged.values() if p).strip()
    return merged, body


def parse_score(text: str | None) -> float | None:
    """读取分值，允许小数。"""
    m = _RE_SCORE.search(text or "")
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_number(text: str | None) -> int | None:
    """读取题号。"""
    m = _RE_NUMBER.match(text or "")
    return int(m.group(1)) if m else None


def answer_kind(typename: str, div: Tag) -> str:
    """结合题型名称和页面控件判断作答方式。"""
    name = typename or ""
    for kind, keys in _KIND_RULES:
        if any(k in name for k in keys):
            if div.select_one("input[type=radio]"):
                return kind
            if div.select_one("input[type=checkbox]"):
                return "多选"
            return kind
    if div.select_one("div.proceduralQue"):
        return "代码题"
    if div.select_one("input[type=file]"):
        return "附件上传"
    if div.select_one("input[type=radio]"):
        return "单选"
    if div.select_one("input[type=checkbox]"):
        return "多选"
    if div.select_one("textarea"):
        return "文本输入"
    return "未知"


def need_upload(div: Tag) -> bool:
    """检查是否要求上传附件。"""
    if div.select_one("input[type=file]"):
        return True
    return "上传附件" in _text(div) or "附件" in _text(div)


def _collect_options(div: Tag, stem: list[Any]) -> list[str]:
    """读取选项并去除嵌套元素造成的重复。"""
    opts: list[str] = []

    for box in div.select("div.answerBg"):
        # 单选和多选分别使用 num_option 和 num_option_dx。
        letter_el = box.select_one('[class*="num_option"]')
        letter = ""
        if letter_el is not None:
            letter = str(letter_el.get("data") or _text(letter_el)).strip()
        body = _text(box.select_one("div.answer_p")) or _text(box)
        if body:
            opts.append(f"{letter}. {body}" if letter else body)

    if not opts:
        for box in div.select("li"):
            if box.select_one("input[type=radio], input[type=checkbox]") is None:
                continue
            label = _text(box.select_one("label")) or _text(box)
            if label:
                opts.append(label)

    if not opts:
        for el in stem:
            if isinstance(el, Tag) and el.name == "ul":
                for li in el.select("li"):
                    t = _text(li)
                    if t:
                        opts.append(t)
                if opts:
                    break

    seen: set[str] = set()
    uniq: list[str] = []
    for o in opts:
        if o not in seen:
            seen.add(o)
            uniq.append(o)
    return uniq


def _header_stem(header: Tag | None) -> str:
    """提取写在标题行内的题干，去掉题号和分值。"""
    if header is None:
        return ""
    clone = copy.copy(header)
    for junk in clone.select("span.colorShallow"):
        junk.decompose()
    return _RE_NUMBER.sub("", _text(clone), count=1).strip()


def parse_question(div: Tag, section: str = "") -> dict[str, Any]:
    """提取一道题及其所属的大题标题。"""
    qid = str(div.get("data") or div.get("id") or "").replace("question", "")
    typename = str(div.get("typename") or "").strip()

    header = div.select_one("h3.mark_name")
    score = parse_score(_text(header))
    number = parse_number(_text(header))
    header_text = _header_stem(header)

    stem = _collect_stem(header)
    sections, body_text = _split_sections(stem)
    body_html = "".join(str(el) for el in stem).strip()

    # 不同版本的标题可能在 h3 内，也可能紧跟 h3。
    title = ""
    h1 = header.select_one("h1") if header is not None else None
    if h1 is not None:
        title = _text(h1)
    if not title:
        for el in stem:
            if isinstance(el, Tag) and el.name == "h1":
                title = _text(el)
                break

    if header_text and header_text != title:
        existing = sections.pop("_intro", "")
        merged = f"{header_text}\n{existing}".strip() if existing else header_text
        sections = {"_intro": merged, **sections}
        body_text = f"{header_text}\n{body_text}".strip()

    # 编辑器弹窗也含有 pre，示例代码只能从题干取。
    blocks: list[dict[str, str]] = []
    for el in stem:
        if not isinstance(el, Tag):
            continue
        pres = [el] if el.name == "pre" else el.select("pre")
        for pre in pres:
            code = pre.select_one("code")
            lang = _text(pre.select_one(".code-lang"))
            text = _text(code) if code is not None else _text(pre)
            if text:
                blocks.append({"lang": lang, "text": text})

    tpl_el = div.select_one("textarea.code-editor")
    code_template = tpl_el.get_text().strip("\r\n") if tpl_el is not None else ""

    lang_input = div.select_one("input.languageSelect")
    warnings: list[str] = []
    if not typename:
        warnings.append("题型未标明")
    if not body_text:
        warnings.append("题干未能读取，请到学习通查看")
    options = _collect_options(div, stem)
    if not options and typename and ("选择" in typename or typename in ("单选题", "多选题")):
        warnings.append("选项未能读取，请到学习通查看")

    return {
        "qid": qid,
        "number": number,
        "typename": typename,
        "score": score,
        "section": section,
        "title": title,
        "body_text": body_text,
        "body_html": body_html,
        "sections": sections,
        "code_blocks": blocks,
        "code_template": code_template,
        "options": options,
        "answer_kind": answer_kind(typename, div),
        "blank_count": len(div.select('textarea[id^="answerEditor"], input[type=text]')) if "填空" in typename else 0,
        "need_upload": need_upload(div),
        "language": str(lang_input.get("value")) if lang_input is not None else "",
        "warnings": warnings,
    }


def _section_titles(soup: Tag) -> dict[int, str]:
    """将大题标题对应到各道小题。"""
    found: dict[int, str] = {}
    current = ""
    for el in soup.descendants:
        if not isinstance(el, Tag):
            continue
        classes = el.get("class") or []
        if el.name == "h2" and "type_tit" in classes:
            current = _text(el)
        elif el.name == "div" and "questionLi" in classes:
            found[id(el)] = current
    return found


def parse_task_page(html: str) -> dict[str, Any]:
    """解析完整作业页。遇到章节进度限制时保留页面给出的要求。"""
    soup = BeautifulSoup(html or "", "lxml")
    title_el = soup.find("title")
    page_title = _text(title_el)

    divs = soup.select("div.questionLi")
    sections_of = _section_titles(soup)
    questions = [parse_question(d, sections_of.get(id(d), "")) for d in divs]

    warnings: list[str] = []
    fallback = ""
    requirement = ""
    if not questions:
        body = soup.find("body") or soup
        fallback = _text(body)[:5000]
        # 区分章节进度限制与页面解析失败。
        match = re.search(r"章节任务点未完成\s*(\d{1,3}(?:\.\d+)?)\s*[%％]\s*[，,。]?\s*不能做作业",
                          fallback)
        if match:
            requirement = f"请先在学习通完成至少 {match[1]}% 的章节任务点，再查看作业。"
        warnings.append(requirement or "没有读到题目，请打开学习通查看原文。")

    return {
        "ok": bool(questions),
        "page_title": page_title,
        "questions": questions,
        "summary": summarize(questions),
        "fallback_text": fallback,
        "requirement": requirement,
        "warnings": warnings,
    }


def summarize(questions: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总题数、分值和作答方式。"""
    kinds: dict[str, int] = {}
    for q in questions:
        kinds[q["answer_kind"]] = kinds.get(q["answer_kind"], 0) + 1
    total_score = sum(q["score"] or 0 for q in questions)
    return {
        "total": len(questions),
        "score": round(total_score, 1) if total_score else None,
        "kinds": kinds,
        "need_upload": sum(1 for q in questions if q["need_upload"]),
    }
