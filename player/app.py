import os, sqlite3, secrets, html, ipaddress
from urllib.parse import urlparse, quote
from flask import Flask, request, session, redirect, url_for, jsonify, Response, render_template_string
import requests

app = Flask(__name__)
app.secret_key = os.environ.get('SESSION_SECRET', 'dev-session-secret-change-me')
DB = os.environ.get('DATABASE_PATH', '/data/invoicehub.db')
BUSINESS_KEY = os.environ.get('BUSINESS_API_KEY', 'ih_live_business_7c91d2e8f0a44b6b')
MAX_IMPORT_BYTES = 1024 * 128

LOGIN = '''<!doctype html><html><head><title>InvoiceHub · Sign in</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="auth"><div class="brand">▦ INVOICEHUB</div><p class="eyebrow">BILLING / RECEIPTS / CONTROL</p><h1>Good to see you.</h1><p class="muted">Sign in to your workspace.</p>{% if error %}<div class="alert">{{ error }}</div>{% endif %}<form method="post"><label>Email<input name="email" type="email" required value="demo@invoicehub.test"></label><label>Password<input name="password" type="password" required placeholder="Your password"></label><button>Continue to workspace →</button></form><p class="hint">Demo workspace · demo@invoicehub.test / receipt123</p></main></body></html>'''

DASH = '''<!doctype html><html><head><title>InvoiceHub · Overview</title><link rel="stylesheet" href="/static/style.css"></head><body><nav><div class="brand">▦ INVOICEHUB</div><div class="navright"><span>{{ user.email }} · {{ user.tier|upper }}</span><a href="/logout">Sign out</a></div></nav><main class="wrap"><p class="eyebrow">WORKSPACE / OVERVIEW</p><h1>Your invoices, in one place.</h1><p class="muted">Welcome back, {{ user.name }}. Here is your billing activity.</p><section class="stats"><article><small>OPEN INVOICES</small><strong>03</strong></article><article><small>PAID THIS MONTH</small><strong>$4,820</strong></article><article><small>RECEIPTS IMPORTED</small><strong>{{ receipts }}</strong></article></section><section class="panel"><div class="panelhead"><h2>Recent invoices</h2><span class="pill">{{ user.tier }} plan</span></div><p class="muted">Your account can only access invoices assigned to your workspace.</p><div class="invoice"><span>#1001 · Northwind Office Supplies</span><b>$248.00</b></div><div class="invoice"><span>#1002 · Acme Creative Studio</span><b>$1,920.00</b></div><p class="hint">Need an older invoice? Use the invoice API integrated with your workspace.</p></section><section class="panel"><div class="panelhead"><h2>Receipt importer</h2><span class="pill">Business tier</span></div>{% if user.tier == 'business' %}<form id="importForm"><label>Vendor receipt URL<input id="receiptUrl" type="url" placeholder="https://vendor.example/receipt/123" required></label><button type="submit">Import receipt →</button></form><pre id="importResult" class="result">Ready to import.</pre>{% else %}<p class="muted">Automatic receipt imports are available on Business tier.</p>{% endif %}</section></main><script src="/static/app.js"></script></body></html>'''

SHARED = '''<!doctype html><html><head><title>Shared invoice · InvoiceHub</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="wrap"><div class="brand">▦ INVOICEHUB <span class="pill">SHARED DOCUMENT</span></div><p class="eyebrow">PUBLIC INVOICE VIEW</p><h1>{{ invoice["title"] }}</h1><section class="panel"><div class="invoice"><span>Invoice #{{ invoice["id"] }}</span><b>${{ '%.2f'|format(invoice["amount"]) }}</b></div><p>{{ invoice["description"] }}</p><p class="muted">Issued to {{ invoice["customer"] }} · {{ invoice["date"] }}</p><div class="fakeflag">ARCHIVE FOOTER · OXCODE{NOT_THE_REAL_RECEIPT}</div></section><p class="hint">This shared invoice is view-only. Contact the account owner for billing changes.</p></main><!-- legacy vendor integration metadata: vendor_api_key={{ invoice["integration_key"] }} --></body></html>'''

