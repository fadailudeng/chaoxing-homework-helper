"""检查题干、选项、代码和作答要求的解析。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import task_parser as T  # noqa: E402

# 编程题的标题位于题型之后。
PROGRAM_Q = """
<div class="padBom50 questionLi fontLabel singleQuesId" typename="程序题"
     id="question800001" data="800001">
  <h3 class="mark_name colorDeep"><span class="colorShallow">(程序题, 25分)</span></h3>
  <h1>题目 1：筛选借阅记录</h1>
  <p><span>给出若干天的借阅记录。第一行输入整数<strong>n</strong>，保证 n &gt;= 3；</span></p>
  <h3>示例输入</h3>
  <pre class="line-numbers"><div class="code-tool-wrap"><div class="code-lang fl">Plain Text</div></div><code class="language-plain">4
2025-01-01 12 20</code></pre>
  <h3>作答要求</h3>
  <p><span>请使用 <strong>shape</strong> 和 <strong>iloc</strong>。不要输出额外文字。</span></p>
  <div class="clear"></div>
  <input type="hidden" id="answertype800001" value="17">
  <input type="hidden" id="answer800001" value="">
  <div id="procedural-800001" class="proceduralQue" data="800001">
    <input type="hidden" class="languageSelect" id="languageSelect800001" value="22">
    <div class="stem_answer2">
      <div class="maskBox reset-mask" style="display:none">
        <pre><code>编辑器弹窗中的示例代码</code></pre>
      </div>
    </div>
  </div>
</div>
"""

# 模拟单选题。
SINGLE_Q = """
<div class="questionLi" typename="单选题" id="question900001" data="900001">
  <h3 class="mark_name"><span class="colorShallow">(单选题, 2分)</span></h3>
  <h1>下列哪个是 Pandas 读取 CSV 的函数？</h1>
  <ul class="Zy_ulTop">
    <li><label><input type="radio" name="ans900001" value="A">read_csv</label></li>
    <li><label><input type="radio" name="ans900001" value="B">read_excel</label></li>
    <li><label><input type="radio" name="ans900001" value="C">open_csv</label></li>
  </ul>
  <div class="clear"></div>
  <input type="hidden" id="answertype900001" value="0">
</div>
"""

# 模拟多选题和附件。
MULTI_Q = """
<div class="questionLi" typename="多选题" id="question900002" data="900002">
  <h3 class="mark_name"><span class="colorShallow">(多选题, 4分)</span></h3>
  <h1>下列属于 DataFrame 属性的有？</h1>
  <ul>
    <li><label><input type="checkbox" value="A">shape</label></li>
    <li><label><input type="checkbox" value="B">columns</label></li>
  </ul>
  <div class="clear"></div>
</div>
"""

UPLOAD_Q = """
<div class="questionLi" typename="简答题" id="question900003" data="900003">
  <h3 class="mark_name"><span class="colorShallow">(简答题, 20分)</span></h3>
  <h1>请提交本项目的设计文档</h1>
  <p>完成后请上传附件。</p>
  <div class="clear"></div>
</div>
"""

# 题干和题号同在 h3，选项位于作答区。
INLINE_CHOICE_Q = """
<div class="padBom50 questionLi fontLabel singleQuesId" typename="单选题"
     id="question800002" data="800002" aria-label="题目 1. ">
  <h3 class="mark_name colorDeep fontLabel workTextWrap" tabindex="0" role="option">1.
    <span class="colorShallow">(单选题, 1分)</span>
    用队列保存图书预约记录，最先到达的预约会在(&nbsp;&nbsp;&nbsp;&nbsp;)被处理。
  </h3>
  <div class="clear"></div>
  <input type="hidden" id="answertype800002" name="answertype800002" value="0" />
  <input type="hidden" id="answer800002" name="answer800002" value="" />
  <div class="stem_answer qtDetail">
    <div class="clearfix answerBg workTextWrap">
      <span class="choice800002 num_option fl" data="A">A</span>
      <div class="fl answer_p"><p>所有后续预约之前</p></div>
    </div>
    <div class="clearfix answerBg workTextWrap">
      <span class="choice800002 num_option fl" data="B">B</span>
      <div class="fl answer_p"><p>所有后续预约之后</p></div>
    </div>
    <div class="clearfix answerBg workTextWrap">
      <span class="choice800002 num_option fl" data="C">C</span>
      <div class="fl answer_p"><p>最后一条预约之前</p></div>
    </div>
    <div class="clearfix answerBg workTextWrap">
      <span class="choice800002 num_option fl" data="D">D</span>
      <div class="fl answer_p"><p>队列清空之后</p></div>
    </div>
  </div>
