"""Run: python3 server.py --port 8765. Local educational simulation only."""
import argparse
import json
import os
import secrets
import sqlite3
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from engine import Engine, Problem, ROOMS, SCENARIOS, USERS, require, uid

ROOT=Path(__file__).parent

def make_server(engine, port=8765):
    sessions={}
    service_token=os.environ.get('JK_SERVICE_TOKEN') or secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass  # No payloads, cookies or tokens in access logs.
        def send(self, value, status=200, cookie=None):
            raw=json.dumps(value,ensure_ascii=False).encode()
            self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            if cookie:self.send_header('Set-Cookie',cookie)
            self.end_headers();self.wfile.write(raw)
        def owner(self):
            cookie=SimpleCookie(self.headers.get('Cookie',''));sid=cookie.get('jk_session')
            owner=sessions.get(sid.value if sid else '')
            engine.user(owner);return owner
        def do_GET(self):
            try:
                path=urlparse(self.path).path
                if path=='/api/session':
                    owner=self.owner();self.send({'id':owner,**USERS[owner],'rooms':ROOMS[USERS[owner]['householdId']],'scenarios':SCENARIOS});return
                if path=='/api/cases':self.send(engine.listing(self.owner()));return
                if path.startswith('/api/cases/'):
                    parts=path.split('/');c=engine.get(self.owner(),parts[3])
                    if len(parts)==5 and parts[4]=='export':self.send({'caseId':c['id'],'outcome':c['outcome'],'history':c['history']});return
                    require(len(parts)==4,'Nenalezeno.',404);self.send(c);return
                assets={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/favicon.svg':'favicon.svg'}
                require(path in assets,'Nenalezeno.',404)
                content=(ROOT/assets[path]).read_bytes()
                mime={'html':'text/html','js':'text/javascript','css':'text/css','svg':'image/svg+xml'}[assets[path].rsplit('.',1)[1]]
                self.send_response(200);self.send_header('Content-Type',mime+'; charset=utf-8')
                self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self'; frame-ancestors 'none'")
                self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(content)
            except Problem as e:self.send({'message':e.message,'field':e.field},e.status)
            except sqlite3.Error:self.send({'message':'Úložiště je nedostupné. Změna nebyla potvrzena.'},503)
        def do_POST(self):
            try:
                path=urlparse(self.path).path
                origin=self.headers.get('Origin')
                require(not origin or origin in (f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'),'Požadavek z jiné stránky není povolen.',403)
                require('application/json' in self.headers.get('Content-Type',''),'Očekáván JSON.',415)
                length=int(self.headers.get('Content-Length',0));require(0<length<=16384,'Neplatná velikost požadavku.',413)
                body=json.loads(self.rfile.read(length));require(isinstance(body,dict),'Očekáván objekt.',422)
                if path=='/api/session':
                    owner=body.get('userId');engine.user(owner)
                    old=SimpleCookie(self.headers.get('Cookie','')).get('jk_session')
                    if old:sessions.pop(old.value,None)
                    token=secrets.token_urlsafe(32);sessions[token]=owner
                    self.send({'id':owner},cookie=f'jk_session={token}; HttpOnly; SameSite=Strict; Path=/');return
                if path=='/api/logout':
                    old=SimpleCookie(self.headers.get('Cookie','')).get('jk_session')
                    if old:sessions.pop(old.value,None)
                    self.send({'ok':True},cookie='jk_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0');return
                if path=='/api/integrations/service/replies':
                    self.send(engine.reply(body,secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+service_token)));return
                owner=self.owner();key=self.headers.get('Idempotency-Key','')
                if path=='/api/cases':self.send(engine.create(owner,key,body),201);return
                parts=path.split('/')
                require(len(parts)==5 and parts[1:3]==['api','cases'],'Nenalezeno.',404)
                case_id=parts[3];action=parts[4]
                if action=='commands':self.send(engine.command(owner,case_id,key,body));return
                c=engine.get(owner,case_id)
                if action=='advance':self.send(engine.advance(owner,case_id,body.get('seconds')));return
                if action=='reply':
                    # Test-only bridge. The production integration endpoint has a separate identity.
                    require(c['ticket'] and c['ticket']['externalId'],'Servis ještě nepřevzal tiket.')
                    mode=body.get('mode','valid');last=c['ticket']['replies'][-1] if c['ticket']['replies'] else None
                    payload={k:last[k] for k in ['externalMessageId','externalId','caseId','technicianId','reason','recommendation']} if mode=='duplicate' and last else dict(externalMessageId=uid(),externalId=c['ticket']['externalId'],caseId=case_id,technicianId='DEMO-Technik-A',reason='Diagnostika ukazuje problém zařízení.',recommendation='' if mode=='incomplete' else 'Kontaktujte výrobce. Nové přidání proveďte v novém případu.')
                    self.send(engine.reply(payload,True));return
                raise Problem(404,'Nenalezeno.')
            except Problem as e:self.send({'message':e.message,'field':e.field},e.status)
            except (ValueError,TypeError):self.send({'message':'Neplatný obsah požadavku.'},422)
            except sqlite3.Error:self.send({'message':'Úložiště je nedostupné. Změna nebyla potvrzena.'},503)
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)

def main():
    parser=argparse.ArgumentParser(description='JK\'s home · lokální simulace')
    parser.add_argument('--port',type=int,default=8765);parser.add_argument('--db',default=str(ROOT/'data'/'jks-home.sqlite3'))
    args=parser.parse_args()
    if os.environ.get('JK_MODE','simulation')!='simulation':raise SystemExit('Tato verze podporuje pouze režim simulation; produkční adaptéry nejsou implementovány.')
    Path(args.db).parent.mkdir(parents=True,exist_ok=True)
    engine=Engine(args.db);stop=threading.Event()
    def scheduler():
        while not stop.wait(.5):
            try:engine.tick_all()
            except sqlite3.Error: print('Plánovač: úložiště nedostupné, opakuji později.',flush=True)
    threading.Thread(target=scheduler,daemon=True).start()
    server=make_server(engine,args.port)
    print(f"JK's home · SIMULACE · http://127.0.0.1:{server.server_port}",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:stop.set();server.server_close()
if __name__=='__main__':main()
