"""JK's home: transactional simulation of the Ú4 TO-BE process (stdlib only)."""
import copy
import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager

USERS = {'jan': {'name': 'Jan Koula', 'householdId': 'home-1'},
         'eva': {'name': 'Eva · testovací účet', 'householdId': 'home-2'}}
ROOMS = {'home-1': [{'id': 'living', 'name': 'Obývací pokoj'}, {'id': 'bedroom', 'name': 'Ložnice'}],
         'home-2': [{'id': 'other', 'name': 'Pracovna Evy'}]}
SCENARIOS = {
 'SUCCESS': 'Úspěšné přidání', 'NETWORK_FAIL': 'Výpadek sítě → cílená náprava',
 'NETWORK_TIMEOUT': 'Kontrola sítě bez odpovědi (30 s)',
 'PAIR_TIMEOUT': 'Párování bez odpovědi (120 s)',
 'PAIR_FAIL_ALWAYS': 'Tři neúspěšná párování', 'UNKNOWN_ERROR': 'Neznámá chyba → servis',
 'TEST_FAIL_LOCAL': 'První funkční test selže', 'TEST_FAIL_ALWAYS': 'Oba funkční testy selžou',
 'TEST_FAIL_UNKNOWN': 'Neznámá chyba funkčního testu', 'UNSUPPORTED': 'Nepodporovaný model',
 'IDENTITY_FAIL': 'Ruční identifikace', 'SEND_LOST': 'Ztracené potvrzení přijetí tiketu',
 'SEND_FAIL': 'Servis dočasně nedostupný', 'SAVE_FAIL': 'Dočasná chyba zápisu do zařízení',
 'CLEANUP_FAIL': 'Dočasné selhání úklidu'}
REMEDIES = {'NETWORK': 'Ověřte připojení brány ke stejné síti a dostupnost Wi-Fi.',
 'AUTH_DEVICE': 'Ověřte oprávnění zařízení v aplikaci výrobce.',
 'POWER': 'Připojte zařízení k napájení a ověřte jeho kontrolku.',
 'NOT_PAIRABLE': 'Aktivujte párovací režim podle návodu zařízení.',
 'TIMEOUT': 'Podle návodu znovu aktivujte párovací režim a restartujte zařízení.'}

def uid(): return str(uuid.uuid4())
def clean(value):
    # Free text can accidentally contain a labelled secret. No credentials are requested.
    return re.sub(r'(?i)\b(password|heslo|token|pairingCode|api[_-]?key)\s*[:=]\s*\S+', r'\1=[SKRYTO]', value)

class Problem(Exception):
    def __init__(self, status, message, field=None):
        super().__init__(message)
        self.status, self.message, self.field = status, message, field

def require(ok, message='Tato akce již není dostupná. Obnovte stav případu.', status=409, field=None):
    if not ok: raise Problem(status, message, field)

def text_field(p, key, maximum, optional=False):
    v = p.get(key, '')
    require(isinstance(v, str), 'Vyplňte text.', 422, key)
    v = v.strip()
    require((optional or len(v) > 0) and len(v) <= maximum, f'Pole musí mít {0 if optional else 1}–{maximum} znaků.', 422, key)
    return clean(v)

