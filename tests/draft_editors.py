"""离线核对富文本、代码编辑器、原生选项和不支持的页面。"""
from pathlib import Path
from playwright.sync_api import sync_playwright

from draft_sample import make_page, question


def main():
    script=(Path(__file__).resolve().parents[1]/"src"/"fill_page.js").read_text("utf-8")
    params = {"url":"about:blank", "ids":{"workId":"15","courseId":"9"}, "entries":[]}

    def add(n, kind, value, template=""):
        params["entries"].append(dict(n=n,qid=str(n),kind=kind,answer=value,template=template))

    add(1,"简答","我写的内容\n<em>仅文字</em>")
    add(2,"简答","另一行")
    add(3,"代码题","def run():\n    return 2","# 【在此补充代码】")
    add(4,"代码题","不应替换用户输入","# 【在此补充代码】")
    add(5,"单选","B")
    add(6,"多选","AB")
    add(7,"填空","甲 || 乙")
    add(8,"简答","不应替换已答内容")
    def program():
        return '<textarea class="code-editor" hidden># 【在此补充代码】</textarea><div class="CodeMirror">代码框</div>'
    html=make_page([
        question(1,"简答题","测试可编辑元素",'<div contenteditable="true"><br></div>'),
        question(2,"简答题","测试富文本",'<div class="edui-editor-iframeholder"><iframe srcdoc="<body contenteditable=true></body>"></iframe></div>'),
        question(3,"程序题","模板",program()),
        question(4,"程序题","代码",program()),
        question(5,"单选题","原生单选",'<input type=radio value=A name=t><input type=radio value=B name=t>'),
        question(6,"多选题","原生多选",'<input type=checkbox value=A><input type=checkbox value=B>'),
        question(7,"填空题","缺少一个空",'<textarea id="answerEditor7"></textarea>'),
        question(8,"简答题","保留作答",'<textarea id="answer8">我的回答</textarea>'),
    ])
    with sync_playwright() as pw:
        edge=pw.chromium.launch(channel="msedge",headless=True)
        try:
            page=edge.new_page(offline=True)
            page.set_content(html)
            page.evaluate("""() => document.querySelectorAll('.CodeMirror').forEach((el,i)=>{
                let value=i?'我的代码':'# 【在此补充代码】';
                el.CodeMirror={getValue:()=>value,getOption:()=>false,setValue:v=>{value=v}};
            })""")
            invalid=page.evaluate(script,dict(params,ids={"workId":"wrong"}))
            assert all(row["reason"] for row in invalid)
            result=page.evaluate(script,params)
            assert {row["n"] for row in result if not row["reason"]}=={1,2,3,5,6},result
            assert page.locator('[contenteditable=true]').inner_text()=="我写的内容\n<em>仅文字</em>"
            assert not page.locator("em").count()
            assert page.frame_locator('iframe').locator("body").inner_text()=="另一行"
            assert page.locator("textarea.code-editor").first.input_value()=="def run():\n    return 2"
            assert page.locator(".CodeMirror").last.evaluate("el=>el.CodeMirror.getValue()")=="我的代码"
            assert page.locator("input:checked").count()==3
            assert not page.locator("#answerEditor7").input_value()
            assert page.locator("#answer8").input_value()=="我的回答"
            assert all(row["reason"] for row in page.evaluate(script,params))
            assert page.evaluate("submits===0 && saves===0")
            print("PASS 富文本、嵌入编辑器、代码模板、原生选项、内容保护和重复填入检查。")
        finally:
            edge.close()


if __name__=="__main__":
    main()
