"""Aman paddy procurement application portal — Flask + SQLite (bn/en)
Run: pip install flask && python app.py  -> http://localhost:5000
Admin: /?view=login  (env ADMIN_USER / ADMIN_PASS, defaults admin / admin123 — CHANGE THEM)
Edit CONFIG below for your own upazila. Use your own office's logo/branding only if authorised.
"""
import os, re, io, csv, random, sqlite3, secrets
from functools import wraps
from flask import Flask, request, redirect, render_template_string, g, session, Response

CONFIG = dict(
    season_bn="২০২৬–২৭ মৌসুম", season_en="2026–27 Season",
    place_bn="বালিয়াডাঙ্গী উপজেলা · ঠাকুরগাঁও", place_en="Baliadangi Upazila · Thakurgaon",
    office_bn="উপজেলা নির্বাহী অফিসারের কার্যালয়, বালিয়াডাঙ্গী, ঠাকুরগাঁও",
    office_en="Upazila Nirbahi Officer's Office, Baliadangi, Thakurgaon",
    contact_bn="যোগাযোগ: উপজেলা নির্বাহী অফিসারের কার্যালয় (ফোন/ইমেইল এখানে দিন)",
    contact_en="Contact: UNO office (add phone/email here)",
    unions=["পাড়িয়া", "চাড়োল", "ধনতলা", "বড়পলাশবাড়ি", "দুওসুও", "ভানোর", "আমজানখোর", "বড়বাড়ি"],
    prefix="AMN26",
)
# class by total land (shatak): big >750, medium 250–750, small 50–249, marginal <=49
CLASSES = [("big", 751, 10**9, "বড় কৃষক", "Large", "৭৫০ শতকের বেশি"),
           ("medium", 250, 750, "মাঝারি কৃষক", "Medium", "২৫০–৭৫০ শতক"),
           ("small", 50, 249, "ক্ষুদ্র কৃষক", "Small", "৫০–২৪৯ শতক"),
           ("marginal", 0, 49, "প্রান্তিক কৃষক", "Marginal", "৪৯ শতক পর্যন্ত")]