class Engine:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        with self.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, owner TEXT NOT NULL, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS requests(owner TEXT, key TEXT, fingerprint TEXT, response TEXT, PRIMARY KEY(owner,key));
            CREATE TABLE IF NOT EXISTS external_tickets(case_id TEXT PRIMARY KEY, external_id TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL);''')
    @contextmanager
    def db(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                db.execute('BEGIN IMMEDIATE')
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally: db.close()
    def user(self, owner):
        require(owner in USERS, 'Přihlaste se testovacím účtem.', 401)
        return USERS[owner]
    def load(self, db, case_id, owner=None):
        row = db.execute('SELECT * FROM cases WHERE id=?', (case_id,)).fetchone()
        require(row is not None, 'Případ neexistuje.', 404)
        if owner is not None:
            self.user(owner)
            require(row['owner'] == owner, 'K této domácnosti nemáte přístup.', 403)
        return json.loads(row['data'])
    def save(self, db, c):
        db.execute('INSERT OR REPLACE INTO cases VALUES(?,?,?)', (c['id'], c['ownerId'], json.dumps(c, ensure_ascii=False)))
    def now(self, c): return time.time() + c['offset']
    def event(self, c, kind, message):
        c['history'].append({'id': uid(), 'at': self.now(c), 'kind': kind, 'message': message})
    def state(self, c, state): c['state'] = state
    def get(self, owner, case_id):
        self.user(owner)
        with self.db() as db: return self.load(db, case_id, owner)
    def listing(self, owner):
        self.user(owner)
        with self.db() as db:
            return [json.loads(r['data']) for r in db.execute('SELECT data FROM cases WHERE owner=? ORDER BY rowid DESC', (owner,))]
    def request(self, owner, key, data, fn):
        self.user(owner)
        require(isinstance(key, str) and 1 <= len(key) <= 128, 'Chybí klíč požadavku.', 422)
        fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        with self.db() as db:
            if data.get('caseId'): self.load(db, data['caseId'], owner)
            old = db.execute('SELECT * FROM requests WHERE owner=? AND key=?', (owner, key)).fetchone()
            if old:
                require(old['fingerprint'] == fingerprint, 'Stejný klíč byl použit s jinými daty.')
                return json.loads(old['response'])
            c = fn(db)
            self.save(db, c)
            db.execute('INSERT INTO requests VALUES(?,?,?,?)', (owner, key, fingerprint, json.dumps(c)))
            return copy.deepcopy(c)
    def create(self, owner, key, p):
        def make(db):
            require(p.get('householdId') == self.user(owner)['householdId'], 'Cizí domácnost.', 403)
            scenario = p.get('scenario', 'SUCCESS')
            require(scenario in SCENARIOS, 'Neznámý scénář.', 422, 'scenario')
            c = dict(id=uid(), ownerId=owner, householdId=p['householdId'], state='IDENTIFY', version=1,
                     policyVersion='2026-12-10-v1', scenario=scenario, createdAt=time.time(), offset=0,
                     attemptCount=0, recoveryCount=0, testCount=0, outcome=None, closedAt=None,
                     reasonCode=None, identity=None, config=None, configs=[], tests=[], operations=[], ticket=None,
                     history=[], jobs={}, pendingOutcome=None, deviceStatus='STAGING', transportError=None)
            c['candidate'] = None if scenario == 'IDENTITY_FAIL' else {'manufacturer':'JK Demo', 'model':'UNSUPPORTED' if scenario == 'UNSUPPORTED' else 'LIGHT', 'identifier': 'SIM-' + c['id'][:8]}
            self.event(c, 'Init/PInit', 'Přijat požadavek na přidání zařízení; načtena pravidla a identifikace.')
            return c
        return self.request(owner, key, p, make)
    def operation(self, c, kind, delay):
        op = dict(id=uid(), kind=kind, status='RUNNING', startedAt=self.now(c), dueAt=self.now(c)+delay,
                  sequence=c['attemptCount'] if kind == 'PAIR' else len(c['operations'])+1)
        c['operations'].append(op)
        return op
    def prepare(self, c):
        self.state(c, 'PREPARE'); c['prepared'] = None; c['network'] = None
        self.operation(c, 'NETWORK', 30 if c['scenario'] == 'NETWORK_TIMEOUT' and c['recoveryCount']==0 else 1)
        self.event(c, 'Net/Prepare', 'Kontrola sítě běží souběžně s přípravou vlastníkem.')
    def join(self, c):
        if c['state'] != 'PREPARE' or c['network'] is None or c['prepared'] is None: return
        error = c['network'] if c['network'] != 'OK' else ('POWER' if not c['prepared']['powered'] else 'NOT_PAIRABLE' if not c['prepared']['pairingMode'] else None)
        if error: self.triage(c, error); return
        require(c['attemptCount'] < 3)
        c['attemptCount'] += 1
        self.state(c, 'PAIRING')
        self.operation(c, 'PAIR', 120 if c['scenario'] == 'PAIR_TIMEOUT' and c['attemptCount']==1 else 2)
        self.event(c, 'Attempt', f"Zahájeno párování {c['attemptCount']}/3.")
    def triage(self, c, error):
        c['reasonCode'] = error
        self.event(c, 'Triage', f'Výsledek: {error}.')
        if c['recoveryCount'] >= 2 or error not in REMEDIES: self.service(c)
        else:
            self.state(c, 'RECOVERY'); c['remedyId'] = error; c['remedy'] = REMEDIES[error]
    def service(self, c):
        self.state(c, 'SERVICE_REVIEW')
        if not c['ticket']:
            c['ticket'] = dict(id=uid(), caseId=c['id'], status='DRAFT', externalId=None, waitStartedAt=None,
                context='', assignee=None, replies=[], diagnostics={'identity': c['identity'], 'attemptCount':c['attemptCount'],
                'recoveryCount':c['recoveryCount'], 'testCount':c['testCount'], 'errorCode':c['reasonCode']})
        self.event(c, 'Prefill/Review', 'Servisní tiket byl předvyplněn diagnostikou. Čeká na kontrolu vlastníkem.')
    def close_start(self, c, outcome, owner):
        c['pendingOutcome'] = outcome; c['confirmedBy'] = owner; c['confirmedAt'] = self.now(c)
        for op in c['operations']:
            if op['status'] == 'RUNNING': op.update(status='INVALIDATED', finishedAt=self.now(c))
        for test in c['tests']:
            if test['result'] == 'RUNNING': test.update(result='INVALIDATED', finishedAt=self.now(c))
        for kind in c['jobs']:
            if c['jobs'][kind]['status']=='PENDING': c['jobs'][kind]['status']='CANCELLED'
        self.state(c, 'CLEANUP_PENDING')
        if outcome == 'CANCELLED' and c['ticket']:
            c['ticket']['status']='CANCELLED'
            if c['ticket']['externalId'] and not c.get('cancelNotice'):
                c['cancelNotice']=True; self.event(c,'CancelCleanup','Simulátor přijal jediné oznámení servisu o zrušení.')
        c['cleanupDue'] = self.now(c)+1
        self.event(c, 'CancelCleanup' if outcome=='CANCELLED' else 'CloseFail', 'Probíhá odstranění nebo izolace neúplné instalace.')
    def command(self, owner, case_id, key, body):
        def act(db):
            c = self.load(db, case_id, owner)
            require(type(body.get('expectedVersion')) is int and body['expectedVersion']==c['version'], 'Stav se mezitím změnil. Zkontrolujte aktuální údaje a opakujte akci.')
            a = body.get('action'); p = body.get('payload', {})
            require(isinstance(p, dict), 'Neplatný obsah příkazu.', 422)
            state = c['state']
            if a == 'CANCEL':
                require(not c['outcome']); require(p.get('confirmed') is True, 'Potvrďte zrušení.', 422)
                self.close_start(c, 'CANCELLED', owner)
            elif a == 'CONFIRM_IDENTITY':
                require(state=='IDENTIFY')
                c['identity']={k:text_field(p,k,n) for k,n in [('manufacturer',80),('model',80),('identifier',128)]}
                supported=c['identity']['manufacturer']=='JK Demo' and c['identity']['model'] in ('LIGHT','SENSOR')
                self.event(c, 'Identity/Compat', 'Identifikace potvrzena; kompatibilita ' + ('ověřena.' if supported else 'nevyhovuje.'))
                if supported: self.prepare(c)
                else:
                    c['reasonCode']='UNSUPPORTED'; self.state(c,'AWAIT_FAILURE_CONFIRM');self.event(c,'Incompat','Nepodporované zařízení; bez párování a bez servisu.')
            elif a == 'CONFIRM_PREPARATION':
                require(state=='PREPARE' and c['prepared'] is None)
                require(type(p.get('powered')) is bool and type(p.get('pairingMode')) is bool, 'Vyplňte obě potvrzení.',422)
                c['prepared']={'powered':p['powered'], 'pairingMode':p['pairingMode']}; self.event(c,'Prepare','Vlastník potvrdil stav napájení a párovacího režimu.'); self.join(c)
            elif a == 'CONFIRM_REMEDY':
                require(state=='RECOVERY' and p.get('remedyId')==c['remedyId'] and c['recoveryCount']<2)
                c['recoveryCount']+=1;self.event(c,'Action/Increment','Vlastník potvrdil provedenou nápravu.');self.prepare(c)
            elif a == 'SAVE_CONFIG':
                require(state=='CONFIGURE' and c['testCount']<2)
                name=text_field(p,'name',60); room=p.get('roomId')
                require(room in [r['id'] for r in ROOMS[c['householdId']]], 'Vyberte místnost své domácnosti.',422,'roomId')
                params=p.get('params',{});require(isinstance(params,dict),'Neplatné parametry.',422,'params')
                if c['identity']['model']=='LIGHT':
                    require(set(params)=={'brightness'} and type(params.get('brightness')) in (int,float) and 0<=params['brightness']<=100,'Jas musí být číslo 0–100.',422,'brightness')
                else: require(params=={},'Senzor nemá nastavitelné parametry.',422,'params')
                if c['scenario']=='SAVE_FAIL' and not c.get('saveFailed'):
                    c['saveFailed']=True; c['transportError']='Zápis do zařízení selhal. Zkuste stejné nastavení znovu.';self.event(c,'Save','TRANSPORT: test nebyl spuštěn.')
                else:
                    c['transportError']=None
                    cfg=dict(id=uid(), revision=len(c['configs'])+1,name=name,roomId=room,params=params,savedAt=self.now(c),adapterConfirmed=True)
                    c['configs'].append(cfg);c['config']=cfg;c['testCount']+=1
                    c['tests'].append(dict(id=uid(),configRevision=cfg['revision'],sequence=c['testCount'],result='RUNNING',startedAt=self.now(c),dueAt=self.now(c)+1))
                    self.state(c,'TESTING');self.event(c,'Config/Save/Test','Konfigurace uložena. Spuštěn test aktuální verze.')
            elif a == 'ACCEPT_SUCCESS':
                require(state=='AWAIT_SUCCESS_CONFIRM' and c['tests'][-1]['result']=='PASS')
                require(p.get('configRevision')==c['config']['revision'] and p.get('testId')==c['tests'][-1]['id'])
                ident=c['identity']['identifier']
                for row in db.execute('SELECT data FROM cases WHERE owner=?',(owner,)):
                    other=json.loads(row['data'])
                    require(not(other['id']!=c['id'] and other['outcome']=='SUCCESS' and other['identity']['identifier']==ident),'Zařízení s tímto identifikátorem je již aktivní.')
                c.update(outcome='SUCCESS',closedAt=self.now(c),confirmedAt=self.now(c),confirmedBy=owner,deviceStatus='ACTIVE')
                self.state(c,'CLOSED_SUCCESS');self.event(c,'Accept/Success','Vlastník převzal zařízení; simulované zprovoznění uloženo.')
            elif a == 'SEND_SERVICE':
                require(state=='SERVICE_REVIEW')
                c['ticket']['context']=text_field(p,'context',2000,True);c['ticket']['status']='SENDING'
                self.state(c,'SERVICE_SENDING');c['sendDue']=self.now(c)+1;self.event(c,'Review/Send','Vlastník zkontroloval tiket a požádal o předání servisu.')
            elif a == 'CONFIRM_FAILURE':
                require(state=='AWAIT_FAILURE_CONFIRM');require(p.get('reasonSeen') is True,'Potvrďte seznámení s důvodem.',422)
                self.close_start(c,'FAILED',owner)
            elif a == 'RETRY_TRANSPORT':
                require(state in ('SERVICE_SENDING','CLEANUP_PENDING') and c.get('transportError'))
                c['transportError']=None
                if state=='SERVICE_SENDING':c['sendDue']=self.now(c)+1;c['sendRetried']=True
                else:c['cleanupDue']=self.now(c)+1;c['cleanupRetried']=True
            else: raise Problem(422,'Neznámý příkaz.')
            c['version']+=1
            return c
        return self.request(owner,key,dict(caseId=case_id,**body),act)
    def tick_case(self, db, c):
        now=self.now(c)
        for op in c['operations']:
            if op['status']!='RUNNING' or op['dueAt']>now: continue
            op.update(status='OK',finishedAt=now)
            if op['kind']=='NETWORK' and c['state']=='PREPARE':
                code='NETWORK' if c['scenario'] in ('NETWORK_FAIL','NETWORK_TIMEOUT') and c['recoveryCount']==0 else 'OK'
                c['network']=code
                if code!='OK':op.update(status='FAILED',errorCode=code)
                self.event(c,'Net','Kontrola sítě: '+code);self.join(c)
            elif op['kind']=='PAIR' and c['state']=='PAIRING':
                scenario=c['scenario']
                code='TIMEOUT' if scenario=='PAIR_TIMEOUT' and c['attemptCount']==1 else 'NOT_PAIRABLE' if scenario=='PAIR_FAIL_ALWAYS' else 'UNKNOWN' if scenario in ('UNKNOWN_ERROR','SEND_LOST','SEND_FAIL') else None
                if code:op.update(status='FAILED',errorCode=code);self.triage(c,code)
                else:self.state(c,'CONFIGURE');self.event(c,'Attempt','Zařízení spárováno. Čeká na konfiguraci.')
        if c['state']=='TESTING' and c['tests'][-1]['dueAt']<=now:
            test=c['tests'][-1];scenario=c['scenario']
            code='UNKNOWN' if scenario=='TEST_FAIL_UNKNOWN' else 'CONFIG_INVALID' if scenario=='TEST_FAIL_ALWAYS' or (scenario=='TEST_FAIL_LOCAL' and c['testCount']==1) else None
            test.update(result='FAIL' if code else 'PASS',errorCode=code,finishedAt=now,
                observedValue={'responseSeconds':1} if c['identity']['model']=='LIGHT' else {'value':22.5,'ageSeconds':0,'valid':True}, criteriaVersion=c['policyVersion'])
            self.event(c,'Test','Funkční test: '+test['result'])
            if code:
                c['reasonCode']=code
                if code=='CONFIG_INVALID' and c['testCount']==1:self.state(c,'CONFIGURE')
                else:self.service(c)
            else:self.state(c,'AWAIT_SUCCESS_CONFIRM')
        if c['state']=='SERVICE_SENDING' and c.get('sendDue') and c['sendDue']<=now:
            c['sendDue']=None;t=c['ticket'];scenario=c['scenario']
            if scenario=='SEND_FAIL' and not c.get('sendRetried'):
                c['transportError']='Servis není dostupný. Opakujte předání; lhůty zatím neběží.'
                self.event(c,'Send','TRANSPORT: servis požadavek nepřevzal.')
            else:
                db.execute('INSERT OR IGNORE INTO external_tickets VALUES(?,?)',(c['id'],'S-'+c['id'][:8]))
                if scenario=='SEND_LOST' and not c.get('sendRetried'):
                    c['transportError']='Potvrzení se ztratilo. Opakováním dohledáte stejný tiket.';self.event(c,'Send','Ztracena odpověď simulátoru; nebylo spuštěno Wait.')
                else:
                    t.update(externalId=db.execute('SELECT external_id FROM external_tickets WHERE case_id=?',(c['id'],)).fetchone()[0],assignee='Technik A',status='WAITING',sentAt=now,waitStartedAt=now)
                    c['jobs']={k:{'dueAt':now+h*3600,'status':'PENDING'} for k,h in [('REMIND',8),('ESCALATE',24),('TIMEOUT',48)]}
                    self.state(c,'SERVICE_WAIT');self.event(c,'Send/Wait','Servis převzal tiket; spuštěny lhůty 8 / 24 / 48 h.')
        if c['state']=='SERVICE_WAIT':
            jobs=c['jobs']
            if now>=jobs['TIMEOUT']['dueAt']:
                for k in ('REMIND','ESCALATE'):
                    if jobs[k]['status']=='PENDING':jobs[k]['status']='SKIPPED';self.event(c,k,'Zmeškaná lhůta zaznamenána; zastaralá akce se neodesílá.')
                jobs['TIMEOUT']['status']='DONE';c['ticket']['status']='TIMED_OUT';c['reasonCode']='SERVICE_TIMEOUT'
                self.state(c,'AWAIT_FAILURE_CONFIRM');self.event(c,'Timeout','48 h bez odpovědi. Čeká na potvrzení neúspěchu.')
            elif now>=jobs['ESCALATE']['dueAt'] and jobs['ESCALATE']['status']=='PENDING':
                if jobs['REMIND']['status']=='PENDING':jobs['REMIND']['status']='SKIPPED';self.event(c,'Remind','Zmeškaná připomínka přeskočena.')
                jobs['ESCALATE']['status']='DONE';c['ticket']['assignee']='Zástupce B';c['ticket']['escalatedAt']=now;self.event(c,'Escalate','Stejný tiket předán zástupci; čekání pokračuje.')
            elif now>=jobs['REMIND']['dueAt'] and jobs['REMIND']['status']=='PENDING':
                jobs['REMIND']['status']='DONE';self.event(c,'Remind','Odeslána jedna připomínka; čekání pokračuje.')
        if c['state']=='CLEANUP_PENDING' and c.get('cleanupDue') and c['cleanupDue']<=now:
            c['cleanupDue']=None
            if c['scenario']=='CLEANUP_FAIL' and not c.get('cleanupRetried'):
                c['transportError']='Úklid se nezdařil. Zařízení není aktivní; opakujte úklid.';self.event(c,'CloseFail','Úklid selhal; případ zůstává otevřený.')
            else:
                c.update(outcome=c['pendingOutcome'],closedAt=now,deviceStatus='ISOLATED',transportError=None)
                self.state(c,'CLOSED_'+c['outcome']);self.event(c,'CancelRecord' if c['outcome']=='CANCELLED' else 'CloseFail','Neúplná instalace izolována; konec uložen.')
    def tick_all(self):
        with self.db() as db:
            for row in db.execute('SELECT data FROM cases').fetchall():
                c=json.loads(row['data']);old=json.dumps(c,sort_keys=True)
                self.tick_case(db,c)
                if json.dumps(c,sort_keys=True)!=old:c['version']+=1;self.save(db,c)
    def advance(self, owner, case_id, seconds):
        require(type(seconds) in (int,float) and 0<=seconds<=172800,'Posun musí být 0 až 172800 sekund.',422)
        with self.db() as db:
            c=self.load(db,case_id,owner);c['offset']+=seconds;self.tick_case(db,c);c['version']+=1;self.save(db,c);return c
    def reply(self, body, service_authenticated=False):
        require(service_authenticated,'Servisní identita nebyla ověřena.',401)
        required=['externalMessageId','externalId','caseId','technicianId','reason','recommendation']
        valid = all(isinstance(body.get(k),str) and body[k].strip() and len(body[k])<=2000 for k in required)
        if not valid:
            # Keep invalid content only when it can be safely correlated to an existing ticket.
            if isinstance(body.get('caseId'),str):
                with self.db() as db:
                    c=self.load(db,body['caseId']);t=c['ticket']
                    if t and t['externalId'] and t['externalId']==body.get('externalId'):
                        t['replies'].append({k:clean(str(body.get(k,'')))[:2000] for k in required}|{'receivedAt':self.now(c),'disposition':'invalid'})
                        self.event(c,'Advice','Neúplná odpověď odmítnuta (422); čekání pokračuje.')
                        c['version']+=1;self.save(db,c)
            raise Problem(422,'Odpověď musí obsahovat identitu, důvod i doporučení.')
        fingerprint=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
        with self.db() as db:
            c=self.load(db,body['caseId']);t=c['ticket']
            require(t and t['externalId']==body['externalId'],'Odpověď neodpovídá tiketu.',422)
            old=db.execute('SELECT * FROM messages WHERE id=?',(body['externalMessageId'],)).fetchone()
            if old:
                require(old['fingerprint']==fingerprint,'Změněná duplicitní zpráva.')
                return {'disposition':'duplicate'}
            self.tick_case(db,c)  # Deadline is authoritative even if scheduler was delayed.
            disposition='accepted' if c['state']=='SERVICE_WAIT' else 'late'
            t['replies'].append({k:clean(body[k]) for k in required}|{'receivedAt':self.now(c),'disposition':disposition})
            if disposition=='accepted':
                t['status']='REPLIED';c['reasonCode']='SERVICE_ADVICE';self.state(c,'AWAIT_FAILURE_CONFIRM')
                for job in c['jobs'].values():
                    if job['status']=='PENDING':job['status']='CANCELLED'
                self.event(c,'Advice','Přijato doporučení servisu. Neznamená úspěšnou instalaci.')
            else:self.event(c,'Advice','Pozdní odpověď archivována; stav případu se neotevírá.')
            result={'disposition':disposition};db.execute('INSERT INTO messages VALUES(?,?,?)',(body['externalMessageId'],fingerprint,json.dumps(result)))
            c['version']+=1;self.save(db,c);return result
