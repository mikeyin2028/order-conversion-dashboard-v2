"""Local-only dashboard and read-only IMAP scanner for 163 Enterprise Mail."""
from __future__ import annotations

import email
import imaplib
import json
import os
import re
import hashlib
import base64
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = int(os.environ.get("DASHBOARD_PORT", "8766"))
IMAP_HOST = os.environ.get("MAIL_IMAP_HOST", "imaphz.qiye.163.com")
IMAP_PORT = int(os.environ.get("MAIL_IMAP_PORT", "993"))
DATA_FILE = ROOT / "data" / "dashboard.json"
GITHUB_REPO = os.environ.get("GITHUB_REPOSITORY", "mikeyin2028/order-conversion-dashboard-v2")
GITHUB_BRANCH = "main"
GITHUB_PATH = "docs/data/dashboard.json"
PUBLIC_DATA_FILE = ROOT / GITHUB_PATH


def load_dataset():
    if not DATA_FILE.exists():
        return {"updatedAt": None, "displayDays": 5, "records": []}
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"updatedAt": None, "displayDays": 5, "records": []}


def save_dataset(new_records, display_days=5):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    old = load_dataset()
    merged = {r.get("id"): r for r in old.get("records", []) if r.get("id")}
    for record in new_records:
        merged[record["id"]] = record
    result = {"updatedAt": datetime.now(timezone.utc).isoformat(), "displayDays": display_days, "records": sorted(merged.values(), key=lambda r: r.get("date", ""))}
    temp_file = DATA_FILE.with_suffix(".tmp")
    temp_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_file.replace(DATA_FILE)
    return result


def publish_dataset(dataset):
    # Publish only daily rollups, never per-message records or email metadata.
    buckets = {}
    for record in dataset["records"]:
        day = (record.get("date") or "")[:10]
        package = record.get("package") or "Unknown"
        kind = record.get("kind") or "UNKNOWN"
        key = (day, package, kind)
        bucket = buckets.setdefault(key, {"date": day, "package": package, "kind": kind,
                                           "successCount": 0, "errorCount": 0, "amount": 0,
                                           "runErrors": 0, "mailCount": 0})
        bucket["successCount"] += record.get("successCount") or 0
        bucket["errorCount"] += record.get("errorCount") or 0
        bucket["amount"] += record.get("amount") or 0
        bucket["runErrors"] += record.get("runErrors") or 0
        bucket["mailCount"] += 1
    public_data = {"updatedAt": dataset["updatedAt"], "displayDays": dataset.get("displayDays", 5), "records": list(buckets.values())}
    public_json = json.dumps(public_data, ensure_ascii=False, indent=2)

    # Keep the local Pages data file in sync with the private local source.
    try:
        PUBLIC_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp_file = PUBLIC_DATA_FILE.with_suffix(".tmp")
        temp_file.write_text(public_json, encoding="utf-8")
        temp_file.replace(PUBLIC_DATA_FILE)
    except OSError:
        return {"published": False, "local_saved": False, "reason": "local_public_summary_write_failed"}

    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        return {"published": False, "local_saved": True, "reason": "missing_token"}
    api = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_PATH}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    sha = None
    try:
        req = urllib.request.Request(f"{api}?ref={GITHUB_BRANCH}", headers=headers)
        with urllib.request.urlopen(req, timeout=20) as response:
            sha = json.loads(response.read().decode("utf-8")).get("sha")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return {"published": False, "local_saved": True, "reason": f"github_http_{exc.code}"}
    except OSError:
        return {"published": False, "local_saved": True, "reason": "github_network_error"}
    body = {"message": "Update dashboard data", "branch": GITHUB_BRANCH,
            "content": base64.b64encode(public_json.encode("utf-8")).decode("ascii")}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(api, data=json.dumps(body).encode("utf-8"), headers={**headers, "Content-Type": "application/json"}, method="PUT")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            response.read()
        return {"published": True, "local_saved": True}
    except urllib.error.HTTPError as exc:
        return {"published": False, "local_saved": True, "reason": f"github_http_{exc.code}"}
    except OSError:
        return {"published": False, "local_saved": True, "reason": "github_network_error"}


def decode_mime(value: str) -> str:
    parts = []
    for part, charset in decode_header(value or ""):
        if isinstance(part, bytes):
            parts.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(part)
    return "".join(parts)


def body_text(msg: email.message.Message) -> str:
    chunks = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() not in ("text/plain", "text/html"):
            continue
        raw = part.get_payload(decode=True)
        if raw:
            chunks.append(raw.decode(part.get_content_charset() or "utf-8", errors="replace"))
    text = "\n".join(chunks)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def extract(pattern: str, text: str):
    match = re.search(pattern, text, re.I)
    if not match:
        return None
    value = match.group(1).replace(",", "")
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return None


