"""Local web page. Binds to 127.0.0.1 only. JSON routes under /api/ call core."""
import datetime
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import core, db
from .errors import FbError

HOST = "127.0.0.1"

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Food Bank Stock</title>
<style>
body{font-family:system-ui,sans-serif;margin:1.5rem;max-width:60rem}
nav button{font-size:1.1rem;padding:.5rem 1rem;margin-right:.3rem}
nav button.on{background:#234;color:#fff}
section{display:none;margin-top:1rem} section.on{display:block}
label{display:block;margin:.5rem 0} input{font-size:1.1rem;padding:.3rem;width:20rem}
table{border-collapse:collapse;margin-top:.5rem} td,th{border:1px solid #bbb;padding:.3rem .6rem;text-align:left}
#msg{margin-top:1rem;padding:.6rem;font-size:1.1rem} .bad{background:#fdd} .good{background:#dfd}
@media print{nav,#msg,form{display:none}}
</style></head><body>
<h1>Food Bank Stock</h1>
<nav><button data-t="receive" class="on">Receive</button><button data-t="pick">Pick</button>
<button data-t="stock">Stock</button><button data-t="expiring">Expiring</button></nav>
<div id="msg"></div>
<section id="receive" class="on"><form id="fr">
<label>Scan or type the barcode <input name="code" autofocus required></label>
<label>Quantity <input name="qty" type="number" min="1" required></label>
<label>Expiry date (check the package) <input name="expiry" type="date"></label>
<label>Lot (optional) <input name="lot"></label>
<label>Shelf <input name="location" placeholder="A-01"></label>
<label>Item name (only for a new item) <input name="name"></label>
<button>Save donation</button></form></section>
<section id="pick"><form id="fp">
<label>Order number <input name="order" required></label>
<label>Lines, one per row: barcode=quantity<br><textarea name="lines" rows="5" cols="40" required></textarea></label>
<label>Keep food with at least this many days left <input name="min_days" type="number" min="0" value="0"></label>
<label><input type="checkbox" name="allow_short" style="width:auto"> Save even if short</label>
<button>Make pick list</button></form><div id="pl"></div></section>
<section id="stock"><div id="st"></div></section>
<section id="expiring"><label>Days ahead <input id="days" type="number" min="0" value="30"></label><div id="ex"></div></section>
<script>
const $=s=>document.querySelector(s);
function esc(t){return String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function say(t,ok){const m=$('#msg');m.textContent=t;m.className=ok?'good':'bad'}
async function api(path,body){const r=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});return r.json()}
function table(head,rows){return '<table><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+esc(c)+'</td>').join('')+'</tr>').join('')+'</table>'}
async function show(t){document.querySelectorAll('nav button,section').forEach(e=>e.classList.toggle('on',e.dataset.t===t||e.id===t));
 if(t==='stock'){const d=await api('stock');$('#st').innerHTML=d.items.length?table(['Item','Shelf','Lot','Expires','On hand'],d.items.flatMap(i=>i.lots.map(l=>[i.item_name,l.location,l.lot_code,l.expiry_text,l.qty_on_hand]))):'No stock.'}
 if(t==='expiring'){const d=await api('expiring?days='+$('#days').value),x=await api('expired');
  $('#ex').innerHTML='<h3>Expiring soon</h3>'+table(['Expires','Item','Lot','Shelf','On hand',''],d.lots.map(l=>[l.expiry_text,l.item_name,l.lot_code,l.location,l.qty_on_hand,l.days_text]))+
  '<h3>Expired (take off the shelf)</h3>'+table(['Expired on','Item','Lot','Shelf','On hand',''],x.lots.map(l=>[l.expiry_text,l.item_name,l.lot_code,l.location,l.qty_on_hand,l.days_text]))}}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>show(b.dataset.t));
$('#days').onchange=()=>show('expiring');
$('#fr').onsubmit=async e=>{e.preventDefault();const f=Object.fromEntries(new FormData(e.target));const d=await api('receive',f);say(d.message,d.ok);if(d.ok){e.target.reset();e.target.code.focus()}};
$('#fp').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);
 const lines=f.get('lines').split('\\n').map(s=>s.trim()).filter(Boolean).map(s=>{const[c,q]=s.split('=');return{code:(c||'').trim(),qty:(q||'').trim()}});
 const d=await api('pick',{order:f.get('order'),lines,min_days:f.get('min_days'),allow_short:f.get('allow_short')==='on'});
 say(d.message,d.ok);if(d.rows){$('#pl').innerHTML='<h3>Pick list '+esc(d.order_id)+' (walking order)</h3>'+table(['Shelf','Item','Lot','Expires','Take'],d.rows.map(r=>[r.location,r.item_name,r.lot_code,r.expiry_text,r.qty]))+(d.rows.length?'<button onclick="print()">Print</button>':'')}};