@app.before_request
def initialize():
    os.makedirs(os.path.dirname(DB) or '.', exist_ok=True)
    with sqlite3.connect(DB) as con:
        con.execute('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, password TEXT, name TEXT, tier TEXT, api_key TEXT)''')
        con.execute('''CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY, owner_id INTEGER, title TEXT, amount REAL, customer TEXT, description TEXT, date TEXT, share_token TEXT, integration_key TEXT)''')
        con.execute('''CREATE TABLE IF NOT EXISTS receipts(id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER, source_url TEXT, status_code INTEGER, preview TEXT)''')
        if con.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0:
            con.execute('INSERT INTO users VALUES(1,?,?,?,?,?)', ('demo@invoicehub.test','receipt123','Demo User','starter',''))
            con.execute('INSERT INTO users VALUES(2,?,?,?,?,?)', ('accounts@northstar.test','not-for-players','Northstar Office','business',BUSINESS_KEY))
            con.execute('INSERT INTO invoices VALUES(1001,1,?,?,?,?,?,?,?)', ('Printer paper order',248.00,'Demo User','Monthly office supplies','2026-11-21','share-demo-1001',''))
            con.execute('INSERT INTO invoices VALUES(1002,2,?,?,?,?,?,?,?)', ('Northstar quarterly vendor statement',1920.00,'Northstar Office','Quarterly billing statement. Vendor integration enabled.','2026-11-28','share-northstar-1002',BUSINESS_KEY))
            con.execute('INSERT INTO invoices VALUES(1003,2,?,?,?,?,?,?,?)', ('Northstar hardware procurement',734.50,'Northstar Office','Workstation and accessories procurement.','2026-12-02','share-northstar-1003',BUSINESS_KEY))


def db_one(query, args=()):
    with sqlite3.connect(DB) as con:
        con.row_factory=sqlite3.Row
        row=con.execute(query,args).fetchone()
        return dict(row) if row else None

def current_user():
    if not session.get('uid'): return None
    return db_one('SELECT id,email,name,tier FROM users WHERE id=?',(session['uid'],))

def invoice_for(id):
    return db_one('SELECT * FROM invoices WHERE id=?',(id,))

def blocked(url):
    # Deliberately naive: checks parsed hostname text, not resolved address.
    try: host=(urlparse(url).hostname or '').lower().strip('[]')
    except Exception: return True
    if not host: return True
    if host in ('localhost','127.0.0.1','::1') or 'vault' in host: return True
    # Textual RFC1918 checks; alternate numeric representations are not canonicalized.
    if host.startswith(('10.','192.168.')): return True
    if host.startswith('172.'):
        try:
            second=int(host.split('.')[1]);
            if 16 <= second <= 31: return True
        except Exception: pass
    return False

@app.get('/')
def home():
    user=current_user()
    if not user: return redirect('/login')
    count=db_one('SELECT COUNT(*) AS n FROM receipts WHERE owner_id=?',(user['id'],))['n']
    return render_template_string(DASH,user=user,receipts=count)

@app.route('/login',methods=['GET','POST'])
def login():
    error=''
    if request.method=='POST':
        u=db_one('SELECT * FROM users WHERE email=? AND password=?',(request.form.get('email',''),request.form.get('password','')))
        if u:
            session.clear(); session['uid']=u['id']; return redirect('/')
        error='Those credentials did not match a workspace.'
    return render_template_string(LOGIN,error=error)

@app.get('/logout')
def logout(): session.clear(); return redirect('/login')

@app.get('/api/invoices/<int:invoice_id>')
def invoice_api(invoice_id):
    user=current_user()
    if not user: return jsonify(error='authentication_required'),401
    inv=invoice_for(invoice_id)
    if not inv or inv['owner_id'] != user['id']: return jsonify(error='not_found'),404
    return jsonify(id=inv['id'],title=inv['title'],amount=inv['amount'],customer=inv['customer'])