def scan_mailbox(username: str, app_password: str, days: int = 30):
    if not username.lower().endswith("@brightonsystems.com"):
        raise ValueError("账号必须是 @brightonsystems.com 企业邮箱。")
    since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))).strftime("%d-%b-%Y")
    # Python 3.8's IMAP4_SSL does not accept the timeout keyword.
    client = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
    try:
        client.login(username, app_password)
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("无法只读打开收件箱。")
        # Search by date on the server, then compare the decoded From header
        # locally. Some IMAP servers interpret FROM searches inconsistently.
        status, data = client.search(None, "SINCE", since)
        if status != "OK":
            raise RuntimeError("邮箱搜索失败。")
        ids = data[0].split()[-3000:]
        records = []
        for uid in ids:
            status, fetched = client.fetch(uid, "(BODY.PEEK[])")
            if status != "OK":
                continue
            raw = next((item[1] for item in fetched if isinstance(item, tuple)), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw)
            sender = parseaddr(decode_mime(msg.get("From", "")))[1].lower()
            if sender != "flagalert@myevergreen.com":
                continue
            subject = decode_mime(msg.get("Subject", ""))
            match = re.search(r"\b(SUCCESS|ERROR)\s*:\s*Package\s+(.+?)(?:\s+completed\b|\s+with\b|$)", subject, re.I)
            if not match:
                continue
            kind, package = match.group(1).upper(), match.group(2).strip()
            text = body_text(msg)
            date = parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else None
            records.append({
                "id": decode_mime(msg.get("Message-ID", "")).strip() or hashlib.sha256(raw).hexdigest(),
                "subject": subject, "package": package, "kind": kind,
                "date": (date.isoformat() if date else ""),
                "successCount": extract(r"(?:SuccessPOCount|SuccessCount)\s*:\s*([\d,.]+)", text),
                "errorCount": extract(r"(?:ErrorPOCount|ErrorCount)\s*:\s*([\d,.]+)", text),
                "amount": extract(r"SuccessOrderAmount\s*:\s*\$?([\d,.]+)", text),
                "runErrors": extract(r"Total Errors\s*:?\s*([\d,.]+)", text),
            })
        return {"count": len(records), "records": records, "days": days}
    finally:
        try:
            client.logout()
        except Exception:
            pass


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/api/status":
            dataset = load_dataset()
            return self.send_json(200, {"connected": False, "githubConfigured": bool(os.environ.get("GITHUB_TOKEN")), "recordCount": len(dataset["records"]), "updatedAt": dataset["updatedAt"], "message": "扫描凭据仅在提交本次请求时使用，不会保存。"})
        if self.path == "/api/data":
            return self.send_json(200, load_dataset())
        if self.path in ("/", "/index.html"):
            payload = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_error(404)

    def do_POST(self):
        if self.path != "/api/scan":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 8192:
                return self.send_json(413, {"error": "请求内容过大。"})
            form = parse_qs(self.rfile.read(size).decode("utf-8"), keep_blank_values=True)
            username = form.get("username", [""])[0].strip()
            app_password = form.get("appPassword", [""])[0]
            days = int(form.get("days", ["30"])[0])
            if not username or not app_password:
                return self.send_json(400, {"error": "请输入邮箱账号和客户端授权码。"})
            result = scan_mailbox(username, app_password, days)
            dataset = save_dataset(result["records"], days)
            publish = publish_dataset(dataset)
            return self.send_json(200, {"count": result["count"], "totalCount": len(dataset["records"]), "records": dataset["records"], "days": days, "updatedAt": dataset["updatedAt"], "publish": publish})
        except imaplib.IMAP4.error:
            return self.send_json(401, {"error": "邮箱认证失败。请检查账号、授权码和 IMAP 设置。"})
        except (ValueError, RuntimeError) as exc:
            return self.send_json(400, {"error": str(exc)})
        except Exception as exc:
            return self.send_json(502, {"error": f"扫描失败：{type(exc).__name__}。请确认 IMAP 服务地址和网络连接。"})

    def log_message(self, fmt, *args):
        # Do not log request bodies, credentials, or mailbox data.
        return


if __name__ == "__main__":
    print(f"看板已启动：http://{HOST}:{PORT}")
    print(f"IMAP 服务器：{IMAP_HOST}:{IMAP_PORT}（SSL，只读扫描）")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()

