from copy import deepcopy
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import monitor


P = {"id":"case-a","name":"Case A","url":"https://gsasr.github.io/sample/",
     "repository":"https://github.com/gsasr/sample","marker":"Demo visível",
     "assets":["https://gsasr.github.io/sample/app.js"],
     "links":["https://github.com/gsasr/sample/blob/main/README.md"]}
CAT={"projects":[P]}
RUN="https://github.com/gsasr/continuous-quality-pipeline/actions/runs/123"
PAGE=b"<html><head><title>Case A</title></head><body><h1>Demo vis\xc3\xadvel</h1></body></html>"
OTHERS=b"const a = 1;"
BROWSER={"projects":[{"id":"case-a","checks":[{"id":"desktop","status":"pass","detail":"Selected scenario."},
                                             {"id":"mobile","status":"pass","detail":"Responsive sample."}]}]}


def resp(status=200,body=PAGE,kind="text/html",complete=True):
    return {"http_status":status,"body":body,"complete":complete,"content_type":kind,"latency_ms":4}


class Fake:
    def __init__(self, plan=None):
        self.plan={key:list(value) for key,value in (plan or {}).items()}
        self.calls=[]
    def __call__(self,key):
        self.calls.append(key)
        queue=self.plan.get(key)
        if queue:
            value=queue.pop(0)
            if isinstance(value, Exception):
                raise value
            return value
        return resp(body=OTHERS,kind="application/javascript") if key.endswith(".js") else resp()


def run(fetcher=None,cat=CAT,**kwargs):
    return monitor.monitor(cat,fetcher=fetcher or Fake(),run_url=RUN,**kwargs)


def get(report,key):
    return next(c for c in report["projects"][0]["checks"] if c["id"]==key)


