"""回填编号、内容校验、账号切换和自动提问边界。"""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from draft_sample import fixture, response, ANSWERS
import browser
import config
import drafts
import login
import scanner
import web_ai
from test_student import Isolated


class TestDrafts(TestCase):
    def setUp(self):
        self.data, self.saved, self.ref = fixture()
        self.sheet = drafts.prepare(self.data,self.saved,self.ref)

    def test_prompt_uses_distinct_numbers_and_hides_private_fields(self):
        text = self.sheet.prompt()
        self.assertIn("【Q1】",text)
        self.assertIn("【Q9】",text)
        self.assertNotIn("【Q10】",text)
        for private in ("enc=sample","模拟教师","课程序号","保留我写的内容","answerId=", "answerEditor"):
            self.assertNotIn(private,text)
        self.assertIn("    # 【在此补充代码】",text)

    def test_one_line_rendered_response(self):
        reply=f"【作业码 {self.sheet.code}】 【Q1】 A 【Q2】 AC 【结束】"
        self.assertEqual([x["value"] for x in self.sheet.preview(reply)[:2]], ["A","AC"])

    def test_outdated_cached_course_is_rejected(self):
        self.saved["tasks"][0]["url"]=self.sheet.target["url"].replace("classId=12","classId=15")
        with self.assertRaises(drafts.DraftError):
            drafts.prepare(self.data,self.saved,self.ref)

    def test_multiline_code_and_reordered_markers(self):
        items = self.sheet.preview(response(self.sheet.code,[(6,ANSWERS[5]),(1,"A"),(2,"B、A")]))
        self.assertEqual(items[0]["value"],"A")
        self.assertEqual(items[1]["value"],"BA")
        self.assertEqual(items[5]["value"],ANSWERS[5])
        self.assertTrue(items[2]["reason"])

    def test_valid_reply_excludes_attachment(self):
        items = self.sheet.preview(response(self.sheet.code))
        self.assertEqual([x["n"] for x in items if x["reason"]],[10])
        self.assertEqual(items[2]["value"],"对")
        self.assertNotIn(10, self.sheet.validate([i for i in items if not i["reason"]]))

    def test_rejects_wrong_or_partial_reply(self):
        raw = response(self.sheet.code)
        for text in (raw[:-4],raw.replace(self.sheet.code,"ABCXYZ12"),raw+raw,
                     raw.replace("【Q9】","【Q8】"), raw.replace("【Q2】","【Q50】"), "1. A\n2. B"):
            with self.assertRaises(drafts.DraftError):
                self.sheet.preview(text)

    def test_bad_answers_are_not_filled(self):
        for n, value in [(1,"AC"),(1,"B 因为"),(2,"D"),(2,"AA"),(3,"不知道"),
                         (4,"只有一个空"),(6,"# 【在此补充代码】"),(10,"随意"),(5,"SKIP"),(True,"A")]:
            with self.assertRaises(drafts.DraftError):
                self.sheet.validate([dict(n=n,value=value)])

    def test_only_current_unsubmitted_homework(self):
        hw = self.data["courses"][0]["homeworks"][0]
        for state in ("peer","done","grading","unknown"):
            hw["state"]=state
            with self.assertRaises(drafts.DraftError):
                drafts.prepare(self.data,self.saved,self.ref)
        hw.update(state="todo",is_expired=True)
        with self.assertRaises(drafts.DraftError):
            drafts.prepare(self.data,self.saved,self.ref)

    def test_same_ids_different_sheet(self):
        old_code = self.sheet.code
        self.saved["tasks"][0]["questions"][1]["options"].reverse()
        other=drafts.prepare(self.data,self.saved,self.ref)
        self.assertNotEqual(old_code,other.code)
        with self.assertRaises(drafts.DraftError):
            other.preview(response(old_code))

    def test_changed_page_never_executes_filler(self):
        p=MagicMock()
        p.url=self.sheet.target["url"].replace("workId=15","workId=16")
        with self.assertRaises(drafts.DraftError):
            drafts.apply_to_page(p,self.sheet,{1:"A"})
        p.evaluate.assert_not_called()

    def test_foreign_chat_and_existing_conversation_are_rejected(self):
        home="https://chat.deepseek.com/"
        for url in ("http://chat.deepseek.com/",home+"a/chat/s/old","https://example.org/"):
            self.assertFalse(web_ai._on_home(url,home))
        with self.assertRaises(drafts.DraftError):
            web_ai.start({"provider":"unlisted","request_id":"f"*32}, self.sheet)


class TestLoginRefresh(Isolated):
    @staticmethod
    def sample(name,value,expires=-1):
        return dict(domain=".chaoxing.com",name=name,value=value,path="/",expires=expires)

    def test_snapshot_cannot_replace_live_browser_session(self):
        self.ctx.cookies.return_value=[self.sample("session","fresh")]
        config.write_json(config.STATE_JSON,{"cookies":[self.sample("session","older"),self.sample("other","missing"),
                                                        self.sample("expired","ignore",1)]})
        self.assertEqual(browser.restore_login_state(self.ctx),1)
        self.ctx.add_cookies.assert_called_once_with([self.sample("other","missing")])

    def test_different_account_does_not_mix_sessions(self):
        self.ctx.cookies.return_value=[self.sample("UID","new")]
        config.write_json(config.STATE_JSON, {"cookies":[self.sample("UID","old"),self.sample("other","value")]})
        self.assertEqual(browser.restore_login_state(self.ctx),0)
        self.ctx.add_cookies.assert_not_called()

    def test_course_response_accepts_string_flag(self):
        response = SimpleNamespace(status=200, text=lambda:json.dumps({"result":"1","channelList":[]}))
        self.assertEqual(scanner.parse_course_response(response),[])

    def test_uses_current_personal_center_without_logging_out(self):
        page=self.ctx.pages[0]
        page.url=config.HOME_URL
        page.evaluate.return_value=True
        with patch.object(scanner,"fetch_course_list",side_effect=scanner.LoginRequired()), \
                patch.object(login,"_native_courses",return_value=[dict(course_id="4")]):
            result=login.wait(self.ctx,lambda _:None,lambda:False,1)
        self.assertEqual(result,[dict(course_id="4")])
        page.goto.assert_not_called()
        self.assertFalse(login.recheck())

    def test_stops_if_cancelled_during_login(self):
        with self.assertRaises(scanner.LoginRequired):
            login.wait(self.ctx,lambda _:None,lambda:True,1)
        self.assertFalse(login.recheck())
