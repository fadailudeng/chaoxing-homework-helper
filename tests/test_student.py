"""使用临时目录、模拟课程和本地 HTTP 服务测试桌面功能。"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import browser
import config
import parser
import scanner
import server
import tasks
import xxt_jobs as flow


def homework(wid, state="todo"):
    return dict(work_id=str(wid), state=state, title=f"作业 {wid}", state_text=parser.STATE_TEXT[state],
                url=f"{config.WORK_TASK_URL}?workId={wid}&enc=mock", is_expired=False,
                remain_text="剩余2小时", remain_hours=2)


def course(cid, *items, error=None):
    return dict(course_id=str(cid), class_id=f"class{cid}", cpi=f"p{cid}", name=f"课程 {cid}",
                teacher="示例老师", homeworks=list(items), stats=parser.summarize(items), error=error)


def data(*courses, stamp="2026-01-05 10:00:00"):
    return dict(scanned_at=stamp, courses=list(courses), summary={"courses_total":len(courses)})


class Isolated(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="_xxt_test_")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        paths = {k:base/v.relative_to(config.ROOT) for k,v in vars(config).items()
                 if isinstance(v,Path) and v.is_relative_to(config.ROOT) and k not in (
                     "RESOURCES","WEB_DIR","UI_HTML","TASK_PAGE_HTML","ASSETS_DIR")}
        paths["DASHBOARD_HTML"] = base/"offline.html"
        self.enter(patch.multiple(config,**paths))
        for name in ("_state","_task_state","_unblock_state"):
            initial=dict(flow._empty(),data=None,courses=None,result=None)
            self.enter(patch.object(flow,name,initial))
        self.enter(patch.multiple(flow,_operation="",_last_auto=0,_homework_open=threading.Event(),
                                  _cancel=threading.Event()))
        config.ensure_dirs()
        self.enter(patch.object(scanner,"_log"))
        self.ctx=MagicMock()
        self.ctx.storage_state.return_value={"cookies":[]}
        self.ctx.pages=[MagicMock()]
        self.ctx.pages[0].is_closed.return_value=False
        self.launch=self.enter(patch.object(browser,"open_context",side_effect=lambda **kw:nullcontext(self.ctx)))
        self.addCleanup(self.idle)

    def enter(self, cm):
        result=cm.start()
        self.addCleanup(cm.stop)
        return result

    def idle(self):
        until=time.monotonic()+4
        while flow.snapshot()["busy"] and time.monotonic()<until:
            time.sleep(.01)
        self.assertFalse(flow.snapshot()["busy"])


class TestSavedData(Isolated):
    def test_consecutive_selected_scans_keep_original_timestamp(self):
        scanner.save(data(course(1,homework(1)),course(2,homework(2))))
        for date in ["2026-01-06 11:00:00","2026-01-10 12:00:00"]:
            saved=scanner.save(data(course(2,homework(2,"done")),stamp=date))
        self.assertEqual(len(saved["courses"]),2)
        self.assertEqual(saved["summary"]["pending"],1)
        self.assertEqual(saved["courses"][1]["cached_at"],"2026-01-05 10:00:00")
        self.assertEqual(saved,json.loads(config.RESULT_JSON.read_text("utf-8")))

    def test_failed_partial_course_keeps_only_unseen_old_items(self):
        scanner.save(data(course(1,homework(1),homework(2))))
        saved=scanner.save(data(course(1,homework(1,"done"),error="模拟翻页失败")))
        c=saved["courses"][0]
        self.assertTrue(c["from_cache"])
        self.assertEqual([h["state"] for h in c["homeworks"]],["done","todo"])
        self.assertEqual(saved["summary"]["pending"],1)

    def test_no_stale_account_merge(self):
        scanner.save(data(course(1,homework(1)),course(2,homework(2))))
        saved=scanner.save(data(course(3,homework(3))),enrolled=[dict(course(1),cpi="different"),course(3)])
        self.assertEqual([c["course_id"] for c in saved["courses"]],["3"])

    def test_quick_refresh_keeps_full_scope_timestamp(self):
        scanner.save(data(course(1,homework(1)),course(2,homework(2))))
        update=data(course(2,homework(2,"done")),stamp="2026-01-08 13:00:00")
        saved=scanner.save(dict(update,quick_update=True))
        self.assertEqual(saved["scanned_at"],"2026-01-05 10:00:00")
        self.assertEqual(saved["updated_at"],update["scanned_at"])
        self.assertFalse(saved["courses"][1].get("from_cache"))

    def test_write_failure_preserves_previous_file(self):
        config.write_json(config.SELECTION_JSON,{"course_ids":["3"]})
        with self.assertRaises(TypeError):
            config.write_json(config.SELECTION_JSON,{"bad":{1}})
        self.assertEqual(flow.get_selection(),["3"])
        self.assertFalse(list(config.DATA_DIR.glob("_xxt-*")))

    def test_rejected_response_never_counts_as_empty_success(self):
        for status, error in ((429,scanner.AccessPaused),(500,RuntimeError),(401,scanner.LoginRequired)):
            with self.assertRaises(error):
                scanner.check_response(status)
        self.ctx.request.get.return_value.status=429
        self.ctx.request.get.return_value.text.return_value="rate limited"
        with self.assertRaises(scanner.AccessPaused):
            scanner.scan_course(self.ctx,self.ctx.pages[0],course(1))
        self.assertEqual(self.ctx.request.get.call_count,1)
        self.ctx.pages[0].goto.assert_not_called()

    def test_scope_reading_is_local(self):
        flow.get_courses()
        flow.snapshot()
        self.launch.assert_not_called()

    def test_count_only_valid_links(self):
        good=homework(1)
        expired=dict(homework(2),is_expired=True)
        bad=dict(homework(3),url="https://example.invalid/")
        sample=data(course(1,good,expired,bad,good,homework(4,"done")))
        self.assertEqual(tasks.count_candidates(sample),{"pending":2,"total":2,"expired":1})
        self.assertEqual([t["work_id"] for t in tasks.collect_targets(sample)],["1"])
        self.assertFalse(tasks.fetch_one(self.ctx,bad)[0])
        self.ctx.request.get.assert_not_called()

    def test_cache_deadlines_and_undated_targets(self):
        current=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sample=data(course(1,dict(homework(1),remain_hours=None),homework(2)),
                    dict(course(2,homework(3)),cached_at="2020-01-01 01:00:00"),stamp=current)
        targets=tasks.collect_targets(sample)
        self.assertEqual([t["work_id"] for t in targets],["2","1","3"])

    def test_task_cache_and_no_original_url_in_markdown(self):
        sample=data(course(1,homework(1),homework(2)))
        t1,t2=[dict(t,questions=[{"number":1,"title":"练习"}],ok=True) for t in tasks.collect_targets(sample)]
        prev={"tasks":[t1,t2]}
        res=tasks.merge_tasks({"tasks":[dict(t1,ok=False)],"summary":{"elapsed_sec":2}},prev,sample)
        self.assertEqual(len(res["tasks"]),2)
        self.assertTrue(res["tasks"][0]["from_cache"])
        self.assertEqual(res["summary"]["questions"],2)
        self.assertNotIn("enc=",tasks.to_markdown(t1))

    def test_auto_requires_existing_login_and_cache(self):
        flow._set(data=data(course(1)))
        self.assertFalse(flow.auto_due())
        config.write_json(config.STATE_JSON, {"cookies":[]})
        flow._set(data=None)
        self.assertFalse(flow.auto_due())


class TestJobs(Isolated):
    def setUp(self):
        super().setUp()
        self.courses=self.enter(patch.object(scanner,"fetch_course_list",return_value=[course(1),course(2)]))
        self.fetch=self.enter(patch.object(scanner,"scan_course",side_effect=lambda ctx,p,c,**kw:
                                ([homework(c["course_id"])],None)))
        self.enter(patch.object(config,"speed_preset",return_value=((0,0),(0,0))))
        self.enter(patch.object(scanner,"init_headers",return_value={}))

    def test_main_button_reuses_selection_and_speed(self):
        flow.remember(course_ids=["2"],speed="gentle")
        self.assertTrue(server._scan({})["started"])
        self.idle()
        state=flow.snapshot()
        self.assertEqual(state["phase"],"done",state)
        self.assertEqual(state["total"],1)
        self.assertEqual(state["data"]["courses"][0]["course_id"],"2")
        self.assertEqual(flow.get_speed(),"gentle")
        self.assertNotIn("data",flow.snapshot(state["revision"]))
        self.assertTrue(server._scan({"course_ids":[]})["started"])
        self.idle()
        self.assertEqual(flow.snapshot()["total"],2)
        self.assertIsNone(flow.get_selection())

    def test_busy_rejects_scan_before_preferences_change(self):
        flow.remember(course_ids=["1"])
        with patch.object(flow,"_operation","tasks"):
            self.assertFalse(server._scan({"course_ids":["2"],"speed":"fast"})["started"])
            self.assertFalse(flow.start_unblock())
        self.assertEqual(flow.get_selection(),["1"])
        self.assertEqual(flow.get_speed(),"standard")

    def test_expired_login_interactive_then_continue_in_background(self):
        self.courses.side_effect=[scanner.LoginRequired("未登录"),[course(1)]]
        self.assertTrue(flow.start_scan())
        self.idle()
        self.ctx.pages[0].goto.assert_called_once()
        self.assertTrue(config.STATE_JSON.is_file())
        self.assertEqual([c.kwargs["headless"] for c in self.launch.call_args_list],[False,True])
        self.assertEqual(flow.snapshot()["phase"],"done")

    def test_auto_checks_once_after_an_hour_and_never_pops_login(self):
        old=(datetime.now()-timedelta(hours=2)).isoformat()
        current=datetime.now().isoformat()
        config.write_json(config.STATE_JSON,{"cookies":[]})
        flow._set(data=data(course(1),stamp=current))
        self.assertFalse(flow.auto_due())
        flow._set(data=data(course(1),stamp=old))
        flow.remember(auto_sync=False)
        self.assertFalse(flow.auto_due())
        flow.remember(auto_sync=True)
        self.assertTrue(flow.auto_due())
        self.courses.side_effect=scanner.LoginRequired("过期")
        self.assertTrue(flow.start_scan(reason="auto"))
        self.idle()
        self.assertEqual(flow.snapshot()["error"],"login")
        self.assertEqual([c.kwargs["headless"] for c in self.launch.call_args_list],[True])
        self.assertFalse(flow.start_scan(reason="auto"))
        self.ctx.pages[0].goto.assert_not_called()

    def test_abort_does_not_keep_requesting(self):
        self.fetch.side_effect=scanner.VerificationRequired("需验证")
        self.assertTrue(flow.start_scan())
        self.idle()
        self.assertEqual(flow.snapshot()["phase"],"aborted")
        self.assertEqual(self.fetch.call_count,1)
        self.assertFalse(flow.auto_due())

    def test_cancel_preserves_previous_data(self):
        prior=data(course(2,homework(2)))
        scanner.save(prior)
        flow.load()
        def stop(ctx,page,c,**kw):
            flow.stop_scan()
            return [homework("1")],None
        self.fetch.side_effect=stop
        self.assertTrue(flow.start_scan())
        self.idle()
        s=flow.snapshot()
        self.assertEqual(s["phase"],"cancelled")
        self.assertEqual(self.fetch.call_count,1)
        self.assertEqual(len(s["data"]["courses"]),2)
        self.assertTrue(s["data"]["cancelled"])

    def test_close_window_refreshes_only_that_course(self):
        prior=data(course(1,homework(1)),course(2,homework(2)))
        scanner.save(prior)
        flow.load()
        flow.remember(course_ids=["2"])
        self.fetch.side_effect=lambda *args,**kw:([homework("1","grading")],None)
        self.ctx.wait_for_event.return_value=None
        self.assertIsNone(flow.open_homework(homework(1)["url"]))
        self.idle()
        self.assertEqual(self.fetch.call_count,1)
        self.assertEqual(self.fetch.call_args.args[2]["course_id"],"1")
        self.assertEqual(flow.snapshot()["data"]["courses"][0]["homeworks"][0]["state"],"grading")
        self.assertEqual(flow.get_selection(),["2"])

    def test_disabled_takeover_when_busy(self):
        for key in ("homework_open","busy","running","operation"):
            self.assertFalse(server._should_take_over({"fingerprint":"different",key:True}))

    def test_only_auto_sync_may_be_interrupted(self):
        with patch.object(flow,"_operation","scan"):
            flow._state["reason"]="manual"
            self.assertFalse(flow.interrupt_auto())
            self.assertFalse(flow._cancel.is_set())

    def test_unknown_selection_does_not_expand_to_all(self):
        prior=data(course(1,homework(1)))
        scanner.save(prior)
        flow.load()
        flow.remember(course_ids=["not-present"])
        self.assertTrue(server._scan({})["started"])
        self.idle()
        self.fetch.assert_not_called()
        self.assertEqual(flow.snapshot()["error"],"selection")
        self.assertEqual(flow.snapshot()["data"],prior)

    def test_close_does_not_assume_submission(self):
        scanner.save(data(course(1,homework(1))))
        flow.load()
        self.assertIsNone(flow.open_homework(homework(1)["url"]))
        self.idle()
        self.assertEqual(flow.snapshot()["data"]["courses"][0]["homeworks"][0]["state"],"todo")

    def test_invalid_or_unlisted_url(self):
        flow._set(data=data(course(1,homework(1))))
        for value in (None,False,[], "javascript:alert(1)", "https://example.com/",homework(2)["url"]):
            self.assertTrue(flow.open_homework(value))
        self.launch.assert_not_called()


class TestLocalAPI(Isolated):
    def setUp(self):
        super().setUp()
        self.httpd=server.LocalServer(("127.0.0.1",0))
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        threading.Thread(target=self.httpd.serve_forever,kwargs={"poll_interval":.05},daemon=True).start()
        self.base=f"http://127.0.0.1:{self.httpd.server_port}"

    def post(self,endpoint,payload,origin=True):
        headers={"Content-Type":"application/json"}
        if origin:
            headers["Origin"]=self.base if origin is True else origin
        request=urllib.request.Request(self.base+"/api/"+endpoint,headers=headers,
                                       data=json.dumps(payload).encode())
        with urllib.request.urlopen(request,timeout=3) as resp:
            return json.load(resp)

    def test_origin_required(self):
        for origin in (False,"https://example.org","null","http://127.0.0.1:1"):
            for route in ("scan","homework/open","tasks/fetch","shutdown","clean-cache","open-url",
                          "draft/prepare","draft/ask","draft/status","draft/preview","draft/fill","login/recheck"):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    self.post(route,{},origin)
                self.assertEqual(error.exception.code,403)
        self.launch.assert_not_called()

    def test_preferences_and_busy(self):
        self.assertTrue(self.post("preferences",{"auto_sync":False})["ok"])
        self.assertFalse(flow.snapshot()["auto_sync"])
        with patch.object(flow,"_operation","homework"):
            for path in ("shutdown","clean-cache"):
                self.assertTrue(self.post(path,{})["busy"])
            for path in ("scan","tasks/fetch","unblock"):
                self.assertFalse(self.post(path,{})["started"])
            self.assertFalse(server._stop_running(self.httpd.server_port))
            self.assertFalse(self.httpd.finished.is_set())
            self.assertIsNone(self.httpd.pending_cleanup)

    def test_deferred_cleanup_is_reversible(self):
        self.assertTrue(self.post("clean-cache",{})["ok"])
        self.assertIs(self.httpd.pending_cleanup,False)
        self.assertTrue(self.post("clean-cache",{"cancel":True})["ok"])
        self.assertIsNone(self.httpd.pending_cleanup)

    def test_idle_exit_accounts_for_other_window(self):
        self.httpd.visit("one")
        self.httpd.visit("two")
        self.httpd.visit("one",leave=True)
        self.httpd.last_seen-=10
        self.assertFalse(self.httpd.unattended())
        self.httpd.visit("two",leave=True)
        self.httpd.last_seen-=10
        self.assertTrue(self.httpd.unattended())


if __name__=="__main__":
    unittest.main()