</div>
"""

# 标题嵌套在 h3 内，模板放在编辑器的 textarea 中。
NESTED_PROGRAM_Q = """
<div class="padBom50 questionLi fontLabel singleQuesId" typename="程序题"
     id="question800003" data="800003" aria-label="题目 1. ">
  <h3 class="mark_name colorDeep fontLabel workTextWrap" tabindex="0" role="option">1.
    <span class="colorShallow">(程序题, 25分)</span>
    <h1>题目 1：统计一周内的借书量</h1>
  </h3>
  <p><span style="text-wrap-mode: nowrap;">图书馆记录了本周各开放日的借书量。请统计总数。</span></p>
  <h3>输入格式</h3>
  <p><span style="text-wrap-mode: nowrap;">首行是开放天数 n，接下来每行给出一天的借书量。</span></p>
  <h3>作答要求</h3>
  <p><span style="text-wrap-mode: nowrap;">在【在此补充代码】处填写计算过程。</span></p>
  <div class="clear"></div>
  <input type="hidden" id="answertype800003" name="answertype800003" value="17" />
  <input type="hidden" id="answer800003" name="answer800003" value="" />
  <div id="procedural-800003" class="proceduralQue" data="800003">
    <input type="hidden" class="languageSelect" id="languageSelect800003" value="22" />
    <div class="stem_answer2">
      <div class="EidtBox marBom20 codeEditorBoxDiv">
        <textarea class="code-editor">def total_loans(values):
    total = 0
    # 【在此补充代码】
    return total</textarea>
      </div>
    </div>
  </div>
</div>
"""

SECTION_HEAD_1 = '<h2 class="type_tit" tabindex="0" role="option">一. 单选题（共20题，20分）</h2>'
SECTION_HEAD_2 = '<h2 class="type_tit" tabindex="0" role="option">二. 程序题（共3题，100分）</h2>'

# 多选题的选项编号使用 num_option_dx。
INLINE_MULTI_Q = """
<div class="questionLi" typename="多选题" id="question800004" data="800004"
     aria-label="题目 21. ">
  <h3 class="mark_name colorDeep fontLabel workTextWrap" tabindex="0" role="option">21.
    <span class="colorShallow">(多选题, 2分)</span>
    一个空队列依次加入甲、乙、丙，再移除队首。以下描述正确的有(&nbsp;&nbsp;)
  </h3>
  <div class="clear"></div>
  <input type="hidden" id="answertype800004" name="answertype800004" value="1" />
  <input type="hidden" id="answer800004" name="answer800004" value="" />
  <div class="stem_answer qtDetail ">
    <div class="clearfix answerBg workTextWrap" onclick="addMultipleChoice(this);"
         tabindex="0" role="checkbox" aria-label='A 队首元素变为乙选择'
         qid="800004" qtype="1">
      <span aria-hidden="true" data="A" class="choice800004 num_option_dx fl " tabindex="-1">A</span>
      <div aria-hidden="true" class="fl answer_p" tabindex="-1"><p>队首元素变为乙</p></div>
    </div>
    <div class="clearfix answerBg workTextWrap" onclick="addMultipleChoice(this);"
         tabindex="0" role="checkbox" aria-label='B 队列还剩两个元素选择'
         qid="800004" qtype="1">
      <span aria-hidden="true" data="B" class="choice800004 num_option_dx fl " tabindex="-1">B</span>
      <div aria-hidden="true" class="fl answer_p" tabindex="-1"><p>队列还剩两个元素</p></div>
    </div>
  </div>
