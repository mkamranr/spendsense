#!/usr/bin/env python3
"""End-to-end check of a running SpendSense (standard library only — run it anywhere).

    python3 scripts/smoke_test.py --url http://localhost:8080          # creates, checks, deletes a test user
    python3 scripts/smoke_test.py --url http://localhost:8080 --keep   # keeps a demo account with the data

It exercises the real deployment: nginx → API → Dramatiq worker → PostgreSQL, OCR
included. Statements for the last three months are generated relative to today, so a
demo account shows data on the default dashboard. Exit code 0 means every check passed.
"""

import argparse
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[1] / "sample-statements"
DEMO_EMAIL, DEMO_PASSWORD = "demo@example.com", "spendsense-demo-2025"

# Same rows and known totals as backend/tests/fixtures.py ANALYTICS_STATEMENTS; months are relative.
# Card A, month M: net 1,770.00 (purchases + fee − refund; the payment never counts). Card B: 180.00.
CARD_A = {
    -2: [(3, "CARREFOUR CITY CENTRE", "200.00"), (6, "TALABAT DUBAI", "100.00"), (10, "ADNOC 1234 ABU DHABI", "100.00"), (15, "NETFLIX.COM", "50.00")],
    -1: [(3, "CARREFOUR CITY CENTRE", "300.00"), (4, "TALABAT DUBAI", "150.00"), (10, "ADNOC 1234 ABU DHABI", "150.00"), (15, "NETFLIX.COM", "50.00")],
    0: [(1, "TALABAT DUBAI", "200.00"), (3, "CARREFOUR CITY CENTRE", "400.00"), (5, "ADNOC 1234 ABU DHABI", "100.00"),
        (8, "TALABAT DUBAI", "100.00"), (12, "AMZN MKTP AE", "1000.00"), (18, "AMAZON.AE REFUND", "-200.00"),
        (20, "PAYMENT RECEIVED THANK YOU", "-2000.00"), (25, "ANNUAL FEE", "50.00"), (27, "BLUE MOON TAILORING", "120.00")],
}
CARD_B = [(4, "STARBUCKS DUBAI MALL", "30.00"), (11, "STARBUCKS DUBAI MALL", "30.00"), (14, "CAREEM RIDE", "60.00"),
          (18, "STARBUCKS DUBAI MALL", "30.00"), (25, "STARBUCKS DUBAI MALL", "30.00")]
CURRENT = [(1, "SPINNEYS JUMEIRAH", "86.40"), (2, "ENOC STATION 1021 DUBAI", "95.00"), (3, "TALABAT DUBAI", "54.00"),
           (4, "STARBUCKS DUBAI MALL", "28.00"), (5, "DEWA ONLINE", "412.30"), (6, "CAREEM RIDE", "37.00")]


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.token: str | None = None

    def call(self, method: str, path: str, body=None, files=None, form=None, raw=False):  # noqa: ANN001
        headers = {"Accept": "text/html" if raw else "application/json"}
        data = None
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if files is not None:
            boundary = uuid.uuid4().hex
            parts = []
            for k, v in (form or {}).items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
            name, content = files
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                         f"Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n")
            parts.append(f"--{boundary}--\r\n".encode())
            data = b"".join(parts)
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                payload = r.read()
                return r.status, (payload if raw else (json.loads(payload) if payload else None)), dict(r.headers)
        except urllib.error.HTTPError as e:
            payload = e.read()
            try:
                return e.code, json.loads(payload), dict(e.headers)
            except ValueError:
                return e.code, payload, dict(e.headers)


class Checks:
    def __init__(self):
        self.failed = 0

    def ok(self, cond: bool, label: str, detail: object = "") -> bool:
        mark = "\033[32m✓\033[0m" if cond else "\033[31m✗\033[0m"
        print(f"  {mark} {label}" + (f"  — {detail}" if detail and not cond else ""))
        self.failed += 0 if cond else 1
        return cond

    def section(self, title: str) -> None:
        print(f"\n\033[1m{title}\033[0m")