</script></body></html>
"""


def _int(value, default):
    if value in (None, ""):
        return default
    text = str(value).strip()
    if not text.isdigit():
        raise FbError("WEB001", "Type a whole number, 0 or more.")
    return int(text)


class Handler(BaseHTTPRequestHandler):
    db_path = "fbwms.db"
    today = None  # a fixed date, or None for the real date

    def log_message(self, *args):
        pass  # keep the console quiet

    def _send(self, status, body, ctype):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj), "application/json")

    def _not_found(self):
        self._send(404, "Page not found.", "text/plain; charset=utf-8")

    def _day(self):
        return self.today or datetime.date.today()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        routes = {"/api/stock": self.api_stock, "/api/expiring": self.api_expiring,
                  "/api/expired": self.api_expired}
        if url.path not in routes:
            return self._not_found()
        self._run(routes[url.path], q)

    def do_POST(self):
        url = urlparse(self.path)
        routes = {"/api/receive": self.api_receive, "/api/pick": self.api_pick,
                  "/api/adjust": self.api_adjust}
        if url.path not in routes:
            return self._not_found()
        try:
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json(400, {"ok": False, "message": "The form data could not be read."})
        self._run(routes[url.path], body)

    def _run(self, fn, data):
        conn = None
        try:
            conn = db.connect(self.db_path)
            self._json(200, {"ok": True, **fn(conn, data)})
        except FbError as e:
            self._json(409 if e.exit_code == 1 else 400, {"ok": False, "message": e.message})
        except sqlite3.Error:
            self._json(500, {"ok": False, "message": "The data file could not be read or saved."})
        except Exception:  # never show a stack trace to a volunteer
            self._json(500, {"ok": False, "message": "Something went wrong. Try again."})
        finally:
            if conn:
                conn.close()

    # ---- routes ----
    def api_stock(self, conn, q):
        items = core.stock(conn, q.get("location"))
        for it in items:
            for l in it["lots"]:
                l["expiry_text"] = core.fmt_date(l["expiry_date"])
        return {"items": items}

    def api_expiring(self, conn, q):
        return {"lots": core.expiring(conn, self._day(), _int(q.get("days"), 30))}

    def api_expired(self, conn, q):
        return {"lots": core.expired(conn, self._day())}

    def api_receive(self, conn, b):
        res = core.receive(conn, self._day(), b.get("code"), b.get("qty", ""), b.get("expiry"),
                           b.get("lot"), b.get("location"), b.get("name"),
                           bool(b.get("accept_expired")))
        return {"message": res["message"], "lot": res["lot"]}

    def api_pick(self, conn, b):
        lines = [(l.get("code"), l.get("qty")) for l in b.get("lines") or [] if isinstance(l, dict)]
        res = core.pick(conn, self._day(), b.get("order"), lines, _int(b.get("min_days"), 0),
                        bool(b.get("allow_short")))
        for r in res["rows"]:
            r["expiry_text"] = core.fmt_date(r["expiry_date"])
        texts = [core.short_text(res["order_id"], s) for s in res["short"]]
        if res["short"] and not res["saved"]:
            texts.append("Nothing was saved. Tick 'Save even if short' to save what is on the shelf.")
        msg = " ".join(texts) or f"Pick list {res['order_id']} saved."
        return {**res, "ok": not res["short"], "message": msg}

    def api_adjust(self, conn, b):
        return core.adjust(conn, b.get("lot_id", ""), b.get("qty", ""), b.get("reason"))


def make_server(db_path, port=8080, today=None):
    """Create the server on 127.0.0.1. Port 0 picks a free port."""
    handler = type("BoundHandler", (Handler,), {"db_path": db_path, "today": today})
    return ThreadingHTTPServer((HOST, port), handler)
