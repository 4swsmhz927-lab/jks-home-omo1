import concurrent.futures
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from engine import Engine, Problem, uid

class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'test.sqlite3';self.e=Engine(self.path)
    def tearDown(self):self.tmp.cleanup()
    def new(self, scenario='SUCCESS', key=None):return self.e.create('jan',key or uid(),{'householdId':'home-1','scenario':scenario})
    def cmd(self,c,a,p=None,key=None):
        c=self.e.get('jan',c['id']);return self.e.command('jan',c['id'],key or uid(),{'action':a,'expectedVersion':c['version'],'payload':p or {}})
    def adv(self,c,n=3):return self.e.advance('jan',c['id'],n)
    def identify(self,c,model='LIGHT'):return self.cmd(c,'CONFIRM_IDENTITY',{'manufacturer':'JK Demo','model':model,'identifier':c['id']})
    def prepare(self,c):return self.cmd(c,'CONFIRM_PREPARATION',{'powered':True,'pairingMode':True})
    def paired(self,scenario='SUCCESS',model='LIGHT'):
        c=self.prepare(self.identify(self.new(scenario),model));return self.adv(self.adv(c))
    def config(self,c,params=None):return self.cmd(c,'SAVE_CONFIG',{'name':'Lampa','roomId':'living','params':{'brightness':70} if params is None else params})
    def waiting(self,scenario='UNKNOWN_ERROR'):
        c=self.paired(scenario);self.assertEqual(c['state'],'SERVICE_REVIEW');return self.adv(self.cmd(c,'SEND_SERVICE',{'context':'Fiktivní popis.'}))
    def reply(self,c,**kwargs):
        p=dict(externalMessageId=uid(),externalId=c['ticket']['externalId'],caseId=c['id'],technicianId='DEMO-A',reason='Chyba zařízení',recommendation='Kontaktujte výrobce.');p.update(kwargs);return p
    def problem(self,status,fn):
        with self.assertRaises(Problem) as ex:fn()
        self.assertEqual(ex.exception.status,status)
    def test_AT01_create_idempotent(self):
        k=uid();self.assertEqual(self.new(key=k),self.new(key=k));self.assertEqual(len(self.e.listing('jan')),1)
    def test_AT02_manual_identity_and_required_fields(self):
        c=self.new('IDENTITY_FAIL');self.assertIsNone(c['candidate']);self.problem(422,lambda:self.cmd(c,'CONFIRM_IDENTITY',{'manufacturer':'JK Demo','model':'','identifier':'X'}));self.assertEqual(self.identify(c)['state'],'PREPARE')
    def test_AT03_unsupported_no_pair_no_ticket(self):
        c=self.identify(self.new(),'OTHER');self.assertEqual(c['state'],'AWAIT_FAILURE_CONFIRM');self.assertEqual(c['attemptCount'],0);self.assertIsNone(c['ticket'])
    def test_AT04_network_before_user_join(self):
        c=self.adv(self.identify(self.new()));self.assertEqual(c['network'],'OK');self.assertEqual(c['attemptCount'],0);self.assertEqual(self.prepare(c)['attemptCount'],1)
    def test_AT04_user_before_network_and_timeout(self):
        c=self.prepare(self.identify(self.new('NETWORK_TIMEOUT')));self.assertEqual(c['attemptCount'],0);c=self.adv(c,31);self.assertEqual(c['state'],'RECOVERY');self.assertEqual(c['attemptCount'],0)
    def test_AT05_pair_timeout(self):
        c=self.adv(self.prepare(self.identify(self.new('PAIR_TIMEOUT'))));self.assertEqual(c['state'],'PAIRING');c=self.adv(c,121);self.assertEqual((c['state'],c['attemptCount']),('RECOVERY',1));self.assertEqual(c['operations'][-1]['errorCode'],'TIMEOUT')
    def test_AT06_network_recovery(self):
        c=self.adv(self.prepare(self.identify(self.new('NETWORK_FAIL'))));self.assertEqual(c['remedyId'],'NETWORK');self.assertIn('síti',c['remedy']);self.assertEqual(c['attemptCount'],0)
    def test_AT06_unknown_goes_to_service(self):self.assertEqual(self.paired('UNKNOWN_ERROR')['state'],'SERVICE_REVIEW')
    def test_AT07_limits_and_duplicate_remedy(self):
        c=self.paired('PAIR_FAIL_ALWAYS')
        for _ in range(2):
            body={'action':'CONFIRM_REMEDY','expectedVersion':c['version'],'payload':{'remedyId':c['remedyId']}};k=uid()
            a=self.e.command('jan',c['id'],k,body);self.assertEqual(a,self.e.command('jan',c['id'],k,body));c=self.adv(self.adv(self.prepare(a)))
        self.assertEqual((c['attemptCount'],c['recoveryCount'],c['state']),(3,2,'SERVICE_REVIEW'))
    def test_AT08_validation_and_save_transport(self):
        c=self.paired();self.problem(422,lambda:self.cmd(c,'SAVE_CONFIG',{'name':'X','roomId':'other','params':{'brightness':70}}));self.problem(422,lambda:self.config(c,{'brightness':101}));self.assertEqual(self.e.get('jan',c['id'])['testCount'],0)
        c=self.config(self.paired('SAVE_FAIL'));self.assertEqual((c['testCount'],c['state']),(0,'CONFIGURE'));self.assertEqual(self.config(c)['testCount'],1)
    def test_AT09_one_correction(self):
        c=self.adv(self.config(self.paired('TEST_FAIL_LOCAL')));self.assertEqual(c['state'],'CONFIGURE');c=self.adv(self.config(c));self.assertEqual((c['testCount'],c['state']),(2,'AWAIT_SUCCESS_CONFIRM'))
    def test_AT09_no_third_test(self):
        c=self.adv(self.config(self.paired('TEST_FAIL_ALWAYS')));c=self.adv(self.config(c));self.assertEqual((c['testCount'],c['state']),(2,'SERVICE_REVIEW'));self.problem(409,lambda:self.config(c))
    def test_AT09_unknown_test_failure(self):self.assertEqual(self.adv(self.config(self.paired('TEST_FAIL_UNKNOWN')))['state'],'SERVICE_REVIEW')
    def test_AT10_happy_path_requires_confirmation(self):
        c=self.paired();self.problem(409,lambda:self.cmd(c,'ACCEPT_SUCCESS'));c=self.adv(self.config(c));self.assertIsNone(c['outcome'])
        self.problem(409,lambda:self.cmd(c,'ACCEPT_SUCCESS',{'configRevision':99,'testId':c['tests'][-1]['id']}))
        c=self.cmd(c,'ACCEPT_SUCCESS',{'configRevision':c['config']['revision'],'testId':c['tests'][-1]['id']});self.assertEqual((c['state'],c['deviceStatus'],c['confirmedBy']),('CLOSED_SUCCESS','ACTIVE','jan'));self.assertTrue(c['closedAt'])
    def test_AT10_sensor(self):
        c=self.adv(self.config(self.paired(model='SENSOR'),{}));self.assertEqual(c['tests'][-1]['result'],'PASS');self.assertTrue(c['tests'][-1]['observedValue']['valid'])
    def test_AT11_prefilled_diagnostics(self):
        c=self.paired('UNKNOWN_ERROR');d=c['ticket']['diagnostics'];self.assertEqual((d['identity'],d['attemptCount'],d['errorCode']),(c['identity'],1,'UNKNOWN'))
    def test_AT12_lost_ack_deduplicates_ticket(self):
        c=self.waiting('SEND_LOST');self.assertEqual(c['state'],'SERVICE_SENDING');self.assertFalse(c['jobs']);self.assertIsNone(c['ticket']['waitStartedAt']);c=self.adv(self.cmd(c,'RETRY_TRANSPORT'));self.assertEqual(c['state'],'SERVICE_WAIT')
        with self.e.db() as db:self.assertEqual(db.execute('SELECT count(*) FROM external_tickets').fetchone()[0],1)
    def test_AT12_send_fail_waits_for_acceptance(self):
        c=self.waiting('SEND_FAIL');self.assertEqual(c['state'],'SERVICE_SENDING');self.assertFalse(c['jobs']);self.assertEqual(self.adv(self.cmd(c,'RETRY_TRANSPORT'))['state'],'SERVICE_WAIT')
    def test_AT13_valid_duplicate_incomplete(self):
        c=self.waiting();self.problem(422,lambda:self.e.reply(self.reply(c,recommendation=''),True));self.assertEqual(self.e.get('jan',c['id'])['state'],'SERVICE_WAIT');p=self.reply(c)
        self.assertEqual(self.e.reply(p,True)['disposition'],'accepted');self.assertEqual(self.e.reply(p,True)['disposition'],'duplicate');c=self.e.get('jan',c['id']);self.assertEqual(c['state'],'AWAIT_FAILURE_CONFIRM');self.assertIsNone(c['outcome'])
    def test_AT14_timers_sequential(self):
        c=self.adv(self.waiting(),8*3600);self.assertEqual(c['jobs']['REMIND']['status'],'DONE');c=self.adv(c,16*3600);self.assertEqual(c['jobs']['ESCALATE']['status'],'DONE');c=self.adv(c,24*3600);self.assertEqual(c['state'],'AWAIT_FAILURE_CONFIRM');self.assertIsNone(c['outcome'])
    def test_AT14_reply_cancels_timers(self):
        c=self.adv(self.waiting(),4*3600);self.e.reply(self.reply(c),True);c=self.adv(c,48*3600);self.assertTrue(all(j['status']=='CANCELLED' for j in c['jobs'].values()))
    def test_AT15_failure_close_and_cleanup_retry(self):
        c=self.identify(self.new('CLEANUP_FAIL'),'OTHER');c=self.adv(self.cmd(c,'CONFIRM_FAILURE',{'reasonSeen':True}));self.assertEqual(c['state'],'CLEANUP_PENDING');self.assertIsNone(c['outcome']);c=self.adv(self.cmd(c,'RETRY_TRANSPORT'));self.assertEqual((c['state'],c['deviceStatus']),('CLOSED_FAILED','ISOLATED'))
    def test_AT16_cancel_pairing_invalidates_operation(self):
        c=self.adv(self.prepare(self.identify(self.new('PAIR_TIMEOUT'))));c=self.adv(self.cmd(c,'CANCEL',{'confirmed':True}),200);self.assertEqual(c['state'],'CLOSED_CANCELLED');self.assertEqual(c['operations'][-1]['status'],'INVALIDATED');self.problem(409,lambda:self.prepare(c))
    def test_AT16_late_reply_after_cancel(self):
        c=self.waiting();p=self.reply(c);c=self.adv(self.cmd(c,'CANCEL',{'confirmed':True}));self.assertTrue(c['cancelNotice']);self.assertEqual(self.e.reply(p,True)['disposition'],'late');self.assertEqual(self.e.get('jan',c['id'])['state'],'CLOSED_CANCELLED')
    def test_AT17_read_is_side_effect_free(self):
        c=self.paired();self.assertEqual(self.e.get('jan',c['id']),self.e.get('jan',c['id']))
    def test_NT01_isolation_and_service_identity(self):
        c=self.new();self.problem(401,lambda:self.e.get(None,c['id']));self.problem(403,lambda:self.e.get('eva',c['id']));self.assertEqual(self.e.listing('eva'),[]);self.problem(401,lambda:self.e.reply({},False))
    def test_NT02_no_labelled_secret_in_ticket(self):
        c=self.cmd(self.paired('UNKNOWN_ERROR'),'SEND_SERVICE',{'context':'heslo=TESTSECRET token=FAKETOKEN'});self.assertNotIn('TESTSECRET',json.dumps(c));self.assertNotIn('FAKETOKEN',json.dumps(c))
    def test_NT04_twenty_concurrent_retries(self):
        c=self.new();b={'action':'CONFIRM_IDENTITY','expectedVersion':c['version'],'payload':{'manufacturer':'JK Demo','model':'LIGHT','identifier':'DEVICE'}};key=uid()
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:r=list(pool.map(lambda _:self.e.command('jan',c['id'],key,b),range(20)))
        self.assertTrue(all(x==r[0] for x in r));self.assertEqual(len(r[0]['operations']),1)
    def test_NT04_stale_version_and_changed_payload(self):
        c=self.new();b={'action':'CONFIRM_IDENTITY','expectedVersion':c['version'],'payload':{'manufacturer':'JK Demo','model':'LIGHT','identifier':'D'}};k=uid();self.e.command('jan',c['id'],k,b)
        self.problem(409,lambda:self.e.command('jan',c['id'],uid(),b));b['payload']['model']='SENSOR';self.problem(409,lambda:self.e.command('jan',c['id'],k,b))
    def test_NT04_cancel_success_race(self):
        c=self.adv(self.config(self.paired()));bodies=[{'action':'CANCEL','payload':{'confirmed':True}},{'action':'ACCEPT_SUCCESS','payload':{'configRevision':1,'testId':c['tests'][-1]['id']}}]
        def run(b):
            try:return self.e.command('jan',c['id'],uid(),dict(b,expectedVersion=c['version']))['state']
            except Problem as ex:return ex.status
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:r=list(pool.map(run,bodies))
        self.assertIn(409,r);c=self.adv(c);self.assertIn(c['outcome'],('SUCCESS','CANCELLED'));self.assertEqual(len([h for h in c['history'] if h['kind'] in ('Accept/Success','CancelRecord')]),1)
    def test_NT05_restart_preserves_case(self):
        c=self.adv(self.config(self.paired()));self.e=Engine(self.path);self.assertEqual(c,self.e.get('jan',c['id']))
    def test_NT05_failed_transaction_rolls_back(self):
        c=self.new();old=self.e.save
        def fail(*args):raise sqlite3.OperationalError('simulated unavailable')
        self.e.save=fail
        with self.assertRaises(sqlite3.OperationalError):self.identify(c)
        self.e.save=old;self.assertEqual(self.e.get('jan',c['id']),c)
    def test_NT06_catchup_24h(self):
        c=self.waiting();self.e=Engine(self.path);c=self.adv(c,25*3600);self.assertEqual(c['jobs']['REMIND']['status'],'SKIPPED');self.assertEqual(c['jobs']['ESCALATE']['status'],'DONE')
    def test_NT06_catchup_48h_late_reply(self):
        c=self.waiting();p=self.reply(c);c=self.adv(c,48*3600);self.assertEqual(c['jobs']['REMIND']['status'],'SKIPPED');self.assertEqual(c['jobs']['ESCALATE']['status'],'SKIPPED');self.assertEqual(self.e.reply(p,True)['disposition'],'late')
    def test_NT08_repeat_scenario_determinism(self):
        states=[]
        for _ in range(3):
            c=self.paired('PAIR_FAIL_ALWAYS');states.append((c['state'],c['reasonCode'],c['attemptCount'],c['recoveryCount']))
        self.assertEqual(len(set(states)),1)
if __name__=='__main__':unittest.main()
