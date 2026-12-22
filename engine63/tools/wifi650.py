"""Optional, paired local HTTPS transport for the existing phone command allowlist."""
import json, os, secrets, socket, ssl, threading, time, sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from . import phone_remote as phone

ROOT=Path(os.environ["LOCALAPPDATA"])/"JarvisFusion"/"wifi650"

def connect():
    db=sqlite3.connect(ROOT/"devices.db",timeout=2)
    db.execute("CREATE TABLE IF NOT EXISTS devices (key TEXT PRIMARY KEY, expires INTEGER, label TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS pairing (pin TEXT, expires INTEGER, tries INTEGER)")
    return db

def issue():
    code=str(secrets.randbelow(90000000)+10000000)
    with closing(connect()) as db,db:
        db.execute("DELETE FROM pairing")
        db.execute("INSERT INTO pairing VALUES (?,?,5)",(phone.digest(code),time.time()+120))
    return code

def redeem(code):
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        record=db.execute("SELECT pin FROM pairing WHERE tries>0 AND expires>?",(time.time(),)).fetchone()
        if not record:
            return
        if not secrets.compare_digest(record[0],phone.digest(str(code))):
            db.execute("UPDATE pairing SET tries=tries-1")
            return
        db.execute("DELETE FROM pairing")
        token=secrets.token_urlsafe(32)
        db.execute("INSERT INTO devices VALUES (?,?,?)",(phone.digest(token),time.time()+2592000,
                   time.strftime("Android %d %b %H:%M")+" "+secrets.token_hex(2)))
        return token

def authorized(token):
    with closing(connect()) as db:
        return bool(db.execute("SELECT 1 FROM devices WHERE key=? AND expires>?",
                    (phone.digest(token),time.time())).fetchone())

class Handler(phone.Handler):
    def setup(self):
        self.request.settimeout(5)
        self.request=self.server.context.wrap_socket(self.request,server_side=True)
        super().setup()

    def finish(self):
        try:
            super().finish()
        finally:
            self.request.close()

    def send_header(self,name,value):
        if name=="Set-Cookie":
            value+="; Secure"
        super().send_header(name,value)

    def do_GET(self):
        if self.headers.get("Host")!=self.server.host:
            return self.send(403)
        assets={"/":("phone.html","text/html; charset=utf-8"),"/app.js":("phone.js","text/javascript; charset=utf-8"),
                "/mark.svg":("phone.svg","image/svg+xml")}
        if self.path not in assets:
            return self.send(404)
        name,mime=assets[self.path]
        self.send(200,(phone.ROOT/name).read_bytes(),mime)

    def do_POST(self):
        if (self.path!="/control" or self.headers.get("Host")!=self.server.host or
            self.headers.get("Origin")!="https://"+self.server.host or self.headers.get("Content-Type")!="application/json"):
            length=self.headers.get("Content-Length","0")
            if length.isascii() and length.isdecimal() and len(length)<=3 and int(length)<=512:
                self.rfile.read(int(length))
            return self.send(403)
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=512:
                return self.send(400)
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                return self.send(400)
            if data.get("action")=="pair":
                token=redeem(data.get("value"))
                if token:
                    return self.send(200,dict(message="Paired for 30 days"),cookie=token)
                return self.send(401)
            cookie=phone.SimpleCookie(self.headers.get("Cookie","")).get("jarvis_phone")
            if not cookie or not authorized(cookie.value):
                return self.send(401)
            if not phone.LOCK.acquire(False):
                return self.send(409)
            try:
                result=self.server.execute(data)
            finally:
                phone.LOCK.release()
            return self.send(200,result)
        except (ValueError,TypeError):
            self.send(400)
        except Exception:
            self.send(503)

class Server(phone.http.server.ThreadingHTTPServer):
    request_queue_size=8
    slots=threading.BoundedSemaphore(8)
    def process_request(self,request,address):
        if not self.slots.acquire(False):
            return self.shutdown_request(request)
        super().process_request(request,address)
    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()
    def handle_error(self,*args):
        pass

def server(address,port,execute):
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(ROOT/"server.crt",ROOT/"server.key")
    service=Server((address,port),Handler)
    service.host="%s:%s"%service.server_address
    service.context=context
    service.execute=execute
    service.timeout=1
    return service

def worker(halt,execute):
    enabled=ROOT/"enabled"
    while not halt.is_set():
        if enabled.exists():
            try:
                uri=urlsplit((ROOT/"endpoint.txt").read_text().strip())
                with server(uri.hostname,uri.port,execute) as service:
                    while enabled.exists() and not halt.is_set():
                        service.handle_request()
            except (OSError,ValueError):
                pass
        halt.wait(4)

def manage():
    import tkinter as tk
    import qrcode
    from PIL import ImageTk
    root=tk.Tk()
    root.title("JARVIS Mobile  •  Wi-Fi")
    label=tk.Label(root,text="Approve a phone on your private Wi-Fi",font=("Segoe UI",14))
    label.pack(padx=30,pady=10)
    qr=tk.Label(root)
    qr.pack()
    devices=tk.Listbox(root,width=45,height=5)
    flag=ROOT/"enabled"
    def refresh():
        devices.delete(0,tk.END)
        with closing(connect()) as db:
            for row in db.execute("SELECT label FROM devices WHERE expires>?",(time.time(),)):
                devices.insert(tk.END,row[0])
        root.after(3000,refresh)
    def approve():
        flag.touch()
        code=issue()
        image=qrcode.make("jarvisfusion650://pair/"+code,box_size=6).get_image()
        qr.image=ImageTk.PhotoImage(image)
        qr.configure(image=qr.image)
        label.configure(text="Open JARVIS Mobile and enter "+code+" within 2 minutes")
    def revoke():
        if devices.curselection():
            with closing(connect()) as db,db:
                db.execute("DELETE FROM devices WHERE label=?",(devices.get(devices.curselection()[0]),))
    def disable():
        flag.unlink(missing_ok=True)
        with closing(connect()) as db,db:
            db.execute("DELETE FROM pairing")
            db.execute("DELETE FROM devices")
        qr.configure(image="")
        label.configure(text="Wi-Fi disabled and all phones revoked")
    tk.Button(root,text="Enable Wi-Fi and approve one phone",command=approve).pack(pady=8)
    devices.pack()
    tk.Button(root,text="Revoke selected phone",command=revoke).pack(pady=6)
    tk.Button(root,text="Disable Wi-Fi and revoke all",command=disable).pack(pady=6)
    refresh()
    root.mainloop()