class Monitoring(unittest.TestCase):
    def test_baseline_pass_and_evidence(self):
        f=Fake()
        r=run(f,browser=BROWSER)
        self.assertEqual([P["url"],P["repository"],*P["assets"],*P["links"]],f.calls)
        self.assertEqual(("live",RUN,1),(r["source"],r["run_url"],r["schema_version"]))
        self.assertEqual("pass",r["projects"][0]["status"])
        self.assertEqual((200,4,1),tuple(get(r,"http")[k] for k in ("http_status","latency_ms","attempts")))
        self.assertEqual(64,len(get(r,"http")["sha256"]))
        self.assertEqual("pass",get(r,"browser:desktop")["status"])

    def test_marker_must_not_come_from_script_or_hidden_text(self):
        x=resp(body=b"<script>Demo vis\xc3\xadvel</script><div hidden>Demo vis\xc3\xadvel</div>")
        f=Fake({P["url"]:[x,x]})
        r=run(f,browser=BROWSER)
        self.assertEqual("pass",get(r,"http")["status"])
        self.assertEqual("fail",get(r,"marker")["status"])
        self.assertEqual(2,get(r,"marker")["attempts"])
        self.assertEqual([P["url"],P["url"]],f.calls[:2])

    def test_truncated_page_is_unknown_when_marker_not_found(self):
        x=resp(body=b"<html><h1>Other</h1></html>",complete=False)
        r=run(Fake({P["url"]:[x,x]}),browser=BROWSER)
        self.assertEqual("unavailable",get(r,"marker")["status"])
        self.assertNotIn("sha256",get(r,"http"))
        self.assertEqual("unavailable",r["projects"][0]["status"])

    def test_missing_http_reproduces_before_red(self):
        fail=resp(status=404,body=b"",complete=False)
        first=run(Fake({P["url"]:[fail,fail]}),browser=BROWSER)
        self.assertEqual("fail",get(first,"http")["status"])
        self.assertEqual("unavailable",get(first,"marker")["status"])
        after_one=run(Fake({P["url"]:[fail,socket.timeout()]}),browser=BROWSER)
        self.assertEqual("unavailable",get(after_one,"http")["status"])
        then_pass=run(Fake({P["url"]:[fail,resp()]}),browser=BROWSER)
        self.assertEqual("pass",get(then_pass,"http")["status"])
        self.assertIn("retry",get(then_pass,"http")["detail"])

    def test_rate_limit_is_unknown_and_not_retried(self):
        f=Fake({P["url"]:[resp(status=429)]})
        r=run(f,browser=BROWSER)
        self.assertEqual(1,f.calls.count(P["url"]))
        self.assertEqual("unavailable",get(r,"http")["status"])
        self.assertEqual("unavailable",get(r,"marker")["status"])

    def test_transient_statuses_never_confirm_failure(self):
        for value in (403, 302, 500, 503):
            f=Fake({P["url"]:[resp(status=value),resp(status=value)]})
            r=run(f,browser=BROWSER)
            self.assertEqual(("unavailable",2),(get(r,"http")["status"],get(r,"http")["attempts"]))

    def test_retries_declared_links_and_detects_asset_html_fallback(self):
        asset=P["assets"][0]; link=P["links"][0]
        f=Fake({asset:[resp(),resp()],link:[resp(status=410),resp()]})
        r=run(f,browser=BROWSER)
        checks=r["projects"][0]["checks"]
        a=next(c for c in checks if c["url"]==asset)
        l=next(c for c in checks if c["url"]==link)
        self.assertEqual(("fail",2),(a["status"],f.calls.count(asset)))
        self.assertEqual(("pass",2),(l["status"],f.calls.count(link)))
        self.assertIn("HTML",a["detail"])

    def test_browser_unavailable_not_run_or_invalid_are_not_red(self):
        for x in (None,[],{"projects":"bad"},{"projects":[{"id":"case-a","checks":[{"id":"http","status":"made-up"}]}]}):
            r=run(browser=x)
            self.assertEqual("not_run",get(r,"browser")["status"])
            self.assertEqual("unavailable",r["projects"][0]["status"])

    def test_browser_cannot_override_http_check(self):
        r=run(browser={"projects":[{"id":"case-a","checks":[{"id":"http","status":"not_run"}]}]})
        self.assertEqual("pass",get(r,"http")["status"])
        self.assertEqual("not_run",get(r,"browser:http")["status"])

    def test_only_verified_pass_to_fail_alerts_even_if_latency_or_hash_changes(self):
        before=run(browser=BROWSER)
        network=run(Fake({P["url"]:[OSError(),OSError()]}),previous=before,browser=BROWSER)
        self.assertEqual([],network["regressions"])
        altered=run(Fake({P["url"]:[resp(body=PAGE+b"a")]}),previous=before,browser=BROWSER)
        self.assertNotEqual(get(before,"http")["sha256"],get(altered,"http")["sha256"])
        self.assertEqual([],altered["regressions"])
        bad=resp(body=b"<h1>Other</h1>")
        confirmed=run(Fake({P["url"]:[bad,bad]}),previous=before,browser=BROWSER)
        self.assertEqual([("case-a","marker","high")],[(q["project_id"],q["check_id"],q["severity"]) for q in confirmed["regressions"]])
        first_run=run(Fake({P["url"]:[bad,bad]}),previous={"schema_version":1,"source":"demo","projects":before["projects"]},browser=BROWSER)
        self.assertEqual([],first_run["regressions"])
        malformed=run(previous={"schema_version":1,"source":"live","projects":0})
        self.assertEqual([],malformed["regressions"])

    def test_pinned_hash_can_fail_on_repeat_but_regular_hash_is_informational(self):
        catalog=deepcopy(CAT); catalog["projects"][0]["pinned_sha256"]={P["url"]:"0"*64}
        r=run(cat=catalog,browser=BROWSER)
        self.assertEqual("fail",get(r,"pin")["status"])
        self.assertEqual("pass",get(r,"http")["status"])

    def test_checks_documentation_when_declared(self):
        catalog=deepcopy(CAT)
        url="https://github.com/gsasr/sample/blob/main/docs/intro.md"
        catalog["projects"][0]["documentation"]=url
        f=Fake({url:[resp(status=404),resp(status=404)]})
        report=run(f,catalog,browser=BROWSER)
        self.assertEqual(("fail",url),(get(report,"documentation")["status"],get(report,"documentation")["url"]))

    def test_scope_refuses_unknown_host_account_credentials_and_query(self):
        for u in ("https://private.example/","http://gsasr.github.io/",
                  "https://other@gsasr.github.io/", "https://gsasr.github.io:444/",
                  "https://github.com/another/project","https://gsasr.github.io/a?token=x",
                  "https://gsasr.github.io/%2e%2e", "https://gsasr.github.io/a/../b",
                  "https://gsasr.github.io/a#b"):
            with self.subTest(u=u),self.assertRaises(ValueError):
                monitor.allowed_url(u)
        self.assertEqual(P["repository"],monitor.allowed_url(P["repository"],repo=True))

    def test_cli_writes_json_even_when_network_is_not_available(self):
        with TemporaryDirectory() as temp:
            a=Path(temp,"catalog"); b=Path(temp,"out"); prior=Path(temp,"previous")
            a.write_text(json.dumps(CAT),encoding="utf-8"); prior.write_text("not-json",encoding="utf-8")
            with patch("monitor.build_opener",side_effect=OSError("offline")):
                self.assertEqual(0,monitor.main(["--catalog",str(a),"--out",str(b),"--previous",str(prior),"--run-url",RUN]))
            r=json.loads(b.read_text())
            self.assertEqual("unavailable",get(r,"http")["status"])
            self.assertEqual([],r["regressions"])


if __name__ == "__main__":
    unittest.main()
