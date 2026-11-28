import csv
import io
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import db
import footprints
import summary_ai
import export_report
import portable
import personal

STATIC = Path(__file__).parent / "web"
FILES = {"/":"atlas.html","/classic":"index.html","/icon.png":"icon.png"}
for asset in ("app.js","app.css","atlas.js","atlas.css","field.js","report.js","personal.js","view.css","heading.woff2","instrument.woff2","plex.woff2","grain.png"):
    FILES["/"+asset]=asset
PATH_RE = re.compile(r"/api/jobs/([a-f0-9]{16})(?:/(events|stop|resume|report|review|evidence|videos|sources|contacts|mail|official|ai|graph\.json|report\.(?:md|html)|export\.json|export\.csv))?$")

class Handler(BaseHTTPRequestHandler):
    server_version = "FootprintPanel"

    def send_bytes(self, data, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type",content_type)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(data)

    def json(self, data, status=200):
        self.send_bytes(json.dumps(data,ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def handle_request(self):
        host = self.headers.get("Host","")
        if urlsplit("//"+host).hostname not in {"127.0.0.1","localhost","::1"}:
            self.json({"error":"请使用本机地址打开面板"},403)
            return
        parts=urlsplit(self.path)
        path=parts.path
        q={k:v[0] for k,v in parse_qs(parts.query,max_num_fields=12).items()}
        match=PATH_RE.fullmatch(path)
        if self.command=="POST":
            if self.headers.get_content_type()!="application/json" or self.headers.get("X-Panel-Request")!="1":
                return self.json({"error":"请从本机面板提交"},403)
            origin=self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != host:
                return self.json({"error":"请求来源无效"},403)
            length=int(self.headers.get("Content-Length","0"))
            size=(personal.MAIL_LIMIT+2)//3*4+512 if match and match[2]=="mail" else 8192
            if not 0<length<=size:
                return self.json({"error":"请求大小无效"},400)
            body=json.loads(self.rfile.read(length))
            if not isinstance(body,dict):
                raise ValueError("任务格式无效")
            if path=="/api/jobs":
                job=db.new_job(body)
                if body.get("owner") or body.get("contacts"):
                    footprints.refresh(job)
                return self.json({"id":job},201)
            if match and match[2]=="review":
                url=footprints.review(match[1],body.get("url",""),body.get("state",""))
                if body.get("state")=="owned":
                    footprints.refresh(match[1])
                return self.json({"ok":True,"url":url})
            if match and match[2]=="evidence":
                footprints.manual(match[1],body)
                return self.json({"ok":True},201)
            if match and match[2]=="contacts":
                personal.update(match[1],body)
                if body.get("contacts"):
                    footprints.refresh(match[1],force=True)
                return self.json({"ok":True})
            if match and match[2]=="videos":
                return self.json(footprints.video_links(match[1],body))
            if match and match[2] in ("mail","official"):
                db.job_info(match[1])
                receipt=personal.import_mail(match[1],body) if match[2]=="mail" else personal.official_receipt(match[1],body)
                return self.json(receipt)
            if match and match[2]=="sources":
                launched=footprints.refresh(match[1],force=True)
                return self.json({"collecting":True,"new":launched},202)
            if match and match[2]=="ai":
                return self.json(summary_ai.summarize(match[1]))
            if match and match[2]=="stop":
                engine=body.get("engine")
                if engine is not None and engine not in db.ENGINES:
                    raise ValueError("未知工具")
                db.job_info(match[1])
                db.stop(match[1],engine)
                return self.json({"ok":True})
            if match and match[2]=="resume":
                db.job_info(match[1])
                return self.json({"resumed":db.queue_resume(match[1],body.get("engine"))})
        elif self.command=="GET":
            if path in FILES:
                filename=FILES[path]
                mime=mimetypes.guess_type(filename)[0] or "application/octet-stream"
                return self.send_bytes((STATIC/filename).read_bytes(), mime+("; charset=utf-8" if mime.startswith("text/") or mime.endswith("javascript") else ""))
            if path=="/api/health":
                return self.json({"ok":True,"agents":db.agents(),"ai":summary_ai.state()})
            if path=="/api/jobs":
                return self.json({"jobs":db.history(float(q["before"]) if "before" in q else None)})
            if match:
                info=db.job_info(match[1])
                if not match[2]:
                    return self.json({"job":info,"agents":db.agents(),"activity":db.activity(match[1])})
                if match[2]=="events":
                    return self.json(db.event_page(match[1],q.get("engine",""),q.get("status",""),
                                                  q.get("q",""),int(q["before"]) if "before" in q else None,
                                                  min(250,max(1,int(q.get("limit",45))))))
                if match[2] in ("report","report.md","report.html","graph.json"):
                    report=footprints.report(match[1],info)
                    if match[2]=="report":
                        return self.json(report)
                    if match[2]=="graph.json":
                        return self.json(export_report.graph(report))
                    if match[2]=="report.html":
                        return self.send_bytes(portable.html(report,info).encode(),"text/html; charset=utf-8")
                    return self.send_bytes(export_report.markdown(report).encode(),"text/markdown; charset=utf-8")
                if match[2].startswith("export."):
                    return self.export(info,match[2].split(".")[1])
        self.json({"error":"找不到所请求的页面或任务"},404)

    def export(self,info,fmt):
        self.send_response(200)
        self.send_header("Content-Type", ("application/json" if fmt=="json" else "text/csv")+"; charset=utf-8")
        self.send_header("Content-Disposition",f'attachment; filename="footprint-{info["id"]}.{fmt}"')
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        # HTTP/1.0 closes after the last streamed row. Cursor pins a consistent event snapshot.
        with db.connect() as con:
            con.execute("BEGIN")
            info=db.job_snapshot(con,info["id"])
            cursor=con.execute("SELECT * FROM events WHERE job=? ORDER BY id",(info["id"],))
            if fmt=="json":
                self.wfile.write(b'{"job":'+json.dumps(info,ensure_ascii=False).encode()+b',"events":[')
                first=True
                for row in cursor:
                    data=json.dumps(dict(row),ensure_ascii=False).encode()
                    self.wfile.write(data if first else b","+data)
                    first=False
                self.wfile.write(b"]}")
            else:
                fields=[v[0] for v in cursor.description]
                buf=io.StringIO()
                writer=csv.writer(buf)
                self.wfile.write(b"\xef\xbb\xbf")
                writer.writerow(fields)
                for row in cursor:
                    writer.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v) for v in row])
                    if buf.tell()>16384:
                        self.wfile.write(buf.getvalue().encode())
                        buf.seek(0)
                        buf.truncate()
                self.wfile.write(buf.getvalue().encode())

    def do_GET(self):
        try:
            self.handle_request()
        except (BrokenPipeError,ConnectionResetError):
            return
        except (ValueError,UnicodeError) as exc:
            self.json({"error":str(exc)},400)
        except KeyError:
            self.json({"error":"找不到这项任务"},404)
        except Exception as exc:
            print(f"API {type(exc).__name__}",flush=True)
            self.json({"error":"无法读取任务数据，请检查面板容器日志"},500)
    do_POST=do_GET

    def log_message(self,template,*args):
        # Polling and personally identifying inputs do not belong in access logs.
        pass

if __name__=="__main__":
    db.init()
    with db.connect() as con:
        unfinished=[r[0] for r in con.execute("SELECT DISTINCT job FROM sources WHERE message LIKE '正在读取%'")]
    for job in unfinished:
        footprints.refresh(job)
    print("Monitoring panel listening on port 8787",flush=True)
    ThreadingHTTPServer(("0.0.0.0",8787),Handler).serve_forever()
