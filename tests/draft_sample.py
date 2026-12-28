"""仅供本机测试使用的作业页面和聊天回复。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import config
import task_parser

WORK_URL = config.WORK_TASK_URL+"?courseId=9&classId=12&workId=15&answerId=0&enc=sample"


def question(qid, typename, stem, control):
    return f"""<div class="questionLi" data="{qid}" id="question{qid}" typename="{typename}">
      <h3 class="mark_name">1. <span class="colorShallow">({typename}, 5分)</span>{stem}</h3>
      <div class="clear"></div><input type="hidden" id="answertype{qid}">
      <div class="stem_answer">{control}</div></div>"""


def choices(qid, multi=False, judge=False, selected=""):
    options = [("true","对"),("false","错")] if judge else [("A","队列"),("B","栈"),("C","数组")]
    role, func = ("checkbox", "addMultipleChoice") if multi else ("radio", "addChoice")
    cls = "num_option_dx" if multi else "num_option"
    return f'<input type="hidden" id="answer{qid}" value="{selected}">' + "".join(
        f'<div class="answerBg" onclick="{func}(this);" role="{role}" qid="{qid}">'
        f'<span class="{cls} choice{qid}" data="{k}">{k}</span><div class="answer_p">{v}</div></div>'
        for k,v in options
    )


QUESTIONS = [
    question(101,"单选题","哪种结构遵循先进先出？",choices(101)),
    question(102,"多选题","哪些是线性结构？",choices(102,True)),
    question(103,"判断题","栈顶可以插入新元素。",choices(103,judge=True)),
    question(104,"填空题","填入两种操作名称。",'<textarea id="answerEditor104"></textarea><textarea id="answerEditor105"></textarea>'),
    question(105,"简答题","说明选择依据。",'<textarea id="answer105"></textarea>'),
    question(106,"程序题","返回列表长度。",'<textarea class="code-editor">def size(items):\n    # 【在此补充代码】</textarea>'),
    question(107,"单选题","本题已有选择。",choices(107,selected="B")),
    question(108,"简答题","本题已有文字。",'<textarea id="answer108">保留我写的内容</textarea>'),
    question(109,"简答题","本题稍后会改。",'<textarea id="answer109"></textarea>'),
    question(110,"简答题","请上传附件。",'<input type="file" id="answer110">'),
]
ANSWERS = ["A","A, B, C","正确","入栈 || 出栈","第一行\n第二行 <b>纯文本</b>",
           "def size(items):\n    return len(items)","C","不覆盖","不填旧题","SKIP"]


def make_page(questions):
    return """<!doctype html><meta charset=utf-8><title>本地测试作业</title>
    <form id="work"><input type="hidden" id="courseId" value="9"><input type="hidden" id="workId" value="15">
    <input type="hidden" id="classId" value="12"><input type="hidden" id="answerId" value="33">
    """ + "".join(questions) + """
    <button type="submit" id="submit">提交作业</button><button type="button" id="save">保存草稿</button></form>
    <script>
    window.submits=0;window.saves=0;window.running=0;
    document.querySelector('#work').onsubmit=e=>{e.preventDefault();window.submits++;};
    document.querySelector('#submit').onclick=()=>window.submits++;
    document.querySelector('#save').onclick=()=>window.saves++;
    function addChoice(el) {
      const field=document.getElementById('answer'+el.getAttribute('qid'));
      field.value=el.querySelector('span').getAttribute('data');
      el.setAttribute('aria-checked','true');
    }
    function addMultipleChoice(el) {
      const field=document.getElementById('answer'+el.getAttribute('qid'));
      field.value+=el.querySelector('span').getAttribute('data');
      el.setAttribute('aria-checked','true');
    }
    </script>"""


def fixture():
    hw=dict(title="栈和队列",work_id="15",answer_id="0",url=WORK_URL,state="todo",is_expired=False)
    course=dict(name="数据结构",teacher="模拟教师",course_id="9",class_id="12",cpi="test",homeworks=[hw])
    data=dict(courses=[course],scanned_at="2026-12-01 08:00:00")
    sheet=dict(task_parser.parse_task_page(make_page(QUESTIONS)),**hw,course_id="9",
               course_name=course["name"],fetched_at="2026-12-01 08:00:00")
    return data,dict(tasks=[sheet]),dict(course_id="9",work_id="15")


def response(code, items=None):
    answers=items if items is not None else list(enumerate(ANSWERS,1))
    return f"【作业码 {code}】\n" + "\n".join(f"【Q{n}】\n{text}" for n,text in answers) + "\n【结束】"