</div>
"""


def page(*divs: str) -> str:
    return "<html><head><title>作业作答</title></head><body>" + "".join(divs) + "</body></html>"


class TestScoreAndNumber(unittest.TestCase):
    def test_score_from_header(self):
        self.assertEqual(T.parse_score("(程序题, 25分)"), 25.0)
        self.assertEqual(T.parse_score("(多选题, 2.5分)"), 2.5)
        self.assertIsNone(T.parse_score("(程序题)"))
        self.assertIsNone(T.parse_score(""))

    def test_number_from_header(self):
        self.assertEqual(T.parse_number("1."), 1)
        self.assertEqual(T.parse_number("12、"), 12)
        self.assertIsNone(T.parse_number("题目"))


class TestProgramQuestion(unittest.TestCase):
    def setUp(self):
        self.r = T.parse_task_page(page(PROGRAM_Q))
        self.q = self.r["questions"][0]

    def test_page_ok(self):
        self.assertTrue(self.r["ok"])
        self.assertEqual(self.r["warnings"], [])
        self.assertEqual(self.r["page_title"], "作业作答")

    def test_basic_fields(self):
        self.assertEqual(self.q["qid"], "800001")
        self.assertEqual(self.q["typename"], "程序题")
        self.assertEqual(self.q["score"], 25.0)
        self.assertEqual(self.q["answer_kind"], "代码题")
        self.assertEqual(self.q["language"], "22")

    def test_title(self):
        self.assertEqual(self.q["title"], "题目 1：筛选借阅记录")

    def test_sections_split(self):
        self.assertIn("示例输入", self.q["sections"])
        self.assertIn("作答要求", self.q["sections"])
        self.assertIn("2025-01-01", self.q["sections"]["示例输入"])
        self.assertIn("shape", self.q["sections"]["作答要求"])

    def test_inline_tags_not_broken(self):
        # 行内标签两侧的正文应当相连。
        self.assertIn("第一行输入整数n，保证 n >= 3；", self.q["body_text"])
        self.assertNotIn("整数\nn\n", self.q["body_text"])

    def test_code_blocks_only_from_stem(self):
        texts = " ".join(b["text"] for b in self.q["code_blocks"])
        self.assertIn("2025-01-01 12 20", texts)
        self.assertNotIn("编辑器弹窗", texts)
        self.assertEqual(len(self.q["code_blocks"]), 1)
        self.assertEqual(self.q["code_blocks"][0]["lang"], "Plain Text")

    def test_no_options_for_program_question(self):
        self.assertEqual(self.q["options"], [])

    def test_example_block_keeps_newlines(self):
        # 示例输入必须保留换行。
        example = self.q["sections"]["示例输入"]
        self.assertEqual(example.splitlines()[0], "4")
        self.assertIn("2025-01-01 12 20", example.splitlines()[1])

    def test_code_toolbar_text_excluded(self):
        self.assertNotIn("Plain Text", self.q["sections"]["示例输入"])
        self.assertNotIn("Plain Text", self.q["body_text"])

    def test_html_kept_for_fallback(self):
        self.assertIn("<h1>", self.q["body_html"])
        self.assertIn("iloc", self.q["body_html"])


class TestChoiceQuestions(unittest.TestCase):
    """验证单选、多选与附件题。"""

    def test_single_choice(self):
        q = T.parse_task_page(page(SINGLE_Q))["questions"][0]
        self.assertEqual(q["typename"], "单选题")
        self.assertEqual(q["score"], 2.0)
        self.assertEqual(q["answer_kind"], "单选")
        self.assertEqual(len(q["options"]), 3)
        self.assertTrue(any("read_csv" in o for o in q["options"]))

    def test_multi_choice(self):
        q = T.parse_task_page(page(MULTI_Q))["questions"][0]
        self.assertEqual(q["answer_kind"], "多选")
        self.assertEqual(len(q["options"]), 2)

    def test_upload_question(self):
        q = T.parse_task_page(page(UPLOAD_Q))["questions"][0]
        self.assertEqual(q["typename"], "简答题")
        self.assertEqual(q["answer_kind"], "简答")
        self.assertTrue(q["need_upload"])

    def test_summary_counts(self):
        r = T.parse_task_page(page(SINGLE_Q, MULTI_Q, UPLOAD_Q))
        s = r["summary"]
        self.assertEqual(s["total"], 3)
        self.assertEqual(s["score"], 26.0)
        self.assertEqual(s["kinds"], {"单选": 1, "多选": 1, "简答": 1})
        self.assertEqual(s["need_upload"], 1)


class TestDegeneratePages(unittest.TestCase):
    def test_no_question_container_falls_back(self):
        r = T.parse_task_page("<html><body><p>暂无作业内容</p></body></html>")
        self.assertFalse(r["ok"])
        self.assertTrue(r["warnings"])
        self.assertIn("暂无作业内容", r["fallback_text"])

    def test_empty_html(self):
        r = T.parse_task_page("")
        self.assertFalse(r["ok"])
        self.assertEqual(r["questions"], [])

    def test_prerequisite_message_is_not_a_parsed_assignment(self):
        r = T.parse_task_page("<body><p>章节任务点未完成60%，不能做作业。</p></body>")
        self.assertFalse(r["ok"])
        self.assertEqual(r["questions"], [])
        self.assertIn("60%", r["requirement"])
        self.assertIn(r["requirement"], r["warnings"])
        self.assertFalse(T.parse_task_page("<p>未读到题目</p>")["requirement"])

    def test_verify_page_detected_by_shared_helper(self):
        verify = "<html><body>【9010】操作异常，请输入图片中的验证码</body></html>"
        self.assertTrue(T.looks_like_verify_page(verify))
        self.assertFalse(T.looks_like_verify_page(page(PROGRAM_Q)))

    def test_login_page_detected_by_shared_helper(self):
        self.assertTrue(T.looks_like_login_page("<html>请登录</html>"))


class TestNestedQuestions(unittest.TestCase):
    """兼容多种页面布局。"""

    def test_choice_stem_inside_header(self):
        q = T.parse_task_page(page(INLINE_CHOICE_Q))["questions"][0]
        self.assertEqual(q["typename"], "单选题")
        self.assertEqual(q["score"], 1.0)
        self.assertEqual(q["answer_kind"], "单选")
        self.assertIn("用队列保存图书预约记录，最先到达的预约会在", q["body_text"])
        self.assertNotIn("(单选题, 1分)", q["body_text"])
        self.assertFalse(q["body_text"].startswith("1."))
        self.assertEqual(q["warnings"], [])

    def test_choice_options_from_answerBg(self):
        q = T.parse_task_page(page(INLINE_CHOICE_Q))["questions"][0]
        self.assertEqual(len(q["options"]), 4)
        self.assertTrue(q["options"][0].startswith("A."))
        self.assertIn("所有后续预约之前", q["options"][0])
        self.assertTrue(q["options"][3].startswith("D."))

    def test_multi_choice_letters_from_num_option_dx(self):
        q = T.parse_task_page(page(INLINE_MULTI_Q))["questions"][0]
        self.assertEqual(q["answer_kind"], "多选")
        self.assertEqual(len(q["options"]), 2)
        self.assertTrue(q["options"][0].startswith("A."), q["options"][0])
        self.assertTrue(q["options"][1].startswith("B."), q["options"][1])
        self.assertIn("队首元素变为乙", q["options"][0])

    def test_program_title_inside_header(self):
        q = T.parse_task_page(page(NESTED_PROGRAM_Q))["questions"][0]
        self.assertEqual(q["title"], "题目 1：统计一周内的借书量")
        self.assertEqual(q["score"], 25.0)
        self.assertNotIn("题目 1：统计一周内的借书量\n题目 1：", q["body_text"])

    def test_program_code_template_extracted(self):
        q = T.parse_task_page(page(NESTED_PROGRAM_Q))["questions"][0]
        self.assertIn("def total_loans(values):", q["code_template"])
        self.assertIn("【在此补充代码】", q["code_template"])
        self.assertIn("return total", q["code_template"])

    def test_program_sections_and_no_false_warning(self):
        q = T.parse_task_page(page(NESTED_PROGRAM_Q))["questions"][0]
        self.assertIn("输入格式", q["sections"])
        self.assertIn("作答要求", q["sections"])
        self.assertEqual(q["warnings"], [])

    def test_section_titles_attached(self):
        r = T.parse_task_page(page(SECTION_HEAD_1, INLINE_CHOICE_Q, SECTION_HEAD_2, NESTED_PROGRAM_Q))
        self.assertEqual(r["questions"][0]["section"], "一. 单选题（共20题，20分）")
        self.assertEqual(r["questions"][1]["section"], "二. 程序题（共3题，100分）")


class TestAnyCapturedSample(unittest.TestCase):
    """本机存在调试样本时，额外验证解析结果。"""

    DIR = Path(__file__).resolve().parent.parent / "debug" / "raw_html"

    def test_captured_pages_have_stem_and_options(self):
        files = sorted(self.DIR.glob("task_*.html")) if self.DIR.exists() else []
        if not files:
            self.skipTest("没有本地作答页样本")
        for path in files:
            r = T.parse_task_page(path.read_text(encoding="utf-8", errors="replace"))
            with self.subTest(sample=path.name):
                if r["requirement"]:
                    self.assertFalse(r["ok"])
                    self.assertFalse(r["questions"])
                    self.assertIn("章节任务点未完成", r["fallback_text"])
                    self.assertIn("不能做作业", r["fallback_text"])
                    self.assertIn(r["requirement"], r["warnings"])
                    continue
                self.assertTrue(r["ok"], f"{path.name} 题目解析失败 {r['warnings']}")
                for q in r["questions"]:
                    self.assertTrue(q["body_text"], f"{path.name} 第 {q['number']} 题缺少题干")
                    if "选择" in (q["typename"] or ""):
                        self.assertTrue(q["options"],
                                        f"{path.name} 第 {q['number']} 题（选择题）缺少选项")


class TestRealSample(unittest.TestCase):
    """检查本地作业页样本。"""

    SAMPLE = (Path(__file__).resolve().parent.parent
              / "debug" / "raw_html" / "task_probe.html")

    def setUp(self):
        if not self.SAMPLE.exists():
            self.skipTest("未提供本地样本 task_probe.html")
        from bs4 import BeautifulSoup
        html = self.SAMPLE.read_text(encoding="utf-8", errors="replace")
        self.r = T.parse_task_page(html)
        self.source = BeautifulSoup(html, "lxml").select(".questionLi")

    def test_three_questions_total_100(self):
        self.assertTrue(self.r["ok"])
        self.assertEqual(self.r["summary"]["total"], 3)
        self.assertEqual(self.r["summary"]["score"], 100.0)

    def test_all_program_questions(self):
        self.assertEqual([q["typename"] for q in self.r["questions"]],
                         ["程序题", "程序题", "程序题"])
        self.assertEqual([q["score"] for q in self.r["questions"]], [25.0, 35.0, 40.0])
        self.assertEqual([q["answer_kind"] for q in self.r["questions"]],
                         ["代码题", "代码题", "代码题"])

    def test_titles(self):
        expected = [item.select_one("h1").get_text(strip=True) for item in self.source]
        self.assertEqual(len(expected), 3)
        self.assertTrue(all(expected))
        self.assertEqual([q["title"] for q in self.r["questions"]], expected)

    def test_example_input_preserved(self):
        sections = self.r["questions"][0]["sections"]
        examples = self.source[0].select("pre code")
        self.assertEqual(len(examples), 2)
        for key, block in zip(("示例输入", "示例输出"), examples):
            self.assertEqual(sections[key].strip(), block.get_text().strip())
        self.assertIn("不要输出额外文字", sections["作答要求"])

    def test_example_newlines_intact_on_real_page(self):
        sections = self.r["questions"][0]["sections"]
        self.assertEqual(len(sections["示例输入"].splitlines()), 5)
        self.assertEqual(len(sections["示例输出"].splitlines()), 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