STATUS = {"pending": ("যাচাই চলছে", "Under review"), "approved": ("অনুমোদিত", "Approved"), "rejected": ("বাতিল", "Rejected")}
UI = {  # key: (bn, en)
    "home": ("হোম", "Home"), "status": ("আবেদনের অবস্থা", "Application status"), "card": ("কার্ড ডাউনলোড", "Download card"),
    "contact": ("যোগাযোগ", "Contact"), "login": ("অ্যাডমিন লগইন", "Admin login"), "logout": ("লগআউট", "Logout"),
    "title": ("অভ্যন্তরীণ আমন ধান সংগ্রহ", "Domestic Aman Paddy Procurement"),
    "intro": ("সরকারি আমন ধান সংগ্রহ কর্মসূচিতে ধান বিক্রির জন্য আবেদন করুন। আবেদন জমা হলে আপনার আবেদন কার্ড সংগ্রহ করুন।",
              "Apply to sell paddy under the Aman procurement programme. After submitting, collect your application card."),
    "apply": ("আবেদন করুন ↓", "Apply ↓"), "form": ("কৃষকের আবেদন ফরম", "Farmer application form"),
    "formhint": ("জাতীয় পরিচয়পত্র অনুযায়ী কৃষকের তথ্য দিন। জমা দেওয়ার আগে মোবাইল নম্বর ও ঠিকানা মিলিয়ে নিন।",
                 "Enter details exactly as on your NID. Check mobile number and address before submitting."),
    "req": ("তারকা (*) চিহ্নিত ঘরগুলো পূরণ করতে হবে।", "Fields marked * are required."),
    "s_id": ("কৃষকের পরিচয়", "Farmer identity"), "s_addr": ("কৃষকের ঠিকানা", "Farmer address"), "s_land": ("জমি ও আমন চাষের তথ্য", "Land & Aman cultivation"),
    "name": ("কৃষকের নাম", "Farmer's name"), "father": ("পিতার নাম", "Father's name"),
    "nid": ("জাতীয় পরিচয়পত্র নম্বর", "NID number"), "nid_h": ("১০, ১৩ বা ১৭টি সংখ্যা।", "10, 13 or 17 digits."),
    "mobile": ("মোবাইল নম্বর", "Mobile number"), "mobile_h": ("১১টি সংখ্যা। ০১৩ থেকে ০১৯ দিয়ে শুরু।", "11 digits, starting 013–019."),
    "union": ("ইউনিয়নের নাম", "Union"), "choose": ("নির্বাচন করুন", "Select"), "village": ("গ্রাম / মহল্লার নাম", "Village / locality"),
    "total": ("মোট আবাদযোগ্য জমি (শতক)", "Total cultivable land (shatak)"), "total_h": ("জমির পরিমাণ শতকে পূর্ণসংখ্যায় লিখুন।", "Whole number, in shatak."),
    "aman": ("চলতি মৌসুমে আমন ধান চাষের জমি (শতক)", "Land under Aman this season (shatak)"),
    "cls": ("কৃষকের শ্রেণি", "Farmer class"), "note": ("মন্তব্য (ঐচ্ছিক)", "Remarks (optional)"),
    "captcha": ("নিরাপত্তা প্রশ্ন", "Security question"), "newq": ("নতুন প্রশ্ন", "New question"), "submit": ("আবেদন জমা দিন", "Submit application"),
    "before": ("আবেদনের আগে", "Before applying"),
    "b1": ("জাতীয় পরিচয়পত্র ও সচল মোবাইল নম্বর কাছে রাখুন।", "Keep your NID and an active mobile number ready."),
    "b2": ("ইউনিয়ন, ওয়ার্ড এবং গ্রামের নাম যাচাই করে লিখুন।", "Verify union, ward and village names."),
    "b3": ("আবেদন নম্বরটি সংরক্ষণ করুন। পরে এটি দিয়ে অবস্থা দেখতে পারবেন।", "Save your application number to check status later."),
    "help": ("সহায়তা প্রয়োজন?", "Need help?"), "appno": ("আবেদন নম্বর", "Application no."), "search": ("খুঁজুন", "Search"),
    "notfound": ("কোনো আবেদন পাওয়া যায়নি।", "No application found."), "done": ("আবেদন সফলভাবে জমা হয়েছে", "Application submitted"),
    "print": ("কার্ড প্রিন্ট করুন", "Print card"), "remark": ("মন্তব্য", "Remarks"),
}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(16))
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "procurement.db")
SCHEMA = """CREATE TABLE IF NOT EXISTS applications(
 id INTEGER PRIMARY KEY AUTOINCREMENT, app_no TEXT UNIQUE NOT NULL,
 name TEXT NOT NULL, father TEXT NOT NULL, nid TEXT NOT NULL UNIQUE, mobile TEXT NOT NULL,
 union_name TEXT NOT NULL, village TEXT NOT NULL,
 total_land INTEGER NOT NULL, aman_land INTEGER NOT NULL, farmer_class TEXT NOT NULL,
 remarks TEXT, status TEXT NOT NULL DEFAULT 'pending', admin_note TEXT,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP);"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def _close(_):
    d = g.pop("db", None)
    if d: d.close()

def lang(): return "en" if request.values.get("lang") == "en" else "bn"
def t(k): return UI[k][0 if lang() == "bn" else 1]
def cfg(k): return CONFIG[f"{k}_{lang()}"]
def new_q():
    a, b = random.randint(2, 9), random.randint(2, 9); session["cap"] = a + b; return f"{a} + {b} = ?"
def digits(s): return (s or "").translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")).strip()
def klass(land): return next(c[0] for c in CLASSES if c[1] <= land <= c[2])

LAYOUT = """<!doctype html><html lang="{{L}}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#123d31"><title>{{t('title')}} {{cfg('season')}}</title>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+Bengali:wght@400;600;700&display=swap" rel="stylesheet">
<style>:root{--g:#123d31;--g2:#1d6b4a;--gold:#e8c373;--bg:#f6f5ef}*{box-sizing:border-box}
body{margin:0;font-family:'Noto Sans Bengali',system-ui,sans-serif;background:var(--bg);color:#1c2b24;line-height:1.7}
header{background:var(--g);color:#fff;border-bottom:4px solid var(--gold);padding:10px 16px;display:flex;flex-wrap:wrap;gap:10px;justify-content:space-between;align-items:center}
header a{color:#fff;text-decoration:none}header b{display:block}header small{opacity:.85}
nav a{margin-right:14px;font-size:14px}.lg{border:1px solid #fff8;border-radius:8px;padding:4px 12px}
.hero{background:linear-gradient(rgba(18,61,49,.88),rgba(18,61,49,.78)),#356b3a;color:#fff;padding:44px 18px}
.hero h1{margin:0 0 8px;font-size:34px;line-height:1.3}.hero h1 span{color:var(--gold);display:block}
.btn{display:inline-block;background:var(--gold);color:#222;border:0;padding:12px 22px;border-radius:10px;font:inherit;font-weight:700;cursor:pointer;text-decoration:none}.btn.g{background:var(--g2);color:#fff}
main{max-width:760px;margin:auto;padding:18px}.card{background:#fff;border:1px solid #ddd;border-radius:16px;padding:20px;margin-bottom:18px}.tip{background:#e9f0ec}
fieldset{border:0;padding:0;margin:14px 0}legend{font-weight:700;color:var(--g2);margin-bottom:4px}
label{display:block;font-weight:600;margin-top:10px}small.h{display:block;color:#666;font-weight:400}
input,select,textarea{width:100%;padding:11px;border:1px solid #bbb;border-radius:8px;font:inherit}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:560px){.row{grid-template-columns:1fr}}
.opt{display:flex;gap:8px;align-items:flex-start;font-weight:400;border:1px solid #ccc;border-radius:10px;padding:8px;margin-top:6px}.opt input{width:auto;margin-top:7px}
.err{background:#fde8e8;color:#9b1c1c;padding:10px;border-radius:8px;margin-bottom:8px}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{border-bottom:1px solid #eee;padding:6px;text-align:left}
.tag{padding:2px 10px;border-radius:99px;font-size:13px;background:#eee}.tag.approved{background:#cdeedd}.tag.rejected{background:#f8d0d0}
footer{background:var(--g);color:#fff;text-align:center;padding:22px;margin-top:30px}
@media print{header,footer,.np{display:none}}</style></head><body>
<header><a href="/?lang={{L}}"><b>{{t('title')}}</b><small>{{cfg('place')}} · {{cfg('season')}}</small></a>
<nav>{% for v in ['home','status','card','contact'] %}<a href="/?view={{v}}&lang={{L}}">{{t(v)}}</a>{% endfor %}
{% if session.admin %}<a href="/?view=admin&lang={{L}}">Admin</a><a href="/logout">{{t('logout')}}</a>{% else %}<a href="/?view=login&lang={{L}}">{{t('login')}}</a>{% endif %}
<a class="lg" href="/?view={{view}}&lang={{'en' if L=='bn' else 'bn'}}">{{'English' if L=='bn' else 'বাংলা'}}</a></nav></header>
{{body|safe}}<footer>{{cfg('office')}}</footer></body></html>"""

HOME = """<section class="hero"><h1>{{t('title')}}<span>{{cfg('season')}}</span></h1><p>{{t('intro')}}</p><a class="btn" href="#application">{{t('apply')}}</a></section>
<main><div class="card" id="application"><h2>{{t('form')}}</h2><p>{{t('formhint')}}<br><small>{{t('req')}}</small></p>
{% for e in errors %}<div class="err">{{e}}</div>{% endfor %}
<form method="post" action="/apply?lang={{L}}">
<fieldset><legend>{{t('s_id')}}</legend>
<label>{{t('name')}} *</label><input name="name" required value="{{f.name}}">
<label>{{t('father')}} *</label><input name="father" required value="{{f.father}}">
<label>{{t('nid')}} * <small class="h">{{t('nid_h')}}</small></label><input name="nid" inputmode="numeric" required value="{{f.nid}}">
<label>{{t('mobile')}} * <small class="h">{{t('mobile_h')}}</small></label><input name="mobile" inputmode="tel" required value="{{f.mobile}}"></fieldset>
<fieldset><legend>{{t('s_addr')}}</legend>
<label>{{t('union')}} *</label><select name="union_name" required><option value="">{{t('choose')}}</option>
{% for u in unions %}<option {{'selected' if u==f.union_name}}>{{u}}</option>{% endfor %}</select>
<label>{{t('village')}} *</label><input name="village" required value="{{f.village}}"></fieldset>
<fieldset><legend>{{t('s_land')}}</legend>
<label>{{t('total')}} * <small class="h">{{t('total_h')}}</small></label><input name="total_land" type="number" min="1" step="1" required value="{{f.total_land}}">
<label>{{t('aman')}} *</label><input name="aman_land" type="number" min="1" step="1" required value="{{f.aman_land}}"></fieldset>
<fieldset><legend>{{t('cls')}} *</legend>{% for c in classes %}<label class="opt"><input type="radio" name="farmer_class" value="{{c[0]}}" required {{'checked' if f.farmer_class==c[0]}}>
<span>{{c[3] if L=='bn' else c[4]}} <small class="h">{{c[5]}}</small></span></label>{% endfor %}</fieldset>
<label>{{t('note')}}</label><textarea name="remarks" rows="2">{{f.remarks}}</textarea>
<label>{{t('captcha')}}: <b>{{q}}</b> <a href="/?lang={{L}}" style="font-weight:400">{{t('newq')}}</a></label><input name="captcha" inputmode="numeric" required>
<p><button class="btn g">→ {{t('submit')}}</button></p></form></div>
<div class="card tip"><h3>{{t('before')}}</h3><ol><li>{{t('b1')}}</li><li>{{t('b2')}}</li><li>{{t('b3')}}</li></ol>
<b>{{t('help')}}</b> <a href="/?view=contact&lang={{L}}">{{t('contact')}} ↗</a></div></main>"""

CARD = """<main><div class="card" style="border:2px solid var(--g)"><h2>{{t('title')}} · {{cfg('season')}}</h2><p>{{cfg('office')}}</p><hr>
<h1 style="color:var(--g2);margin:6px 0">{{a.app_no}}</h1>
<p>{{t('name')}}: <b>{{a.name}}</b><br>{{t('father')}}: {{a.father}}<br>{{t('nid')}}: {{a.nid}}<br>{{t('mobile')}}: {{a.mobile}}<br>
{{a.village}}, {{a.union_name}}<br>{{t('total')}}: {{a.total_land}} · {{t('aman')}}: {{a.aman_land}}<br>{{t('cls')}}: {{cname}}<br>
<span class="tag {{a.status}}">{{sname}}</span> {% if a.admin_note %}— {{a.admin_note}}{% endif %}</p>
<button class="btn np" onclick="print()">{{t('print')}}</button></div></main>"""

LOOKUP = """<main><div class="card"><h2>{{t(view)}}</h2><form><input type="hidden" name="view" value="{{view}}"><input type="hidden" name="lang" value="{{L}}">
<label>{{t('appno')}}</label><input name="app_no" value="{{q}}" placeholder="{{prefix}}-XXXXXX" required>
{% if view=='card' %}<label>{{t('mobile')}}</label><input name="mobile" inputmode="tel" required>{% endif %}
<p><button class="btn g">{{t('search')}}</button></p></form>
{% if q and not a %}<div class="err">{{t('notfound')}}</div>{% endif %}
{% if a and view=='status' %}<p><b>{{a.name}}</b> — {{a.village}}, {{a.union_name}}<br><span class="tag {{a.status}}">{{sname}}</span>
{% if a.admin_note %}<br>{{t('remark')}}: {{a.admin_note}}{% endif %}</p>{% endif %}</div></main>"""

LOGIN = """<main><div class="card"><h2>{{t('login')}}</h2>{% if err %}<div class="err">Invalid login</div>{% endif %}
<form method="post" action="/login"><label>Username</label><input name="u" required><label>Password</label><input name="p" type="password" required>
<p><button class="btn g">{{t('login')}}</button></p></form></div></main>"""

ADMIN = """<main><div class="card"><h2>Applications ({{rows|length}})</h2>
<p>{% for s,n in counts.items() %}<span class="tag {{s}}">{{S[s][0]}}: {{n}}</span> {% endfor %} <a href="/admin.csv">CSV ⬇</a></p>
<div style="overflow-x:auto"><table><tr><th>No.</th><th>Name</th><th>Union/Village</th><th>Mobile</th><th>Aman (shatak)</th><th>Status</th></tr>
{% for r in rows %}<tr><td>{{r.app_no}}</td><td>{{r.name}}</td><td>{{r.union_name}}/{{r.village}}</td><td>{{r.mobile}}</td><td>{{r.aman_land}}</td>
<td><form method="post" action="/admin/{{r.id}}" style="display:flex;gap:4px;min-width:260px"><select name="status">{% for k,v in S.items() %}<option value="{{k}}" {{'selected' if k==r.status}}>{{v[0]}}</option>{% endfor %}</select>
<input name="admin_note" placeholder="note" value="{{r.admin_note or ''}}"><button class="btn">✓</button></form></td></tr>{% endfor %}</table></div></div></main>"""

def render(tpl, view="home", **kw):
    ctx = dict(L=lang(), t=t, cfg=cfg, view=view, session=session, S=STATUS, prefix=CONFIG["prefix"], classes=CLASSES, unions=CONFIG["unions"])
    ctx.update(kw)
    return render_template_string(LAYOUT, body=render_template_string(tpl, **ctx), **{k: ctx[k] for k in ("L", "t", "cfg", "view", "session")})

def admin_only(f):
    @wraps(f)
    def w(*a, **k):
        return f(*a, **k) if session.get("admin") else redirect("/?view=login")
    return w

EMPTY = dict(name="", father="", nid="", mobile="", union_name="", village="", total_land="", aman_land="", farmer_class="", remarks="")

@app.get("/")
def index():
    view = request.args.get("view", "home")
    if view == "home": return render(HOME, f=EMPTY, errors=[], q=new_q())
    if view in ("status", "card"):
        q = request.args.get("app_no", "").strip().upper(); a = None
        if q:
            a = db().execute("SELECT * FROM applications WHERE app_no=?", (q,)).fetchone()
            if a and view == "card" and digits(request.args.get("mobile")) != a["mobile"]: a = None
        if a and view == "card":
            c = next(c for c in CLASSES if c[0] == a["farmer_class"])
            return render(CARD, view, a=a, cname=c[3] if lang() == "bn" else c[4], sname=STATUS[a["status"]][0 if lang() == "bn" else 1])
        return render(LOOKUP, view, q=q, a=a, sname=STATUS[a["status"]][0 if lang() == "bn" else 1] if a else "")
    if view == "contact": return render('<main><div class="card"><h2>{{t("contact")}}</h2><p>{{cfg("contact")}}</p></div></main>', view)
    if view == "login": return render(LOGIN, view, err=request.args.get("err"))
    if view == "admin":
        if not session.get("admin"): return redirect("/?view=login")
        rows = db().execute("SELECT * FROM applications ORDER BY id DESC").fetchall()
        counts = {s: sum(r["status"] == s for r in rows) for s in STATUS}
        return render(ADMIN, view, rows=rows, counts=counts)
    return redirect("/")

@app.post("/apply")
def apply():
    f = {k: request.form.get(k, "").strip() for k in EMPTY}; f["captcha"] = digits(request.form.get("captcha"))
    f["nid"], f["mobile"] = digits(f["nid"]), digits(f["mobile"]); E = []
    if f["captcha"] != str(session.pop("cap", "x")): E.append("নিরাপত্তা প্রশ্নের উত্তর ভুল।" if lang() == "bn" else "Wrong security answer.")
    if not f["name"] or not f["father"] or not f["village"] or f["union_name"] not in CONFIG["unions"]: E.append("সব তারকা চিহ্নিত ঘর পূরণ করুন।" if lang() == "bn" else "Fill all required fields.")
    if not re.fullmatch(r"\d{10}|\d{13}|\d{17}", f["nid"]): E.append("জাতীয় পরিচয়পত্র নম্বর সঠিক নয়।" if lang() == "bn" else "Invalid NID.")
    if not re.fullmatch(r"01[3-9]\d{8}", f["mobile"]): E.append("মোবাইল নম্বর সঠিক নয়।" if lang() == "bn" else "Invalid mobile.")
    try:
        tl, al = int(digits(f["total_land"])), int(digits(f["aman_land"])); assert tl > 0 and 0 < al <= tl
    except Exception: E.append("জমির পরিমাণ সঠিক নয় (আমনের জমি মোটের বেশি হতে পারবে না)।" if lang() == "bn" else "Invalid land (Aman land cannot exceed total).")
    else:
        if f["farmer_class"] != klass(tl): E.append("জমির পরিমাণ অনুযায়ী কৃষকের শ্রেণি মিলছে না।" if lang() == "bn" else "Farmer class doesn't match land size.")
    if not E and db().execute("SELECT 1 FROM applications WHERE nid=?", (f["nid"],)).fetchone():
        E.append("এই পরিচয়পত্র নম্বর দিয়ে ইতিমধ্যে আবেদন করা হয়েছে।" if lang() == "bn" else "This NID has already applied.")
    if E: return render(HOME, f=f, errors=E, q=new_q()), 400
    for _ in range(5):
        no = f"{CONFIG['prefix']}-{secrets.randbelow(900000) + 100000}"
        try:
            db().execute("INSERT INTO applications(app_no,name,father,nid,mobile,union_name,village,total_land,aman_land,farmer_class,remarks) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (no, f["name"], f["father"], f["nid"], f["mobile"], f["union_name"], f["village"], tl, al, f["farmer_class"], f["remarks"]))
            db().commit(); break
        except sqlite3.IntegrityError: db().rollback()
    return redirect(f"/?view=card&app_no={no}&mobile={f['mobile']}&lang={lang()}")

@app.post("/login")
def login():
    if request.form["u"] == os.environ.get("ADMIN_USER", "admin") and request.form["p"] == os.environ.get("ADMIN_PASS", "admin123"):
        session["admin"] = True; return redirect("/?view=admin")
    return redirect("/?view=login&err=1")

@app.get("/logout")
def logout(): session.clear(); return redirect("/")

@app.post("/admin/<int:i>")
@admin_only
def set_status(i):
    s = request.form["status"]
    if s in STATUS:
        db().execute("UPDATE applications SET status=?, admin_note=? WHERE id=?", (s, request.form.get("admin_note", "").strip(), i)); db().commit()
    return redirect("/?view=admin")

@app.get("/admin.csv")
@admin_only
def export():
    rows = db().execute("SELECT * FROM applications").fetchall(); o = io.StringIO(); w = csv.writer(o)
    if rows: w.writerow(rows[0].keys()); w.writerows([tuple(r) for r in rows])
    return Response("\ufeff" + o.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=applications.csv"})

with sqlite3.connect(DB) as _c: _c.executescript(SCHEMA)
if __name__ == "__main__":
    app.run(debug=True)
