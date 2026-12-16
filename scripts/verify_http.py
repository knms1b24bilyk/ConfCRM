"""End-to-end loopback smoke test. Uses a fresh temporary SQLite database."""
import csv
import http.cookiejar
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]

def run():
    with tempfile.TemporaryDirectory(prefix="confcrm-http-") as temp:
        env = {k:v for k,v in os.environ.items() if not k.startswith("CRM_")}
        token = secrets.token_urlsafe(24)
        env.update(CRM_SQLITE_PATH=str(Path(temp)/"smoke.sqlite3"), CRM_DEMO_PASSWORD=token)
        def command(*args):
            return [sys.executable, str(ROOT/"manage.py"), *args]
        for args in (("migrate","--noinput","--verbosity","0"),("demo",)):
            subprocess.run(command(*args),env=env,cwd=ROOT,check=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        host=f"http://127.0.0.1:{port}"
        def client():
            return build_opener(ProxyHandler({}),HTTPCookieProcessor(http.cookiejar.CookieJar()))
        guest,org,desk=client(),client(),client()
        def req(c,path, data=None, form=None):
            if data is not None:
                markup=req(c,form or path)[1]
                csrf=re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"',markup)[1]
                data=urlencode({**data,"csrfmiddlewaretoken":csrf}).encode()
            try:
                with c.open(host+path,data=data,timeout=3) as reponse:
                    return reponse.status,reponse.read().decode("utf-8-sig"),reponse.url.removeprefix(host)
            except HTTPError as e:
                return e.code,e.read().decode("utf-8-sig"),path
        with open(Path(temp)/"server.log","w",encoding="utf-8") as log:
            server=subprocess.Popen(command("runserver",f"127.0.0.1:{port}","--noreload"),cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(40):
                    try:
                        if req(guest,"/")[0]==200:
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("The local Django server did not start.")
                ws="/workspace/1/"
                ev="/events/1/"
                assert req(guest,"/static/events/main.css")[0]==200
                assert req(guest,ev)[0]==200
                data={"name":"Ївга Перевірка","email":"test@example.test","kind":"guest"}
                for _ in range(2):
                    assert req(guest,ev+"apply/",data)[2]==ev
                def login(c,name):
                    assert req(c,"/login/",{"username":name,"password":token})[2]=="/workspace/"
                login(org,"organizer")
                filtered=req(org,ws+"?"+urlencode({"q":"ЇВГА","status":"pending"}))[1]
                route=re.search(r'href="(/workspace/1/registrations/\d+/)">Ївга Перевірка',filtered)[1]
                assert "Статус змінено." in req(org,route,{"action":"status","status":"confirmed"})[1]
                assert "Лише для організатора" in req(org,route,{"action":"note","channel":"Email","note":"Лише для організатора"})[1]
                assert req(org,ws+"edit/")[0]==200
                assert "Команда конференції" in req(org,ws+"team/")[1]
                login(desk,"desk")
                assert req(desk,ws+"team/")[0]==403
                assert req(desk,ws+"export/")[0]==403
                assert "Лише для організатора" not in req(desk,route)[1]
                for expected in ["Присутність відмічено.","Присутність уже відмічено."]:
                    assert expected in req(desk,route,{"action":"checkin"})[1]
                rows=list(csv.reader(req(org,ws+"export/")[1].splitlines(),delimiter=";"))
                assert rows[1]==["5","4","2","50.0"],rows
                assert "Дані в дослідницьких проєктах" in req(guest,ev)[1]
                assert "/events/1/" in req(guest,"/")[1]
                print("PASS: local launch, HTTP routes, static CSS, two logins, form/CSRF, Unicode search, role boundaries, check-in, public program and CSV.")
                print("CSV: registrations=5, confirmed=4, attended=2, attendance=50.0%.")
            finally:
                server.terminate()
                server.wait(timeout=10)

if __name__=="__main__":
    run()
