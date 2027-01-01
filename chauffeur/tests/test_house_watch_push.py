from harness import check
import threading
import time
import unittest
from unittest.mock import patch
import main
from services import house_learned, family_digest, ha_api, storage

class Push(unittest.TestCase):
    def test_push_timeout_and_queue_priority(self):
        import queue
        import pywebpush
        with patch.object(storage,'get_push_subscriptions_for_member',return_value=[{'subscription':{'endpoint':'https://example.invalid/quill'}}]), patch.object(pywebpush,'webpush') as send:
            main.send_push_with_actions('quill','Argyle','Test',[])
            self.assertEqual(send.call_args.kwargs['timeout'],10)
        q=queue.Queue(maxsize=2)
        with patch.object(main,'_house_watch_queue',q), patch.object(main,'_house_watch_stopping',False):
            main._house_watch_send({'id':'quill'},{'id':'urgent','kind':'question','importance':'urgent'})
            main._house_watch_send({'id':'quill'},{'id':'ordinary'})
            main._house_watch_send({'id':'quill'},{'id':'new'})
            self.assertEqual([q.get_nowait()[1]['id'],q.get_nowait()[1]['id']],['urgent','new'])

    def test_startup_connects_sender(self):
        import asyncio
        from contextlib import ExitStack
        from services import twin_build, planned, library_scripts, migrations, ha_events, house_watch, house_finder
        async def idle(): await asyncio.Event().wait()
        delivered=threading.Event()
        async def run():
            with ExitStack() as stack:
                for obj,name in [(twin_build,'recover'),(planned,'reconcile'),(library_scripts,'clear_jobs'),(ha_events,'start'),(ha_events,'stop'),(house_watch,'start'),(house_watch,'stop'),(house_finder,'start'),(house_finder,'stop')]:
                    stack.enter_context(patch.object(obj,name))
                for name in ('deletion_maintenance_loop','poll_schedule','push_notification_loop','missions_loop','ics_sync_loop','email_ingest_loop','twin_weather_loop','twin_sound_lease_loop'):
                    stack.enter_context(patch.object(main,name,idle))
                stack.enter_context(patch.object(migrations,'run_all_migrations',idle))
                stack.enter_context(patch.object(main,'_house_watch_deliver',side_effect=lambda *args:delivered.set()))
                old=house_watch._send
                try:
                    house_watch.configure(None)
                    async with main.lifespan(main.app):
                        self.assertIs(house_watch._send,main._house_watch_send)
                        house_watch._send({'id':'quill'},{'id':'quill-test','test':True})
                        self.assertTrue(await asyncio.to_thread(delivered.wait,2))
                finally: house_watch.configure(old)
        asyncio.run(run())

    def test_urgency_stale_and_test(self):
        member={'id':'quill','notify_lanes':'push'}
        with patch.object(main,'send_push_with_actions') as push, patch.object(family_digest,'in_member_quiet_hours',return_value=True):
            for view,expected in [({'kind':'result','auto':True},0),({'kind':'result','auto':True,'always_tell':True},1),({'kind':'question','test':True},2),({'kind':'question','importance':'urgent'},2)]:
                main._house_watch_deliver(member,{'id':'missing-testerson',**view})
                self.assertEqual(push.call_count,expected)

    def test_stop_drains_and_refuses_new_rows(self):
        delivered=[]
        with patch.object(main,'_house_watch_deliver',side_effect=lambda m,v:delivered.append(v['id'])):
            main._house_watch_sender_start()
            for i in range(5): main._house_watch_send({'id':'quill'},{'id':str(i)})
            main._house_watch_sender_stop()
            self.assertEqual(delivered,[str(i) for i in range(5)])
            main._house_watch_send({'id':'quill'},{'id':'late'})
            self.assertTrue(main._house_watch_queue.empty())

    def test_worker_continues_after_failure(self):
        delivered=threading.Event()
        def deliver(member,view):
            if view['id']=='bad': raise RuntimeError('Invented send failure')
            delivered.set()
        with patch.object(main,'_house_watch_deliver',side_effect=deliver):
            main._house_watch_sender_start()
            try:
                main._house_watch_send({'id':'quill'},{'id':'bad'})
                main._house_watch_send({'id':'quill'},{'id':'good'})
                self.assertTrue(delivered.wait(1))
            finally: main._house_watch_sender_stop()

    def test_nonblocking_bounded_queue(self):
        gate=threading.Event(); entered=threading.Event()
        def hang(*args): entered.set(); gate.wait(3)
        with patch.object(main,'_house_watch_deliver',side_effect=hang):
            main._house_watch_sender_start()
            try:
                main._house_watch_send({'id':'quill'}, {'id':'first'})
                self.assertTrue(entered.wait(1))
                start=time.perf_counter()
                for i in range(202): main._house_watch_send({'id':'quill'},{'id':str(i)})
                self.assertLess(time.perf_counter()-start,.5)
                self.assertEqual(main._house_watch_queue.qsize(),200)
                self.assertEqual(main._house_watch_queue.get_nowait()[1]['id'],'2')
            finally: gate.set(); main._house_watch_sender_stop()

    def test_lanes_buttons_quiet_and_test(self):
        storage.save_house_ask(dict(id='quill',check_id='quill',state='open',opened_ts=time.time(),recipients=['quill']))
        member={'id':'quill','role':'parent','notify_service':'notify.testerson','notify_lanes':'all'}
        view={'id':'quill','state':'open','kind':'question','importance':'important','text':'Quill lamp?', 'buttons':[{'answer':'do','label':'Turn off Quill'}, {'answer':'always','label':'Always do this'}, {'answer':'not_now','label':'Not this time'}, {'answer':'never','label':"Don't ask again"}]}
        with patch.object(main,'send_push_with_actions') as push, patch.object(ha_api,'call_service') as ha, patch.object(main,'_public_origin',return_value=''), patch.object(family_digest,'in_member_quiet_hours',return_value=True):
            main._house_watch_deliver(member,view); push.assert_not_called()
            main._house_watch_deliver(member,{**view,'importance':'urgent'})
            self.assertEqual(len(push.call_args.args[3]),2); self.assertEqual(ha.call_count,1)
            data=push.call_args.args[4]; self.assertEqual(data['navigate_url'],'/app?card=house_ask&card_id=quill')
            self.assertEqual(len(data['action_posts']),2)
            for answer,post in data['action_posts'].items():
                self.assertEqual(post,{'url':'/api/house-watch/asks/quill/answer','body':{'answer':answer}})
            main._house_watch_deliver(member,{**view,'kind':'result','result':'Done.'})
            self.assertEqual(push.call_count,2)
            main._house_watch_deliver(member,{**view,'importance':'urgent','test':True})
            self.assertNotIn('action_posts',push.call_args.args[4])
            self.assertTrue(push.call_args.args[2].startswith('This is a test.'))
        with patch.object(main,'send_push_with_actions') as push, patch.object(ha_api,'call_service') as ha, patch.object(main,'_public_origin',return_value=''), patch.object(family_digest,'in_member_quiet_hours',return_value=False):
            main._house_watch_deliver({**member,'notify_lanes':'push'},view)
            ha.assert_not_called(); self.assertEqual(push.call_count,1)
            main._house_watch_deliver({**member,'notify_lanes':'ha'},view)
            self.assertEqual(ha.call_count,1); self.assertEqual(push.call_count,1)

if __name__=='__main__': unittest.main()
