"""Real loopback HTTP integration checks; no internet or third-party packages."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from engine import Engine, uid
from server import make_server

class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.e=Engine(Path(cls.tmp.name)/'http.sqlite3');cls.server=make_server(cls.e,0)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()
    def request(self,path,body=None,cookie=None,headers=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        h={'Content-Type':'application/json','Idempotency-Key':uid()}
        if cookie:h['Cookie']=cookie
        h.update(headers or {});conn.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),h)
        r=conn.getresponse();data=r.read();status=r.status;cookie=r.getheader('Set-Cookie');conn.close()
        return status,json.loads(data) if path.startswith('/api') else data,cookie
    def login(self,who='jan'):return self.request('/api/session',{'userId':who})[2].split(';')[0]
    def test_HTTP_auth_and_isolation(self):
        self.assertEqual(self.request('/api/cases')[0],401);jan=self.login();eva=self.login('eva')
        code,c,_=self.request('/api/cases',{'householdId':'home-1'},jan);self.assertEqual(code,201)
        self.assertEqual(self.request('/api/cases/'+c['id'],cookie=eva)[0],403)
        self.assertEqual(self.request('/api/cases/'+c['id']+'/export',cookie=eva)[0],403)
    def test_HTTP_real_happy_path_and_export(self):
        cookie=self.login();_,c,_=self.request('/api/cases',{'householdId':'home-1'},cookie)
        def cmd(action,payload):
            nonlocal c
            _,c,_=self.request('/api/cases/'+c['id']+'/commands',{'action':action,'expectedVersion':c['version'],'payload':payload},cookie)
        def advance():
            nonlocal c
            _,c,_=self.request('/api/cases/'+c['id']+'/advance',{'seconds':3},cookie)
        cmd('CONFIRM_IDENTITY',{'manufacturer':'JK Demo','model':'LIGHT','identifier':uid()});cmd('CONFIRM_PREPARATION',{'powered':True,'pairingMode':True});advance();advance()
        cmd('SAVE_CONFIG',{'name':'HTTP světlo','roomId':'living','params':{'brightness':60}});advance();self.assertEqual(c['state'],'AWAIT_SUCCESS_CONFIRM')
        cmd('ACCEPT_SUCCESS',{'configRevision':1,'testId':c['tests'][-1]['id']});self.assertEqual(c['state'],'CLOSED_SUCCESS')
        code,d,_=self.request('/api/cases/'+c['id']+'/export',cookie=cookie);self.assertEqual(code,200);self.assertEqual(d['outcome'],'SUCCESS')
    def test_HTTP_reject_foreign_origin_and_unauthenticated_callback(self):
        self.assertEqual(self.request('/api/session',{'userId':'jan'},headers={'Origin':'https://example.invalid'})[0],403)
        self.assertEqual(self.request('/api/integrations/service/replies',{})[0],401)
    def test_HTTP_static_app_and_logout(self):
        code,html,_=self.request('/');self.assertEqual(code,200);self.assertIn(b'lang="cs"',html)
        cookie=self.login();self.assertEqual(self.request('/api/logout',{},cookie)[0],200);self.assertEqual(self.request('/api/cases',cookie=cookie)[0],401)
