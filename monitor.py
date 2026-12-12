"""Passive, catalog-bound public project checks (Python 3.10+, standard library)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException
import json
from pathlib import Path
import re
import socket
import ssl
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener


ALLOWED_HOSTS = {"gsasr.github.io", "github.com"}
MAX_BYTES = 1024 * 1024
TIMEOUT = 5
STATUSES = {"pass", "fail", "unavailable", "not_run"}
CONFIRMED_CLIENT_ERRORS = {404, 410}
UA = "AppliedAI-Portfolio-Monitor/1.0"


def allowed_url(url: str, *, repo: bool = False) -> str:
    """Validate addresses independently of the source catalog; do not discover new targets."""
    if not isinstance(url, str) or len(url) > 400 or re.search(r"[\x00-\x20\x7f\\%]", url):
        raise ValueError("invalid catalog URL")
    p = urlsplit(url)
    if (p.scheme != "https" or p.hostname not in ALLOWED_HOSTS or p.netloc != p.hostname
            or not p.path.startswith("/") or p.query or p.fragment or ".." in p.path.split("/")):
        raise ValueError("only exact HTTPS paths on allowed portfolio hosts")
    if p.hostname == "github.com" and not re.match(r"^/gsasr(?:/|$)", p.path):
        raise ValueError("GitHub paths must belong to the public gsasr portfolio")
    if repo and not (p.hostname == "github.com" and re.fullmatch(r"/gsasr/[A-Za-z0-9_.-]+/?", p.path)):
        raise ValueError("repository must be an exact public gsasr repository URL")
    return url


def validate_catalog(catalog: dict) -> list[dict]:
    projects = catalog.get("projects") if isinstance(catalog, dict) else None
    if not isinstance(projects, list) or not 1 <= len(projects) <= 24:
        raise ValueError("catalog needs 1–24 projects")
    ids: set[str] = set()
    for row in projects:
        if not isinstance(row, dict):
            raise ValueError("invalid project record")
        key = row.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", key) or key in ids:
            raise ValueError("invalid or duplicate project ID")
        ids.add(key)
        for field in ("name", "marker"):
            if not isinstance(row.get(field), str) or not row[field].strip() or len(row[field]) > 300:
                raise ValueError(f"invalid {field} in {key}")
        allowed_url(row.get("url"))
        if urlsplit(row["url"]).hostname != "gsasr.github.io":
            raise ValueError("demo must belong to gsasr.github.io")
        allowed_url(row.get("repository"), repo=True)
        scope = {row["url"], row["repository"]}
        if row.get("documentation") is not None:
            scope.add(allowed_url(row["documentation"]))
        for field in ("assets", "links"):
            items = row.get(field, [])
            if not isinstance(items, list) or len(items) > 8:
                raise ValueError(f"invalid {field} list in {key}")
            scope.update(allowed_url(x) for x in items)
            if len(set(items)) != len(items):
                raise ValueError(f"duplicate {field} in {key}")
        pins = row.get("pinned_sha256", {})
        if (not isinstance(pins, dict) or any(k not in scope or not isinstance(v, str)
                   or not re.fullmatch(r"[0-9a-f]{64}", v) for k,v in pins.items())):
            raise ValueError(f"invalid pinned_sha256 in {key}")
    return projects


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url: str) -> dict:
    """One passive request. Redirects do not grant authority for any other URL."""
    allowed_url(url)
    start = time.monotonic()
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirect(),
                              HTTPSHandler(context=ssl.create_default_context()))
        req = Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}, method="GET")
        with opener.open(req, timeout=TIMEOUT) as response:
            headers = response.headers
            raw = response.read(MAX_BYTES + 1)
            full = len(raw) <= MAX_BYTES
            length = headers.get("Content-Length")
            if length and length.isdecimal() and int(length) > len(raw):
                full = False
            encoding = headers.get("Content-Encoding","identity").lower()
            if encoding not in ("", "identity"):
                full = False
                raw = b""
            return {"http_status": response.status, "body": raw[:MAX_BYTES], "complete":full,
                    "content_type":headers.get("Content-Type",""),
                    "charset":headers.get_content_charset() or "utf-8",
                    "latency_ms": round((time.monotonic()-start)*1000)}
    except HTTPError as e:
        with e:
            return {"http_status": e.code, "complete": False, "body": b"",
                    "latency_ms":round((time.monotonic()-start)*1000)}
    except (URLError, OSError, socket.timeout, TimeoutError, ssl.SSLError, HTTPException) as e:
        return {"http_status": None, "complete": False, "body": b"",
                "detail":"Network or TLS access unavailable ("+type(e.reason if isinstance(e, URLError) else e).__name__+").",
                "latency_ms":round((time.monotonic()-start)*1000)}


class _VisibleText(HTMLParser):
    OMIT = {"script", "style", "template", "noscript", "svg", "iframe", "object", "canvas"}
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        if len(self.stack) > 160:
            raise ValueError("HTML nesting above limit")
        hidden = bool(self.stack and self.stack[-1][1]) or tag in self.OMIT or any(k == "hidden" for k,_ in attrs)
        self.stack.append((tag,hidden))

    def handle_startendtag(self, tag, attrs):
        if tag not in self.VOID:
            self.handle_starttag(tag,attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not self.stack or not self.stack[-1][1]:
            self.text.append(data)


def _normalize(s: str) -> str:
    return " ".join(s.casefold().split())


def _content(response: dict, marker: str) -> tuple[str, str]:
    kind = response.get("content_type","").split(";",1)[0].lower().strip()
    if kind not in ("text/html", "application/xhtml+xml"):
        return "unavailable","Content was not verified as HTML."
    try:
        encoding = response.get("charset","utf-8")
        data = response.get("body",b"").decode(encoding, errors="strict")
        p = _VisibleText()
        p.feed(data)
        p.close()
    except (AssertionError, ValueError, LookupError, UnicodeError, RecursionError):
        return "unavailable","HTML could not be read reliably."
    if _normalize(marker) in _normalize(" ".join(p.text)):
        return "pass","Expected marker found in statically readable HTML text."
    if not response.get("complete"):
        return "unavailable","Content was incomplete; the marker cannot be ruled out."
    return "fail","Expected marker not found in the complete statically readable HTML."


def _http(response: dict) -> tuple[str,str]:
    value = response.get("http_status")
    if value is None:
        return "unavailable", response.get("detail","Network access unavailable.")
    if 200 <= value < 300:
        return "pass",f"HTTP {value}."
    if value in CONFIRMED_CLIENT_ERRORS:
        return "fail",f"HTTP {value}; public path is absent."
    if 300 <= value < 400:
        return "unavailable",f"HTTP {value}; redirects are not followed."
    return "unavailable",f"HTTP {value}; access or service status could not be confirmed."


def _asset(response: dict) -> tuple[str,str]:
    status, detail = _http(response)
    if status != "pass":
        return status, detail
    if not response.get("body",b""):
        return (("fail","Expected asset is empty.") if response.get("complete") else
                ("unavailable","Could not verify the body of the essential asset."))
    # An HTML fallback can be HTTP 200 even when an essential JS/CSS/JSON file is absent.
    mime = response.get("content_type","").split(";",1)[0].lower().strip()
    if mime == "text/html":
        return "fail","Essential non-page asset served HTML instead."
    return "pass","Public asset returned content."


def _hash_check(response: dict, expected: str) -> tuple[str,str]:
    status, _ = _http(response)
    if status != "pass" or not response.get("complete"):
        return "unavailable","Complete response required to compare the pinned SHA-256."
    digest = sha256(response["body"]).hexdigest()
    return ("pass","Response hash matches the declared pin.") if digest == expected else (
        "fail","Response hash differs from the declared SHA-256.")


def _snapshot(response: dict, status: str, detail: str) -> dict:
    row = {"http_status": response.get("http_status"), "latency_ms": response.get("latency_ms"),
           "status": status, "detail": detail}
    if isinstance(response.get("body"), bytes) and response.get("complete"):
        row.update(bytes_read=len(response["body"]), sha256=sha256(response["body"]).hexdigest())
    return row


def _finalize(check_id: str, kind: str, url: str, observations: list[dict]) -> dict:
    final = observations[-1]
    status, detail = final["status"], final["detail"]
    if status == "fail":
        if len(observations) < 2 or observations[-2]["status"] != "fail":
            status = "unavailable"
            detail += " Not confirmed by two decisive attempts."
        else:
            detail += " Confirmed on two attempts."
    elif status == "pass" and len(observations) == 2 and observations[-2]["status"] != "pass":
        detail += " Passed on retry."
    data = {"id":check_id,"kind":kind,"status":status,"detail":detail,"url":url,
            "attempts":len(observations),"evidence":observations}
    data.update({k:final[k] for k in ("http_status","latency_ms","bytes_read","sha256") if k in final})
    return data


def _perform(fetcher: Callable[[str],dict], url: str,
             specs: list[tuple[str,str,Callable[[dict],tuple[str,str]]]]) -> list[dict]:
    by_id = {i:[] for i,_,_ in specs}
    for attempt in range(2):
        try:
            r = fetcher(url)
        except (OSError, TimeoutError) as e:
            r = {"http_status":None,"complete":False,"body":b"","detail":f"Network unavailable ({type(e).__name__})."}
        for key, _, classify in specs:
            # Do not discard an independent observation which has already passed.
            if by_id[key] and by_id[key][-1]["status"] == "pass":
                continue
            status, detail = classify(r)
            by_id[key].append(_snapshot(r,status,detail))
        if all(v[-1]["status"] == "pass" for v in by_id.values()):
            break
        # A 429 response is explicit throttling. Do not retry it in the same run.
        if r.get("http_status") == 429:
            break
        if attempt == 0 and fetcher is fetch:
            time.sleep(.4)
    return [_finalize(i,k,url,by_id[i]) for i,k,_ in specs]


def _browser_checks(bundle: dict | None, project: dict) -> list[dict]:
    projects = bundle.get("projects") if isinstance(bundle,dict) else None
    matching = [x for x in projects if isinstance(x,dict) and x.get("id") == project["id"]] if isinstance(projects,list) else []
    if len(matching) == 1 and isinstance(matching[0].get("checks"),list):
        observed = {}
        for c in matching[0]["checks"]:
            if not isinstance(c,dict):
                continue
            key=c.get("id")
            if (not isinstance(key,str) or not re.fullmatch(r"[a-zA-Z0-9:_-]{1,80}",key)
                    or key in observed or c.get("status") not in STATUSES):
                continue
            # Prefix stable IDs to prevent browser data from replacing the transport checks.
            bid = key if key.startswith("browser:") else "browser:"+key
            if bid in observed:
                continue
            observed[bid] = {"id":bid,"kind":"browser","status":c["status"],
                        "detail":str(c.get("detail","Browser verification result."))[:500],
                        "url":project["url"]}
        if observed:
            return list(observed.values())
    return [{"id":"browser","kind":"browser","status":"not_run",
              "detail":"No valid browser verification was supplied for this project.","url":project["url"]}]


def _stable_url_id(url: str) -> str:
    return sha256(url.encode("utf-8")).hexdigest()[:12]


def project_status(checks: list[dict]) -> str:
    if any(c["status"] == "fail" for c in checks):
        return "fail"
    if any(c["status"] in {"unavailable", "not_run"} for c in checks):
        return "unavailable"
    return "pass"


def compare(previous: dict | None, current: dict) -> list[dict]:
    if not isinstance(previous,dict) or previous.get("source") != "live" or previous.get("schema_version") != 1:
        return []
    before = {}
    old_projects = previous.get("projects")
    if not isinstance(old_projects,list):
        return []
    for project in old_projects:
        if not isinstance(project,dict) or not isinstance(project.get("id"),str):
            continue
        old_checks = project.get("checks")
        if not isinstance(old_checks,list):
            continue
        for check in old_checks:
            if isinstance(check,dict) and isinstance(check.get("id"),str):
                before[project["id"],check["id"]] = check
    out=[]
    for project in current["projects"]:
        for c in project["checks"]:
            old=before.get((project["id"],c["id"]))
            if (old and old.get("status") == "pass" and c["status"] == "fail"
                    and old.get("url") == c["url"] and old.get("kind") == c["kind"]):
                out.append({"project_id":project["id"],"check_id":c["id"],
                            "severity":"high" if c["kind"] in ("http","marker","browser") else "medium",
                            "detail":c["detail"]})
    return out


def monitor(catalog: dict, *, previous: dict | None = None, browser: dict | None = None,
            run_url: str | None = None, fetcher: Callable[[str],dict] = fetch) -> dict:
    projects=validate_catalog(catalog)
    if run_url is not None:
        allowed_url(run_url)
        if urlsplit(run_url).hostname != "github.com":
            raise ValueError("run URL must be a GitHub URL")
    result={"schema_version":1,"source":"live","ran_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_url":run_url,"projects":[],"regressions":[]}
    for project in projects:
        url=project["url"]
        pins=project.get("pinned_sha256",{})
        page=[("http","http",_http),("marker","marker",lambda r:_content(r,project["marker"])
                                  if _http(r)[0]=="pass" else ("unavailable","Page unavailable for marker verification."))]
        if url in pins:
            page.append(("pin","hash",lambda r,d=pins[url]:_hash_check(r,d)))
        checks=_perform(fetcher,url,page)
        repo=project["repository"]
        repo_spec=[("repository","link",_http)]
        if repo in pins:
            repo_spec.append(("pin-repository","hash",lambda r,d=pins[repo]:_hash_check(r,d)))
        checks+=_perform(fetcher,repo,repo_spec)
        if project.get("documentation") and project["documentation"] != repo:
            docs=project["documentation"]
            docs_spec=[("documentation","link",_http)]
            if docs in pins:
                docs_spec.append(("pin-documentation","hash",lambda r,d=pins[docs]:_hash_check(r,d)))
            checks+=_perform(fetcher,docs,docs_spec)
        for kind,group in (("asset","assets"),("link","links")):
            for target in project.get(group,[]):
                key=kind+":"+_stable_url_id(target)
                spec=[(key,kind,_asset if kind=="asset" else _http)]
                if target in pins:
                    spec.append(("pin:"+_stable_url_id(target),"hash",lambda r,d=pins[target]:_hash_check(r,d)))
                checks+=_perform(fetcher,target,spec)
        checks+=_browser_checks(browser,project)
        result["projects"].append({"id":project["id"],"name":project["name"],"url":url,
                                 "status":project_status(checks),"checks":checks})
    result["regressions"]=compare(previous,result)
    return result


def _json(path: Path | None, *, optional: bool = False):
    if path is None:
        return None
    try:
        if path.stat().st_size > 4*1024*1024:
            raise ValueError("JSON input above limit")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if optional:
            return None
        raise


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--browser",type=Path)
    parser.add_argument("--run-url")
    args=parser.parse_args(argv)
    try:
        report=monitor(_json(args.catalog), previous=_json(args.previous,optional=True),
                       browser=_json(args.browser,optional=True),run_url=args.run_url)
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    except (OSError,ValueError) as e:
        parser.error(str(e))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
