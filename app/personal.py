"""Private, typed identifiers and account receipts. Public API projections contain masked values."""
import base64
import hashlib
import re
import time
import unicodedata
from datetime import date
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

import db

LABELS = {"phone": "手机号", "qq": "QQ 号", "email": "邮箱"}
RECEIPTS = {"official":"官方回执摘录", "registered":"注册成功邮件", "activation":"激活邀请"}
MIIT = "https://zjca.miit.gov.cn/ztzl/ffzldxwlzp/art/2026/art_95546dc074684a46a263ec827938f924.html"
MAIL_LIMIT = 1024 * 1024
EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_\x60{|}~-]{1,64}@[a-z0-9](?:[a-z0-9.-]{0,180}[a-z0-9])?\.[a-z]{2,63}", re.I | re.ASCII)
ALERT = re.compile(r"验证码|动态口令|登录提醒|密码重置|重置密码|重设密码|找回密码|verification code|one.time (?:pass|code)|security code|password reset|reset your password|sign.in (?:attempt|alert)|new login", re.I)
MARKETING = re.compile(r"优惠券|促销|订阅通讯|欢迎订阅|newsletter|special offer|subscribe to our|welcome to (?:our|the) newsletter", re.I)
REGISTERED = re.compile(r"注册(?:已)?成功|开户成功|账号已(?:成功)?(?:创建|开通|激活)|账户已(?:成功)?(?:创建|开通|激活)|感谢(?:您|你)?(?:成功)?注册|account (?:has been |was |is )?(?:successfully )?(?:created|activated)|thanks? (?:you )?for (?:signing up|registering)|registration (?:is )?(?:complete|successful)", re.I)
ACTIVATE = re.compile(r"激活(?:您的?|你的?)?(?:账户|帐号|账号)|(?:确认|验证)(?:您的?|你的?)?(?:电子)?邮箱|confirm your (?:email|account)|verify your email|activate your account|complete your registration", re.I)

def normalize(kind, value):
    if not isinstance(kind,str) or kind not in LABELS or not isinstance(value, str) or len(value) > 255:
        raise ValueError("请检查联系方式类型和格式")
    value = unicodedata.normalize("NFKC", value).strip()
    if kind == "phone":
        value = re.sub(r"[\s()\-]", "", value)
        value = re.sub(r"^(?:\+86|0086)", "", value)
        ok = re.fullmatch(r"1[3-9][0-9]{9}", value)
    elif kind == "qq":
        ok = re.fullmatch(r"[1-9][0-9]{4,11}", value)
    else:
        value = value.lower()
        ok = EMAIL.fullmatch(value) and ".." not in value
    if not ok:
        raise ValueError(LABELS[kind] + "格式不正确")
    return value

def normalize_inputs(body):
    raw = body.get("contacts", [])
    if not isinstance(raw, list) or len(raw) > 12:
        raise ValueError("一次最多添加 12 条联系方式")
    result = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("联系方式格式无效")
        kind = item.get("kind")
        value = normalize(kind, item.get("value"))
        if kind == "qq" and item.get("derive_email") is True:
            result.setdefault(("email", value+"@qq.com"), "derived")
        result[kind, value] = "provided"
    return [(k, v, origin) for (k, v), origin in result.items()]

def store_contacts(con, job, rows):
    con.executemany("""INSERT INTO contacts VALUES(?,?,?,?)
        ON CONFLICT(job,kind,value) DO UPDATE SET origin='provided' WHERE excluded.origin='provided'""",
        [(job, k, v, origin) for k, v, origin in rows])
    if con.execute("SELECT count(*) FROM contacts WHERE job=?", (job,)).fetchone()[0] > 24:
        raise ValueError("每个任务最多保留 24 条联系方式")

def mask(kind, value):
    if kind == "phone":
        return value[:3] + "••••" + value[-4:]
    if kind == "email":
        local, domain = value.split("@", 1)
        return (local[:2] if len(local) > 3 else local[:1]) + "•••@" + domain
    return value[:2] + "••••" + value[-2:]