def month_shift(d: date, n: int) -> date:
    i = d.year * 12 + d.month - 1 + n
    return date(i // 12, i % 12 + 1, 1)


def csv_for(month: date, rows, currency: str = "AED") -> bytes:  # noqa: ANN001
    lines = ["Date,Description,Amount,Currency"]
    for day, desc, amount in rows:
        lines.append(f"{month.replace(day=day).isoformat()},{desc},{amount},{currency}")
    return ("\n".join(lines) + "\n").encode()


def wait(api: Client, sid: str, timeout: int) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, s, _ = api.call("GET", f"/api/v1/statements/{sid}")
        if s["processing_status"] in ("awaiting_review", "completed", "failed"):
            return s
        time.sleep(1)
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--keep", action="store_true", help=f"keep the data in a demo account ({DEMO_EMAIL})")
    ap.add_argument("--timeout", type=int, default=180, help="seconds to wait for each statement")
    ap.add_argument("--ai-url", help="also test AI with this OpenAI-compatible endpoint, as SpendSense's server sees it "
                                     "(e.g. http://ollama:11434/v1, or scripts/mock_llm_server.py)")
    ap.add_argument("--ai-model", default="mock-model", help="model name for --ai-url")
    args = ap.parse_args()
    api, c = Client(args.url), Checks()
    today = date.today()
    M = month_shift(today, -1)  # last full month carries the known totals
    months = {n: month_shift(M, n) for n in (-2, -1, 0)}

    c.section(f"Service at {args.url}")
    status, body, _ = api.call("GET", "/api/health")
    if not c.ok(status == 200 and body == {"status": "ok"}, "health check", (status, body)):
        print("\nSpendSense isn't reachable. Is it running?  docker compose ps")
        return 1
    status, page, headers = api.call("GET", "/", raw=True)
    c.ok(status == 200 and b"SpendSense" in page, "web app served")
    csp = {k.lower(): v for k, v in headers.items()}.get("content-security-policy", "")
    if csp:
        c.ok("frame-ancestors 'none'" in csp, "security headers (CSP) present")
    else:
        print("  · no security headers (fine for a dev server; nginx in docker-compose adds them)")
    status, cur, _ = api.call("GET", "/api/v1/currencies")
    c.ok(status == 200 and any(x["code"] == "PKR" for x in cur), f"{len(cur)} currencies available")
    c.ok(api.call("GET", "/api/v1/cards")[0] == 401, "API rejects unauthenticated requests")

    c.section("Account")
    email = DEMO_EMAIL if args.keep else f"smoke-{secrets.token_hex(4)}@example.com"
    password = DEMO_PASSWORD if args.keep else secrets.token_urlsafe(16)
    status, tok, _ = api.call("POST", "/api/v1/auth/register", {"email": email, "password": password, "full_name": "Demo User", "default_currency": "AED", "timezone": "Asia/Dubai"})
    if status == 409 and args.keep:
        status, tok, _ = api.call("POST", "/api/v1/auth/login", {"email": email, "password": password})
        api.token = tok["access_token"]
        print(f"  · demo account already exists — sign in as {email} / {password}")
        return 0
    if not c.ok(status == 201, f"register {email}", tok):
        return 1
    api.token = tok["access_token"]
    cards = {}
    for key, bank, name, last4, color in (("A", "ADCB", "TouchPoints Platinum", "4821", "#5B4FE0"), ("B", "Emirates NBD", "Skywards Infinite", "0917", "#2A2A5C")):
        status, card, _ = api.call("POST", "/api/v1/cards", {"bank_name": bank, "card_name": name, "last_four_digits": last4, "card_network": "Visa", "currency": "AED", "color": color})
        cards[key] = card["id"]
    c.ok(len(cards) == 2, "two cards created")

    c.section("Statement import (worker, parsers, OCR)")
    uploads: list[tuple[str, str]] = []

    def upload(name: str, content: bytes, card: str | None = None) -> str | None:
        status, st, _ = api.call("POST", "/api/v1/statements/upload", files=(name, content), form={"credit_card_id": cards[card]} if card else {})
        if c.ok(status == 201, f"upload {name}", st):
            uploads.append((name, st["id"]))
            return st["id"]
        return None

    for n, m in months.items():
        upload(f"adcb_{m:%Y-%m}.csv", csv_for(m, CARD_A[n]), "A")
    upload(f"enbd_{M:%Y-%m}.csv", csv_for(M, CARD_B), "B")
    upload(f"adcb_{today:%Y-%m}_to_date.csv", csv_for(today.replace(day=1), [r for r in CURRENT if r[0] <= today.day] or CURRENT[:1]), "A")
    for f in ("meezan_titanium_nov2025.csv", "adcb_touchpoints_nov2025.pdf", "adcb_touchpoints_nov2025_scanned.pdf", "enbd_skywards_nov2025.xlsx"):
        upload(f, (SAMPLES / f).read_bytes())
    locked_name = "fab_cashback_oct2025_protected.pdf"
    status, locked, _ = api.call("POST", "/api/v1/statements/upload", files=(locked_name, (SAMPLES / locked_name).read_bytes()))
    if c.ok(status == 201 and locked.get("processing_status") == "password_required", "password-protected PDF waits for its password", locked):
        status, err, _ = api.call("POST", f"/api/v1/statements/{locked['id']}/unlock", {"password": "not-the-password"})
        c.ok(status == 400 and "not-the-password" not in json.dumps(err), "a wrong statement password is refused (and not echoed)", status)
        status, opened, _ = api.call("POST", f"/api/v1/statements/{locked['id']}/unlock", {"password": "demo1234"})
        if c.ok(status == 200, "the right password unlocks it; only the unlocked copy is kept", opened):
            uploads.append((locked_name, locked["id"]))
    status, dup, _ = api.call("POST", "/api/v1/statements/upload", files=("again.csv", (SAMPLES / "meezan_titanium_nov2025.csv").read_bytes()))
    c.ok(status == 409, "re-uploading the same file is detected as a duplicate", status)

    results = {}
    for name, sid in uploads:
        s = wait(api, sid, args.timeout)
        results[name] = s
        c.ok(s["processing_status"] == "awaiting_review", f"{name}: {s['transaction_count']} transactions extracted", s.get("error_message") or s["processing_status"])

    pdf = results.get("adcb_touchpoints_nov2025.pdf", {})
    c.ok(pdf.get("reconciliation", {}).get("status") == "match", "PDF totals reconcile with the printed statement totals")
    fab = results.get(locked_name, {})
    c.ok(fab.get("password_protected") is True and fab.get("reconciliation", {}).get("status") == "match",
         "unlocked statement read and reconciled")
    _, all_cards, _ = api.call("GET", "/api/v1/cards")
    found = [x for x in all_cards if x["last_four_digits"] == "4417"]
    c.ok(len(found) == 1 and found[0]["source"] == "statement" and fab.get("credit_card_id") == found[0]["id"],
         "card printed on a statement (FAB ending 4417) added to the card list automatically")
    scan = results.get("adcb_touchpoints_nov2025_scanned.pdf", {})
    c.ok(scan.get("used_ocr") is True, "scanned PDF read with OCR")

    c.section("Review, categorization, import")
    for name, sid in uploads:
        _, pv, _ = api.call("GET", f"/api/v1/statements/{sid}/preview")
        rows = pv["transactions"]
        if name.endswith("scanned.pdf"):
            c.ok(sum(r["is_duplicate"] for r in rows) >= 4, "scan's rows flagged as duplicates of the text PDF")
        if name.endswith(".xlsx"):
            status, err, _ = api.call("POST", f"/api/v1/statements/{sid}/approve", {})
            c.ok(status == 400, "a row with an unreadable amount blocks import")
            bad = next(r for r in rows if r["amount"] is None)
            api.call("PATCH", f"/api/v1/statements/{sid}/transactions/{bad['id']}", {"amount": "12.00"})
        if name.startswith("adcb_") and name.endswith(".csv") and "to_date" not in name:
            adnoc = next((r for r in rows if "ADNOC" in r["original_description"]), None)
            if adnoc and name == f"adcb_{M:%Y-%m}.csv":
                c.ok(adnoc["merchant_name"] == "ADNOC" and adnoc["suggestion_source"] == "merchant", "ADNOC recognized from the merchant database")
        status, res, _ = api.call("POST", f"/api/v1/statements/{sid}/approve", {})
        if status != 200:
            c.ok(False, f"import {name}", res)
    c.ok(True, f"{len(uploads)} statements imported")

    c.section(f"Analytics ({M:%B %Y}, AED unless noted)")
    q = f"month={M.isoformat()}"
    _, a, _ = api.call("GET", f"/api/v1/analytics/overview?{q}&card_id={cards['A']}")
    c.ok(a["net_spend"] == "1770.00", "card A net spend 1,770.00 (refund subtracted, payment ignored)", a["net_spend"])
    _, b, _ = api.call("GET", f"/api/v1/analytics/overview?{q}&card_id={cards['B']}")
    c.ok(b["net_spend"] == "180.00", "card B net spend 180.00", b["net_spend"])
    _, prev, _ = api.call("GET", f"/api/v1/analytics/overview?month={months[-1].isoformat()}&card_id={cards['A']}")
    c.ok(prev["net_spend"] == "650.00", "previous month 650.00", prev["net_spend"])
    _, pk, _ = api.call("GET", "/api/v1/analytics/overview?month=2025-11-01&currency=PKR")
    c.ok(pk["net_spend"] == "29440.55", "PKR kept separate: 29,440.55 PKR", pk["net_spend"])
    _, mer, _ = api.call("GET", f"/api/v1/analytics/merchants?{q}&card_id={cards['B']}")
    c.ok(mer["most_frequent"][0]["name"] == "Starbucks", "Starbucks is card B's most frequent merchant")
    _, daily, _ = api.call("GET", f"/api/v1/analytics/daily?{q}&card_id={cards['A']}")
    flagged = [d["date"] for d in daily["days"] if d["unusual"]]
    c.ok(flagged == [M.replace(day=12).isoformat()], "the 1,000 AED Amazon day is flagged as unusual", flagged)
    for name in ("monthly?months=12", "categories", "category-trends?months=6", "cards", "comparison", "patterns"):
        status, _, _ = api.call("GET", f"/api/v1/analytics/{name}{'&' if '?' in name else '?'}{q}")
        c.ok(status == 200, f"/analytics/{name.split('?')[0]}")

    c.section("Subscriptions, alerts, reports, assistant")
    netflix = [(15, "NETFLIX.COM", "50.00")]
    for n in (-5, -4, -3):  # older months only, so the known totals above don't change
        m = month_shift(M, n)
        sid = upload(f"adcb_{m:%Y-%m}_netflix.csv", csv_for(m, netflix), "A")
        if sid:
            wait(api, sid, args.timeout)
            api.call("POST", f"/api/v1/statements/{sid}/approve", {})
    _, rec, _ = api.call("GET", "/api/v1/recurring")
    nf = next((r for r in rec if r["merchant_name"] == "Netflix"), None)
    c.ok(nf is not None and nf["frequency"] == "monthly", "Netflix detected as a monthly subscription", rec)
    c.ok(not any(r["merchant_name"] == "Carrefour" for r in rec), "groceries are not mistaken for a subscription")
    _, notes, _ = api.call("GET", "/api/v1/notifications")
    kinds = {n["kind"] for n in notes["items"]}
    c.ok({"statement_ready", "new_recurring"} <= kinds and notes["unread"] > 0, f"in-app alerts created ({', '.join(sorted(kinds))})", kinds)

    def report(body: dict) -> bytes | None:
        status, r, _ = api.call("POST", "/api/v1/reports/generate", body)
        if status != 202:
            return None
        deadline = time.time() + args.timeout
        while r["status"] in ("queued", "running") and time.time() < deadline:
            time.sleep(1)
            _, r, _ = api.call("GET", f"/api/v1/reports/{r['id']}")
        if r["status"] != "ready":
            return None
        status, content, _ = api.call("GET", f"/api/v1/reports/{r['id']}/download", raw=True)
        return content if status == 200 else None

    pdf = report({"report_type": "monthly", "format": "pdf", "month": f"{M:%Y-%m}"})
    c.ok(bool(pdf) and pdf.startswith(b"%PDF"), "monthly PDF report generated by the worker")
    xlsx = report({"report_type": "annual", "format": "xlsx", "year": M.year})
    c.ok(bool(xlsx) and xlsx[:2] == b"PK", "annual Excel report generated")
    rows_csv = report({"report_type": "transactions", "format": "csv", "month": f"{M:%Y-%m}"})
    c.ok(bool(rows_csv) and b"1000.00" in rows_csv, "transactions CSV contains the Amazon purchase")
    export = report({"report_type": "full_export", "format": "zip"})
    if c.ok(bool(export), "full data export generated"):
        import io
        import zipfile
        names = zipfile.ZipFile(io.BytesIO(export)).namelist()
        c.ok("transactions.csv" in names and "profile.json" in names, f"export contains {len(names)} files incl. transactions.csv")
    _, ans, _ = api.call("POST", "/api/v1/assistant/ask", {"question": "How much did I spend at Amazon last month?"})
    c.ok("AED 800.00" in ans.get("answer", "") and ans.get("source") == "rules", f"assistant: “{ans.get('answer')}”", ans)

    if args.ai_url:
        c.section(f"Optional AI via {args.ai_url}")
        status, prov, _ = api.call("POST", "/api/v1/ai/providers", {"provider_name": "Smoke test LLM", "preset": "custom", "provider_type": "local",
                                                                    "base_url": args.ai_url, "model_name": args.ai_model})
        if c.ok(status == 201, "provider saved", prov):
            c.ok(prov["effective_type"] == "local", "endpoint classified as local", prov.get("effective_type"))
            _, t, _ = api.call("POST", f"/api/v1/ai/providers/{prov['id']}/test")
            c.ok(t["ok"], f"connection test: {t['message']}", t["message"])
            status, _, _ = api.call("POST", "/api/v1/ai/categorize")
            c.ok(status == 403, "nothing is sent while AI is off (default)")
            api.call("PUT", "/api/v1/ai/settings", {"ai_enabled": True, "privacy_level": "local", "allow_aggregates": True})
            upload("ai_unknown_merchants.csv", csv_for(M, [(9, "ZAHRA FLORAL STUDIO 4471", "180.00"), (16, "NOOR BAKERY 22", "34.50")]), "A")
            sid = uploads[-1][1]
            wait(api, sid, args.timeout)
            _, pv, _ = api.call("GET", f"/api/v1/statements/{sid}/preview")
            ai_rows = [r for r in pv["transactions"] if r["suggestion_source"] == "llm"]
            c.ok(len(ai_rows) >= 1, f"AI categorized {len(ai_rows)} of 2 unknown merchants during import")
            api.call("POST", f"/api/v1/statements/{sid}/approve", {})
            status, ins, _ = api.call("POST", f"/api/v1/ai/insights?month={M.isoformat()}")
            c.ok(status == 200 and bool(ins.get("summary")), "AI insights written from aggregates", ins)
            _, act, _ = api.call("GET", "/api/v1/ai/activity")
            c.ok(any(a["action"] == "categorize" and a["destination"] == "local" for a in act), "activity log records where data went")

    c.section("Wrap-up")
    if args.keep:
        print(f"  · demo account kept — open {args.url} and sign in as {email} / {password}")
    else:
        status, _, _ = api.call("DELETE", "/api/v1/users/me", {"password": password})
        c.ok(status == 204, "test account and all its data deleted")

    summary = "\033[32mAll checks passed" if not c.failed else f"\033[31m{c.failed} check(s) failed"
    print(f"\n{summary}\033[0m")
    return 1 if c.failed else 0


if __name__ == "__main__":
    sys.exit(main())