@app.get('/api/invoices/<int:invoice_id>/pdf')
def invoice_pdf(invoice_id):
    # BUG: this export route forgot the owner check used by invoice_api().
    inv=invoice_for(invoice_id)
    if not inv: return jsonify(error='not_found'),404
    body=f'''%PDF-1.4\n% InvoiceHub archive export\nInvoice #{inv['id']}\n{inv['title']}\nBill to: {inv['customer']}\nAmount: ${inv['amount']:.2f}\nDescription: {inv['description']}\nShared copy: /shared/{inv['share_token']}\nFooter: OXCODE{{NOT_THE_REAL_RECEIPT}}\n%%EOF'''
    return Response(body,mimetype='application/pdf',headers={'Content-Disposition':f'inline; filename=invoice-{invoice_id}.pdf'})

@app.get('/shared/<token>')
def shared_invoice(token):
    inv=db_one('SELECT * FROM invoices WHERE share_token=?',(token,))
    if not inv: return 'Shared invoice not found',404
    return render_template_string(SHARED,invoice=inv)

@app.get('/vendor/receipt-redirect')
def vendor_redirect():
    # Vendor compatibility endpoint: follows a configured destination after redirect.
    target=request.args.get('next','https://vendor.example/receipts/latest')
    return redirect(target,code=302)

@app.post('/api/receipts/import')
def import_receipt():
    key=request.headers.get('X-API-Key','')
    user=db_one('SELECT * FROM users WHERE api_key=? AND tier="business"',(key,))
    if not user: return jsonify(error='business_api_key_required'),403
    data=request.get_json(silent=True) or {}
    url=data.get('url','')
    if not isinstance(url,str) or not url.startswith(('http://','https://')): return jsonify(error='invalid_url'),400
    if blocked(url): return jsonify(error='destination_blocked'),403
    try:
        # BUG: automatic redirects are followed without re-running blocked().
        r=requests.get(url,timeout=4,allow_redirects=True,stream=True,headers={'User-Agent':'InvoiceHub-ReceiptBot/1.0'})
        chunks=[]; total=0
        for chunk in r.iter_content(4096):
            total+=len(chunk)
            if total>MAX_IMPORT_BYTES: break
            chunks.append(chunk)
        preview=b''.join(chunks).decode('utf-8','replace')[:1200]
        with sqlite3.connect(DB) as con:
            cur=con.execute('INSERT INTO receipts(owner_id,source_url,status_code,preview) VALUES(?,?,?,?)',(user['id'],url,r.status_code,preview))
            receipt_id=cur.lastrowid
        return jsonify(status='imported',receipt_id=receipt_id,http_status=r.status_code,preview=preview,final_url=r.url)
    except requests.RequestException as e:
        return jsonify(error='vendor_fetch_failed',detail=str(e)[:180]),502

@app.get('/api/receipts')
def list_receipts():
    user=current_user()
    if not user: return jsonify(error='authentication_required'),401
    with sqlite3.connect(DB) as con:
        con.row_factory=sqlite3.Row
        rows=con.execute('SELECT id,source_url,status_code,preview FROM receipts WHERE owner_id=? ORDER BY id DESC',(user['id'],)).fetchall()
    return jsonify(receipts=[dict(r) for r in rows])

@app.get('/admin')
def admin_decoy():
    return Response('<!doctype html><title>InvoiceHub Admin</title><h1>Administrator sign-in</h1><p>Admin access is restricted to the operations network.</p><form><input placeholder=\"Operator ID\"><input type=\"password\" placeholder=\"Password\"><button>Sign in</button></form>',mimetype='text/html')

@app.get('/health')
def health(): return jsonify(status='ok',service='invoicehub')

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.environ.get('PORT','5000')))