def private_rows(job):
    with db.connect() as con:
        return [dict(r) for r in con.execute("SELECT rowid AS id,* FROM contacts WHERE job=? ORDER BY rowid", (job,))]

def public_handle(value, private_values=()):
    return (db.valid_handle(value) and value not in private_values and
            not re.fullmatch(r"(?:\+86|0086)?1[3-9][0-9]{9}",value))

def update(job, body):
    db.job_info(job)
    rows = normalize_inputs(body)
    removed = body.get("remove")
    if not rows and type(removed) is not int:
        raise ValueError("请提供至少一条联系方式")
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if type(removed) is int:
            if not con.execute("DELETE FROM contacts WHERE job=? AND rowid=?", (job, removed)).rowcount:
                raise ValueError("没有找到该条线索")
        store_contacts(con, job, rows)

def record_check(job, contact, anchor, source, state, detail):
    with db.connect() as con:
        # The user may remove an identifier while a source is being examined.
        con.execute("""INSERT OR REPLACE INTO contact_checks
            SELECT job,kind,value,?,?,?,?,? FROM contacts WHERE job=? AND kind=? AND value=?""",
            (anchor, source, state, detail, time.time(), job, contact["kind"], contact["value"]))

def projection(con, job, reviews):
    contacts = []
    mail = []
    for row in con.execute("SELECT rowid AS id,kind,value,origin FROM contacts WHERE job=? ORDER BY rowid", (job,)):
        k, v = row["kind"], row["value"]
        checks = [dict(c) for c in con.execute("""SELECT source,state,detail,at,anchor FROM contact_checks
                  WHERE job=? AND kind=? AND value=? ORDER BY (state='matched') DESC,source""", (job,k,v))
                  if not c["anchor"] or reviews.get(c["anchor"],{}).get("state") == "owned"]
        contacts.append({"id":row["id"], "kind":k, "label":LABELS[k], "masked":mask(k,v),
                         "origin":row["origin"], "checks":checks})
        for rec in con.execute("""SELECT fingerprint,service,category,occurred,detail FROM registrations
                 WHERE job=? AND kind=? AND value=? ORDER BY occurred DESC,service""", (job,k,v)):
            mail.append({**dict(rec), "contact":row["id"], "recipient":mask(k,v)})
    return {"contacts":contacts, "registrations":sorted(mail,key=lambda x:x["occurred"],reverse=True), "official":MIIT}

def scrub(text, rows=()):
    """Mask public excerpts locally before persistence, display or model use."""
    s = str(text or "")
    for r in sorted(rows, key=lambda row:len(row["value"]), reverse=True):
        s = re.sub(re.escape(r["value"]), mask(r["kind"],r["value"]), s, flags=re.I)
    s = EMAIL.sub(lambda m:mask("email",m[0]),s)
    s = re.sub(r"(?<![0-9])(?:\+86[- ]?)?(1[3-9][0-9])[- ]?[0-9]{4}[- ]?([0-9]{4})(?![0-9])",r"\1••••\2",s)
    return re.sub(r"(?i)(QQ(?:号|号码)?\s*[:：]?\s*)([1-9][0-9]{4,11})(?![0-9])",
                  lambda m:m[1]+mask("qq",m[2]),s)

class MailText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0
    def handle_starttag(self, tag, attrs):
        if tag in {"script","style","head"}:
            self.hidden += 1
    def handle_endtag(self, tag):
        if tag in {"script","style","head"}:
            self.hidden = max(0, self.hidden-1)
    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)

def mail_body(msg):
    part = msg.get_body(preferencelist=("plain","html"))
    if not part:
        return ""
    try:
        raw = part.get_content()
    except (LookupError,UnicodeError,ValueError):
        return ""
    if not isinstance(raw,str):
        return ""
    raw = raw[:32000]
    if part.get_content_type()=="text/html":
        parser = MailText()
        parser.feed(raw)
        raw = " ".join(parser.parts)
    return re.sub(r"\s+"," ",raw)[:12000]

def import_mail(job, body):
    encoded = body.get("eml")
    if not isinstance(encoded,str) or len(encoded) > (MAIL_LIMIT+2)//3*4:
        raise ValueError("每封 EML 文件需小于或等于 1 MiB")
    try:
        raw = base64.b64decode(encoded,validate=True)
    except ValueError:
        raise ValueError("邮件编码无效") from None
    if not raw or len(raw)>MAIL_LIMIT:
        raise ValueError("邮件文件大小无效")
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    recipients = msg.get_all("Delivered-To",[]) + msg.get_all("X-Original-To",[])
    if not recipients:
        recipients = msg.get_all("To",[])
    target = {addr.casefold() for _,addr in getaddresses([str(x) for x in recipients])}
    rows = [c for c in private_rows(job) if c["kind"]=="email" and c["value"] in target]
    if not rows:
        return {"saved":0, "message":"收件地址与本任务邮箱不一致，已跳过"}
    senders = getaddresses([str(x) for x in msg.get_all("From",[])])
    if len(senders)!=1 or not EMAIL.fullmatch(senders[0][1]):
        return {"saved":0, "message":"无法核对发件域名，已跳过"}
    domain = senders[0][1].lower().split("@")[-1]
    subject = str(msg.get("Subject",""))[:1200]
    content = mail_body(msg)
    forwarded=re.match(r"^\s*(?:re|fw|fwd|回复|答复|转发)\s*[:：]",subject,re.I)
    if forwarded or ALERT.search(subject) or MARKETING.search(subject) or msg.get("List-Unsubscribe") and not REGISTERED.search(subject):
        category = None
    elif REGISTERED.search(subject) or REGISTERED.search(content) and not ALERT.search(content):
        category = "registered"
    elif ACTIVATE.search(subject) or ACTIVATE.search(content) and not ALERT.search(content):
        category = "activation"
    else:
        category = None
    if not category:
        return {"saved":0, "message":"未见明确注册或激活用语，已跳过"}
    occurred = ""
    try:
        occurred = parsedate_to_datetime(str(msg["Date"])).date().isoformat()
    except (TypeError,ValueError,OverflowError):
        pass
    identity = str(msg.get("Message-ID","")).strip()
    fingerprint = hashlib.sha256((domain+"\n"+identity).encode() if identity else raw).hexdigest()
    detail = "本人导入的邮件含注册成功用语，收件地址匹配" if category=="registered" else "本人导入的邮件邀请激活或验证邮箱，完成情况待核"
    saved = 0
    with db.connect() as con:
        for row in rows:
            saved += con.execute("""INSERT OR IGNORE INTO registrations
                SELECT job,kind,value,?,?,?,?,? FROM contacts WHERE job=? AND kind='email' AND value=?""",
                (fingerprint,domain,category,occurred,detail,job,row["value"])).rowcount
    return {"saved":saved,"category":category,"message":"已保存邮件凭据" if saved else "此邮件已导入或收件线索已移除"}

def official_receipt(job, body):
    service = body.get("service")
    count = body.get("count")
    contact = body.get("contact")
    when = body.get("date")
    if not isinstance(service,str) or not re.fullmatch(r"[\w· .-]{2,55}", service.strip()) or len(re.findall(r"\d",service))>4:
        raise ValueError("请填写回执中的平台名")
    if type(count) is not int or not 0<=count<=999 or type(contact) is not int:
        raise ValueError("请选择手机号并填写回执中的账号数量")
    try:
        when = date.fromisoformat(when).isoformat()
    except (TypeError,ValueError):
        raise ValueError("请填写回执日期") from None
    service = service.strip()
    digest = hashlib.sha256(("official\n"+service+"\n"+when).encode()).hexdigest()
    with db.connect() as con:
        changed = con.execute("""INSERT OR REPLACE INTO registrations SELECT job,kind,value,?,?,?,?,?
                   FROM contacts WHERE job=? AND kind='phone' AND rowid=?""",
                   (digest,service,"official",when,f"本人抄录官方查询回执，当日关联 {count} 个账号",job,contact)).rowcount
    if not changed:
        raise ValueError("请选择本任务的手机号")
    return {"saved":changed,"message":"已保存官方回执摘录"}
