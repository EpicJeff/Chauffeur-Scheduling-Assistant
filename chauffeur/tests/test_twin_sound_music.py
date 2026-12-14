"""Music mirroring HTTP contract, with every MA/HA operation replaced."""
import copy
import asyncio
import unittest
from unittest.mock import patch
from twin_sound_fake import TwinAvailability
from harness import check  # isolates data in TEMP before importing main
from fastapi.testclient import TestClient
import main
from services import ma_api, ha_api, storage, auth, twin_sound_music as music

ROOM = 'room-speaker'
TWIN = 'chauffeur-twin-test-device'
MEDIA = dict(uri='spotify:track:4demoTrackId0000000001', media_type='track',
             title='Test song', artist='Test artist', album='Test album', duration=298,
             source_id='Spotify', queue_item_id=None, elapsed_time=10.,
             elapsed_time_last_updated=1000.)


class Mirror(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.now = 1001.
        self.player = dict(playback_state='playing', current_media=copy.deepcopy(MEDIA))
        self.queue = dict(state='idle', current_item=None)
        self.twin = dict(state='idle', elapsed_time=0, elapsed_time_last_updated=1001.)
        self.search = {}
        self.providers = [dict(domain='spotify', instance_id='spotify--Demo1234')]
        self.room_pid = ROOM
        self.ma_players = []
        self.delay = .86
        self.refuse = False
        self.never_play = False
        self.twin_items = []
        self.availability = TwinAvailability()
        music._leases.clear()
        music._provider_cache = (0, {})
        music._player_cache = (0, [])
        storage.add_member(dict(id='mirror-adult', name='Test adult', role='parent'))
        self.headers = {'X-Member-Token': storage.create_member_token('mirror-adult')}
        self.client = TestClient(main.app)
        for obj, name, kwargs in [
                (auth, 'enforcing', dict(return_value=True)),
                (ma_api, 'token', dict(return_value='fake')),
                (ma_api, 'command', dict(side_effect=self.command)),
                (ha_api, 'get_state', dict(return_value={'attributes': {'mass_player_id': ROOM}})),
                (ha_api, 'get_states', dict(return_value=[])),
                (ha_api, 'get_entity_registry', dict(return_value=[])),
                (music, '_now', dict(side_effect=lambda: self.now)),
                (music, '_monotonic', dict(side_effect=lambda: self.now)),
                (music, '_sleep', dict(side_effect=self.sleep))]:
            p = patch.object(obj, name, **kwargs); p.start(); self.addCleanup(p.stop)

    def sleep(self, seconds):
        self.now += seconds

    def command(self, cmd, **args):
        self.calls.append((cmd, args))
        target = args.get('queue_id') or args.get('player_id')
        if target == self.room_pid:
            self.assertIn(cmd, ['players/get', 'player_queues/get'], 'room is read-only')
        elif target:
            self.assertEqual(target, TWIN, 'only a twin can be commanded')
        if cmd == 'players/get':
            return self.availability.read(self.now) if target == TWIN else copy.deepcopy(self.player)
        if cmd == 'providers': return self.providers
        if cmd == 'players/all': return self.ma_players
        if cmd == 'music/search': return self.search
        if cmd == 'player_queues/get': return copy.deepcopy(self.queue if target == self.room_pid else self.twin)
        if cmd == 'player_queues/clear':
            self.twin.pop('next_item', None)
            self.twin_items = []
        if cmd == 'player_queues/play_media':
            if self.refuse: return None
            if args.get('option') == 'replace_next':
                self.twin['next_item'] = {'media_item': {'uri': args['media']}}
                return {}
            self.now += self.delay
            item = {'media_item': {'uri': args['media']}}
            if args.get('option') == 'add':
                self.twin_items.append(item)
            else:
                self.twin_items = [item]
            self.twin.update(state='idle' if self.never_play or args.get('option') == 'add' else 'playing',
                             current_item=self.twin_items[0])
        if cmd == 'player_queues/play_index':
            if self.refuse: return None
            self.twin.update(state='idle' if self.never_play else 'playing',
                             current_item=self.twin_items[args['index']],
                             elapsed_time=args['seek_position'], elapsed_time_last_updated=self.now)
        if cmd == 'player_queues/seek':
            self.twin.update(elapsed_time=args['position'], elapsed_time_last_updated=self.now)
        if cmd == 'player_queues/pause': self.twin['state'] = 'paused'
        if cmd == 'player_queues/stop': self.twin['state'] = 'idle'
        if cmd == 'player_queues/play': self.twin['state'] = 'playing'
        return {}

    def room_next(self, uri='library://track/B'):
        self.queue.update(state='playing', next_item={'media_item': {'uri': uri}})

    def advance_twin(self):
        self.twin.update(state='playing', current_item=self.twin.pop('next_item'),
                         elapsed_time=0, elapsed_time_last_updated=self.now)
        self.twin_items = [self.twin['current_item']]

    def listen(self, **overrides):
        r = self.client.post('/api/house/sound/listen', headers=self.headers,
            json={'room': 'living', 'entity_id': 'media_player.living', 'twin_player_id': TWIN, **overrides})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def commands(self, name):
        return [a for c, a in self.calls if c == 'player_queues/' + name]

    def plain_speaker(self, name='Pool Lounge'):
        patcher = patch.object(ha_api, 'get_state', return_value={'attributes': {'friendly_name': name}})
        patcher.start(); self.addCleanup(patcher.stop)

    def test_empty_twin_record_requests_reconnect_without_starting(self):
        with patch.object(self.availability, 'read', return_value={}):
            self.assertEqual(self.listen(), {'state': 'pending', 'reason': 'reconnect'})
        self.assertFalse(self.commands('play_media'))
        self.assertFalse(self.commands('stop'))

    def test_empty_twin_record_can_attach_before_start(self):
        start = self.now
        with patch.object(self.availability, 'read', side_effect=lambda now:
                          {} if now < start + .5 else {'available': True}):
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertGreaterEqual(self.now - start, .5 + self.delay)
        self.assertTrue(self.commands('play_media'))

    def test_nonstarting_paths_do_not_wait_for_unavailable_twin(self):
        for state, media, expected in [
                ('paused', MEDIA, {'state': 'paused'}),
                ('idle', MEDIA, {'state': 'idle'}),
                ('playing', {}, {'reason': 'no_item'}),
                ('playing', {'uri': 'line-in', 'title': 'Unmatched'}, {'reason': 'no_match'})]:
            with self.subTest(state=state, expected=expected):
                music._leases.clear()
                self.player.update(playback_state=state, current_media=copy.deepcopy(media))
                self.availability.available = False
                self.calls.clear()
                with patch.object(music, '_sleep', side_effect=self.sleep) as sleep:
                    result = self.listen()
                    self.assertEqual({key: result.get(key) for key in expected}, expected)
                    sleep.assert_not_called()
                self.assertEqual(sum(cmd == 'players/get' and args.get('player_id') == TWIN
                                     for cmd, args in self.calls), 1)

    def test_same_track_does_not_wait_for_unavailable_twin(self):
        self.listen()
        self.availability.available = False
        self.calls.clear()
        with patch.object(music, '_sleep', side_effect=self.sleep) as sleep:
            self.assertEqual(self.listen()['state'], 'playing')
            sleep.assert_not_called()
        self.assertFalse(self.commands('play_media'))

    def pause_twin_then_resume_room(self):
        self.listen()
        self.player['playback_state'] = 'paused'
        self.assertEqual(self.listen()['state'], 'paused')
        self.assertEqual(self.twin['state'], 'paused')
        self.player['playback_state'] = 'playing'
        self.calls.clear()

    def refuse_pause(self, available):
        def command(cmd, **args):
            if cmd == 'player_queues/pause':
                self.calls.append((cmd, args))
                self.availability.available = available
                return None
            return self.command(cmd, **args)
        return patch.object(ma_api, 'command', side_effect=command)

    def test_refused_pause_unavailable_twin_stays_paused_and_expires_without_stop(self):
        for leased in [False, True]:
            with self.subTest(leased=leased):
                music._leases.clear()
                self.availability.available = True
                self.player['playback_state'] = 'playing'
                self.listen()
                if not leased:
                    music._leases.clear()
                self.player['playback_state'] = 'paused'
                self.calls.clear()
                with self.refuse_pause(False), \
                        patch.object(music, '_sleep', side_effect=self.sleep) as sleep, \
                        self.assertLogs(music._log, level='DEBUG') as logs:
                    self.assertEqual(self.listen(), dict(state='paused', title='Test song', artist='Test artist'))
                    self.assertIn('decision=same', logs.output[-1])
                    self.assertEqual(self.commands('pause'), [dict(queue_id=TWIN)])
                    lease = music._leases[TWIN]
                    self.assertTrue(lease['reconnect'])
                    # A later paused answer must retain the abandoned-attachment flag.
                    self.assertEqual(self.twin['state'], 'playing', 'refusal leaves a stale playing queue')
                    self.calls.clear()
                    self.now += 10
                    self.assertEqual(self.listen()['state'], 'paused')
                    self.assertTrue(lease['reconnect'])
                    self.assertFalse(self.commands('pause'))
                    self.assertEqual(sum(cmd == 'players/get' and args.get('player_id') == TWIN
                                         for cmd, args in self.calls), 1)
                    sleep.assert_not_called()
                self.assertFalse(self.commands('stop'))
                self.now = lease['until'] + 1
                music.expire_leases()
                self.assertFalse(self.commands('stop'))
                self.assertNotIn(TWIN, music._leases)

    def test_refused_pause_unavailable_twin_resume_waits_then_reconnects(self):
        self.listen()
        self.player['playback_state'] = 'paused'
        with self.refuse_pause(False):
            self.assertEqual(self.listen()['state'], 'paused')
        self.assertEqual(self.twin['state'], 'playing', 'refusal leaves a stale playing queue')
        self.player['playback_state'] = 'playing'
        self.calls.clear()
        with patch.object(music, '_sleep', side_effect=self.sleep) as sleep:
            self.assertEqual(self.listen(), {'state': 'pending', 'reason': 'reconnect'})
        self.assertEqual(sleep.call_args_list, [unittest.mock.call(.25)] * 12)
        self.assertFalse(self.commands('play'))
        self.assertFalse(self.commands('play_media'))
        self.assertFalse(self.commands('stop'))
        self.assertTrue(music._leases[TWIN]['reconnect'])
        # Once attached and playing again, normal lease cleanup must resume.
        self.availability.available = True
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertNotIn('reconnect', music._leases[TWIN])
        self.now += 61
        music.expire_leases()
        self.assertEqual(self.commands('stop'), [dict(queue_id=TWIN)])

    def test_refused_pause_boundary_resume_waits_then_reconnects(self):
        for setup in [self.room_ahead_at_boundary, self.twin_ahead_at_boundary]:
            with self.subTest(boundary=setup.__name__):
                self.availability.available = True
                self.player['playback_state'] = 'playing'
                music._leases.clear()
                lease = setup()
                self.player['playback_state'] = 'paused'
                with self.refuse_pause(False):
                    self.assertEqual(self.listen()['state'], 'paused')
                self.assertEqual(self.twin['state'], 'playing')
                self.assertTrue(lease['reconnect'])
                self.player['playback_state'] = 'playing'
                self.calls.clear()
                with patch.object(music, '_sleep', side_effect=self.sleep) as sleep, \
                        self.assertLogs(music._log, level='DEBUG') as logs:
                    self.assertEqual(self.listen(), {'state': 'pending', 'reason': 'reconnect'})
                self.assertEqual(sleep.call_args_list, [unittest.mock.call(.25)] * 12)
                self.assertEqual([r.getMessage().split('decision=')[-1] for r in logs.records], ['reconnect'])
                self.assertNotIn('boundary_wait', lease)
                self.assertNotIn('ahead_wait', lease)
                self.assertTrue(lease['reconnect'])
                self.assertFalse(self.commands('play_media'))
                self.assertFalse(self.commands('stop'))
                self.now = lease['until'] + 1
                music.expire_leases()
                self.assertFalse(self.commands('stop'))
                self.assertNotIn(TWIN, music._leases)

    def test_refused_pause_boundary_resume_attaches_during_wait_then_starts(self):
        lease = self.room_ahead_at_boundary()
        self.player['playback_state'] = 'paused'
        with self.refuse_pause(False):
            self.assertEqual(self.listen()['state'], 'paused')
        self.assertTrue(lease['reconnect'])
        self.player['playback_state'] = 'playing'
        self.availability.attach_at = self.now + .5
        self.calls.clear()

        def attach(seconds):
            self.sleep(seconds)
            if self.now >= self.availability.attach_at:
                # A rebuilt player attaches with an idle queue.
                self.twin['state'] = 'idle'

        with patch.object(music, '_sleep', side_effect=attach) as sleep, \
                self.assertLogs(music._log, level='DEBUG') as logs:
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(sleep.call_args_list, [unittest.mock.call(.25)] * 2)
        self.assertEqual([r.getMessage().split('decision=')[-1] for r in logs.records], ['start'])
        self.assertEqual(self.commands('clear'), [dict(queue_id=TWIN)])
        self.assertEqual(self.commands('play_media')[0],
                         dict(queue_id=TWIN, media='library://track/B', option='add', timeout=5))
        self.assertEqual(len(self.commands('play_index')), 1)
        self.assertNotIn('reconnect', lease)
        self.assertFalse(self.commands('stop'))
        self.now = lease['until'] + 1
        music.expire_leases()
        self.assertEqual(self.commands('stop'), [dict(queue_id=TWIN)])

    def test_refused_pause_available_or_unknown_twin_still_stops(self):
        for available in [True, None]:
            with self.subTest(available=available):
                self.availability.available = True
                self.player['playback_state'] = 'playing'
                self.listen()
                self.player['playback_state'] = 'paused'
                self.calls.clear()
                with self.refuse_pause(available), \
                        patch.object(music, '_sleep', side_effect=self.sleep) as sleep:
                    self.assertEqual(self.listen(), {'state': 'unavailable', 'reason': 'refused'})
                    sleep.assert_not_called()
                self.assertEqual(self.commands('stop'), [dict(queue_id=TWIN)])
                self.assertNotIn(TWIN, music._leases)

    def test_unavailable_paused_twin_resume_waits_then_reconnects_without_stop(self):
        self.pause_twin_then_resume_room()
        self.availability.available = False
        original = self.command
        def refuse_play(cmd, **args):
            if cmd == 'player_queues/play':
                self.calls.append((cmd, args))
                return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=refuse_play), \
                patch.object(music, '_sleep', side_effect=self.sleep) as sleep:
            self.assertEqual(self.listen(), {'state': 'pending', 'reason': 'reconnect'})
        self.assertEqual(sleep.call_count, 12)
        self.assertFalse(self.commands('play'))
        self.assertFalse(self.commands('stop'))
        self.assertTrue(music._leases[TWIN]['reconnect'])

    def test_unavailable_paused_twin_attaches_during_wait_then_resumes(self):
        self.pause_twin_then_resume_room()
        self.availability.available = False
        self.availability.attach_at = self.now + .5
        with patch.object(music, '_sleep', side_effect=self.sleep) as sleep:
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(self.commands('play'), [dict(queue_id=TWIN)])
        self.assertFalse(self.commands('play_media'))
        self.assertFalse(self.commands('stop'))

    def test_resume_play_refusal_reconnects_only_when_attachment_is_lost(self):
        for available in [False, True, None]:
            with self.subTest(available=available):
                self.availability.available = True
                self.pause_twin_then_resume_room()
                original = self.command
                def refuse_play(cmd, **args):
                    if cmd == 'player_queues/play':
                        self.calls.append((cmd, args))
                        self.availability.available = available
                        return None
                    return original(cmd, **args)
                with patch.object(ma_api, 'command', side_effect=refuse_play):
                    expected = ({'state': 'pending', 'reason': 'reconnect'} if available is False
                                else {'state': 'unavailable', 'reason': 'refused'})
                    self.assertEqual(self.listen(), expected)
                self.assertEqual(bool(self.commands('stop')), available is not False)

    def test_expired_boundary_wait_survives_attach_retry(self):
        for key, setup in [('ahead_wait', self.twin_ahead_at_boundary),
                           ('boundary_wait', self.room_ahead_at_boundary)]:
            with self.subTest(key=key):
                self.availability.available = True
                self.availability.attach_at = None
                music._leases.clear()
                self.player = dict(playback_state='playing', current_media=copy.deepcopy(MEDIA))
                self.queue = dict(state='idle', current_item=None)
                self.twin = dict(state='idle', elapsed_time=0, elapsed_time_last_updated=self.now)
                self.twin_items = []
                lease = setup()
                self.listen()
                self.assertIn(key, lease)
                self.now += 7
                self.availability.available = False
                self.availability.attach_at = self.now + .5
                self.calls.clear()
                self.assertEqual(self.listen()['state'], 'playing')
                self.assertTrue(self.commands('clear'), 'expired wait must not restart after attach')
                self.assertTrue(self.commands('play_media'))
                self.assertNotIn(key, lease)

    def test_attach_wait_revalidates_room_before_start(self):
        self.availability.available = False
        def sleep(seconds):
            self.sleep(seconds)
            self.availability.available = True
            self.player['playback_state'] = 'paused'
        with patch.object(music, '_sleep', side_effect=sleep):
            self.assertEqual(self.listen()['state'], 'paused')
        self.assertFalse(self.commands('play_media'))

    def test_refused_clear_reads_availability_only_once_after_refusal(self):
        self.twin['current_item'] = {'media_item': {'uri': 'library://track/old'}}
        original = self.command
        def refuse(cmd, **args):
            if cmd == 'player_queues/clear':
                self.calls.append((cmd, args))
                return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=refuse):
            self.assertEqual(self.listen()['reason'], 'refused')
        clear_index = next(i for i, (cmd, _) in enumerate(self.calls) if cmd == 'player_queues/clear')
        self.assertEqual(sum(cmd == 'players/get' and args.get('player_id') == TWIN
                             for cmd, args in self.calls[clear_index + 1:]), 1)

    def test_unavailable_twin_waits_outside_lock_then_requests_reconnect(self):
        self.availability.available = False
        class RecordingLock:
            held = False
            def __enter__(lock): lock.held = True
            def __exit__(lock, *args): lock.held = False
        lock = RecordingLock()
        sleeps = []
        def sleep(seconds):
            self.assertFalse(lock.held, 'attach polling must not block other leases')
            sleeps.append(seconds)
            self.sleep(seconds)
        with patch.object(music, '_lock', lock), patch.object(music, '_sleep', side_effect=sleep):
            with self.assertLogs(music._log, level='DEBUG') as logs:
                self.assertEqual(self.listen(), {'state': 'pending', 'reason': 'reconnect'})
        self.assertIn('decision=reconnect', logs.output[-1])
        self.assertEqual(sleeps, [.25] * 12)
        self.assertFalse(self.commands('play_media'))
        self.assertFalse(self.commands('stop'))
        self.assertGreater(music._leases[TWIN]['until'], self.now)
        # An abandoned unavailable connection must not cause endless refused stops.
        self.now += 61
        music.expire_leases()
        self.assertFalse(self.commands('stop'))

    def test_fresh_twin_attach_waits_then_starts(self):
        self.availability.available = False
        self.availability.attach_at = self.now + .5
        start = self.now
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertGreaterEqual(self.now - start, .5 + self.delay)
        self.assertTrue(self.commands('play_media'))
        self.assertFalse(self.commands('stop'))

    def test_failed_availability_read_keeps_start_behavior(self):
        self.availability.available = None
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertTrue(self.commands('play_media'))

    def test_start_refusals_request_reconnect_only_when_twin_is_unavailable(self):
        for changing in [False, True]:
            for refused in ['play_media', 'play_index', 'clear']:
                with self.subTest(changing=changing, refused=refused):
                    music._leases.clear()
                    self.availability.available = True
                    self.twin = dict(state='idle')
                    if changing:
                        self.player['current_media']['uri'] = 'library://track/A'
                        self.listen()
                    elif refused == 'clear':
                        # A failed clear only refuses when a queue item exists.
                        self.twin['current_item'] = {'media_item': {'uri': 'library://track/old'}}
                    self.player['current_media']['uri'] = 'library://track/new'
                    original = self.command
                    def refuse(cmd, **args):
                        if cmd == 'player_queues/' + refused:
                            self.calls.append((cmd, args))
                            self.availability.available = False
                            return None
                        return original(cmd, **args)
                    self.calls.clear()
                    with patch.object(ma_api, 'command', side_effect=refuse):
                        self.assertEqual(self.listen(), {'state': 'pending', 'reason': 'reconnect'})
                    self.assertFalse(self.commands('stop'))
                    self.assertGreater(music._leases[TWIN]['until'], self.now)

    def test_available_refusal_retains_refused_status(self):
        self.refuse = True
        self.assertEqual(self.listen(), {'state': 'unavailable', 'reason': 'refused'})

    def test_boundary_position_push_holds_last_status_then_seek_back_restarts(self):
        lease = self.twin_ahead_at_boundary(position=199)
        previous = dict(lease['status'])
        self.player['current_media']['title'] = 'Delayed title push'
        with self.assertLogs(music._log, level='DEBUG') as logs:
            self.assertEqual(self.listen(), previous)
        self.assertIn('decision=hold', logs.output[-1])
        self.assertFalse(self.commands('play_media'))
        self.now += 10
        self.player['current_media'].update(elapsed_time=5, elapsed_time_last_updated=self.now)
        self.assert_twin_ahead_restarts_room(lease)

    def test_boundary_room_uri_alias_does_not_restart_queued_next_song(self):
        for position in [198, 199, 201]:
            with self.subTest(position=position):
                lease = self.twin_ahead_at_boundary(position=position)
                # MA can replace the old provider URI with its library identity
                # before the room's title/position catches up to the twin.
                self.queue['current_item'] = {'media_item': {'uri': 'library://track/old-alias'}}
                self.assertEqual(self.listen(), lease['status'])
                for cmd in ['clear', 'play_media', 'play_index', 'seek', 'stop']:
                    self.assertFalse(self.commands(cmd), cmd)
                self.now += 10
                self.player['current_media'].update(elapsed_time=5, elapsed_time_last_updated=self.now)
                self.listen()
                self.assertEqual(self.commands('play_media')[0]['media'], 'library://track/old-alias')

    def test_radio_starts_once_without_seek_or_stop(self):
        self.room_next()
        self.player['current_media'].update(uri='library://radio/demo', duration=None)
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('play_media')[-1]['option'], 'replace')
        self.listen(); self.twin['elapsed_time'] += 50; self.listen()
        for command in ['clear', 'play_index', 'seek', 'stop']:
            self.assertFalse(self.commands(command))
        self.assertFalse(any(a['option'] == 'replace_next' for a in self.commands('play_media')))

    def test_next_item_start_renewal_change_and_removal(self):
        self.room_next()
        self.listen()
        writes = [(c.rsplit('/', 1)[1], a) for c, a in self.calls
                  if c.startswith('player_queues/') and not c.endswith('/get')]
        self.assertEqual([c for c, _ in writes],
                         ['dont_stop_the_music', 'clear', 'play_media', 'play_index', 'play_media'])
        self.assertEqual(writes[-1][1], dict(queue_id=TWIN, media='library://track/B', option='replace_next', timeout=5))
        self.assertEqual(self.twin['next_item']['media_item']['uri'], 'library://track/B')
        self.assertEqual(music._leases[TWIN]['next'], 'library://track/B')
        self.calls.clear(); self.listen()
        self.assertFalse(self.commands('play_media'))
        self.room_next('library://track/C'); self.listen()
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://track/C', option='replace_next', timeout=5)])
        self.assertEqual(music._leases[TWIN]['next'], 'library://track/C')
        self.queue['next_item'] = None; self.calls.clear(); self.listen()
        self.assertFalse(self.commands('play_media'))
        self.assertIsNone(music._leases[TWIN]['next'])

    def test_next_item_resolves_only_direct_uris_without_search(self):
        self.player['current_media']['uri'] = 'library://track/A'
        for item, expected in [
                ({'media_item': {'uri': 'spotify:track:next'}}, 'spotify--Demo1234://track/next'),
                ({'uri': 'library://track/fallback'}, 'library://track/fallback'),
                ({'media_item': {'uri': ''}, 'uri': 'tidal--demo://track/next'}, 'tidal--demo://track/next'),
                ({'media_item': {'uri': 'https://demo.invalid/song', 'name': 'Song'}}, None),
                ({'uri': 'spotify:album:demo', 'name': 'Album'}, None)]:
            with self.subTest(item=item):
                self.queue.update(state='playing', next_item=item); self.calls.clear()
                self.listen()
                following = [a['media'] for a in self.commands('play_media') if a['option'] == 'replace_next']
                self.assertEqual(following, [expected] if expected else [])
                self.assertFalse(any(c == 'music/search' for c, _ in self.calls))
        self.queue.update(state='idle', next_item={'uri': 'library://track/stale'})
        self.calls.clear(); self.listen()
        self.assertFalse(self.commands('play_media'))
        self.assertIsNone(music._leases[TWIN]['next'])

    def test_next_item_failures_keep_lease_and_retry(self):
        self.listen(); self.room_next()
        lease = music._leases[TWIN]; original = self.command
        for error in [None, RuntimeError('offline')]:
            with self.subTest(error=error):
                self.room_next('library://track/' + str(error)); self.calls.clear()
                def fail(cmd, **args):
                    if cmd == 'player_queues/play_media' and args.get('option') == 'replace_next':
                        self.calls.append((cmd, args))
                        if error: raise error
                        return None
                    return original(cmd, **args)
                with patch.object(ma_api, 'command', side_effect=fail):
                    self.now += 10
                    self.assertEqual(self.listen()['state'], 'playing')
                self.assertIs(music._leases[TWIN], lease)
                self.assertAlmostEqual(lease['until'], self.now + 60)
                self.assertNotEqual(lease.get('next'), self.queue['next_item']['media_item']['uri'])
                self.assertFalse(self.commands('stop'))
                self.calls.clear(); self.listen()
                self.assertEqual(self.commands('play_media'), [dict(queue_id=TWIN,
                    media=self.queue['next_item']['media_item']['uri'], option='replace_next', timeout=5)])

    def test_paused_renewal_updates_next_without_restarting_current(self):
        self.room_next(); self.listen()
        self.player['playback_state'] = 'paused'
        self.room_next('library://track/C')
        self.queue['state'] = 'paused'; self.calls.clear()
        self.assertEqual(self.listen()['state'], 'paused')
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://track/C', option='replace_next', timeout=5)])
        self.assertEqual(len(self.commands('pause')), 1)
        for cmd in ['clear', 'play_index', 'seek', 'stop']:
            self.assertFalse(self.commands(cmd))
        self.calls.clear(); self.listen()
        self.assertFalse(self.commands('play_media'))

    def test_next_item_refused_at_start_does_not_fail_start_and_is_retried(self):
        self.room_next(); original = self.command
        def refuse_next(cmd, **args):
            if cmd == 'player_queues/play_media' and args.get('option') == 'replace_next':
                self.calls.append((cmd, args)); return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=refuse_next):
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertIsNone(music._leases[TWIN].get('next'))
        self.assertFalse(self.commands('stop'))
        self.calls.clear(); self.listen()
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://track/B', option='replace_next', timeout=5)])

    def test_natural_advance_does_not_restart_or_seek_and_remeasures_offset(self):
        self.room_next(); self.listen(); self.listen()
        music._leases[TWIN]['offset'] = 12  # old track's offset must not carry across
        self.advance_twin()
        self.queue.update(current_item=copy.deepcopy(self.twin['current_item']))
        self.room_next('library://track/C')
        self.player['current_media'].update(uri='library://track/B', title='Song B',
                                           elapsed_time=0, elapsed_time_last_updated=self.now)
        self.calls.clear()
        self.assertEqual(self.listen()['title'], 'Song B')
        for cmd in ['clear', 'play_media', 'play_index', 'seek', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)
        self.assertEqual(music._leases[TWIN]['uri'], 'library://track/B')
        self.assertIsNone(music._leases[TWIN]['offset'])
        self.twin['elapsed_time'] = 2; self.listen()
        self.assertAlmostEqual(music._leases[TWIN]['offset'], 2)
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://track/C', option='replace_next', timeout=5)])
        self.assertFalse(self.commands('seek'))

    def test_twin_ahead_of_room_waits_for_room_before_remeasuring(self):
        self.player['current_media'].update(uri='library://track/A', duration=200)
        self.room_next(); self.listen(); self.listen()
        lease = music._leases[TWIN]
        before = {key: lease[key] for key in ('uri', 'next', 'offset')}
        self.assertIsNotNone(before['offset'])
        self.now += 10
        self.advance_twin()
        self.player['current_media'].update(elapsed_time=198.5, elapsed_time_last_updated=self.now)
        self.calls.clear()
        self.assertEqual(self.listen()['state'], 'playing')
        for cmd in ['clear', 'play_media', 'play_index', 'play', 'seek', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)
        self.assertEqual({key: lease[key] for key in before}, before)
        self.assertAlmostEqual(lease['until'], self.now + 60)
        self.queue['current_item'] = copy.deepcopy(self.twin['current_item'])
        self.room_next('library://track/C')
        self.player['current_media'].update(uri='library://track/B', title='Song B',
                                           elapsed_time=0, elapsed_time_last_updated=self.now)
        self.assertEqual(self.listen()['title'], 'Song B')
        self.assertEqual(lease['uri'], 'library://track/B')
        self.assertIsNone(lease['next'])
        self.assertIsNone(lease['offset'])
        for cmd in ['clear', 'play_media', 'play_index', 'play', 'seek', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)
        self.twin['elapsed_time'] = 2
        self.listen()
        self.assertAlmostEqual(lease['offset'], 2)
        self.assertEqual([a['media'] for a in self.commands('play_media')], ['library://track/C'])
        self.assertFalse(self.commands('seek'))

    def twin_ahead_at_boundary(self, position=198.5, duration_source='media'):
        music._leases.clear()
        self.queue = dict(state='idle', current_item=None)
        self.twin = dict(state='idle', elapsed_time=0, elapsed_time_last_updated=self.now)
        self.twin_items = []
        self.player['current_media'].update(uri='library://track/A', duration=200)
        self.room_next(); self.listen(); self.listen(); self.advance_twin()
        self.player['current_media'].update(elapsed_time=position, elapsed_time_last_updated=self.now)
        if duration_source != 'media':
            self.player['current_media'].pop('duration')
            item = {'media_item': {'uri': 'library://track/A'}}
            (item if duration_source == 'item' else item['media_item'])['duration'] = 200
            self.queue['current_item'] = item
        self.calls.clear()
        return music._leases[TWIN]

    def assert_twin_ahead_restarts_room(self, lease):
        expected_position = round(music.live_position(self.player['current_media'], 'playing') + lease['latency'])
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('clear'), [dict(queue_id=TWIN)])
        self.assertEqual(self.commands('play_media')[0],
                         dict(queue_id=TWIN, media='library://track/A', option='add', timeout=5))
        self.assertEqual(self.commands('play_index'),
                         [dict(queue_id=TWIN, index=0, seek_position=expected_position)])
        self.assertEqual(self.twin['current_item']['media_item']['uri'], 'library://track/A')
        self.assertFalse(self.commands('seek')); self.assertFalse(self.commands('stop'))
        self.assertNotIn('ahead_wait', lease)

    def test_twin_ahead_room_jumps_back_restarts_at_live_position(self):
        lease = self.twin_ahead_at_boundary(position=5)
        lease['ahead_wait'] = self.now - 1
        self.assert_twin_ahead_restarts_room(lease)

    def test_twin_ahead_room_jumps_back_failed_clear_stays_pending(self):
        lease = self.twin_ahead_at_boundary(position=5)
        original = self.command
        def fail_clear(cmd, **args):
            if cmd == 'player_queues/clear':
                self.calls.append((cmd, args)); return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail_clear):
            self.assertEqual(self.listen()['state'], 'pending')
        self.assertIs(music._leases.get(TWIN), lease)
        for cmd in ['play_media', 'play_index', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)
        self.calls.clear()
        self.assert_twin_ahead_restarts_room(lease)

    def test_twin_ahead_room_jumps_back_failed_play_media_stays_pending(self):
        lease = self.twin_ahead_at_boundary(position=5)
        lease['ahead_wait'] = self.now - 1
        original = self.command
        def fail_play(cmd, **args):
            if cmd == 'player_queues/play_media':
                self.calls.append((cmd, args)); return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail_play):
            self.assertEqual(self.listen()['state'], 'pending')
        self.assertIs(music._leases.get(TWIN), lease)
        self.assertEqual(lease['next'], 'library://track/B')
        for cmd in ['play_index', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)
        self.calls.clear()
        self.assert_twin_ahead_restarts_room(lease)

    def test_twin_ahead_near_end_waits_without_commands(self):
        lease = self.twin_ahead_at_boundary()
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(lease.get('ahead_wait'), self.now)
        self.assertTrue(all(c in ('players/get', 'player_queues/get') for c, _ in self.calls))

    def test_twin_ahead_near_end_wait_uses_room_queue_duration(self):
        for source in ['item', 'media_item']:
            with self.subTest(source=source):
                lease = self.twin_ahead_at_boundary(duration_source=source)
                self.assertEqual(self.listen()['state'], 'playing')
                self.assertEqual(lease.get('ahead_wait'), self.now)
                self.assertTrue(all(c in ('players/get', 'player_queues/get') for c, _ in self.calls))

    def test_twin_ahead_stall_restarts_after_six_seconds(self):
        lease = self.twin_ahead_at_boundary()
        self.listen(); first_wait = self.now
        self.now += 6; self.listen()
        self.assertFalse(self.commands('clear'))
        self.assertEqual(lease.get('ahead_wait'), first_wait)
        self.now += 1
        self.assert_twin_ahead_restarts_room(lease)

    def test_twin_ahead_unknown_duration_does_not_wait(self):
        lease = self.twin_ahead_at_boundary()
        self.player['current_media'].pop('duration')
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://track/A', option='replace', timeout=5)])
        self.assertFalse(self.commands('seek'))
        self.assertNotIn('ahead_wait', lease)

    def test_twin_ahead_wait_clears_when_room_catches_up(self):
        lease = self.twin_ahead_at_boundary()
        lease['ahead_wait'] = self.now - 1
        self.queue['current_item'] = copy.deepcopy(self.twin['current_item'])
        self.player['current_media']['uri'] = 'library://track/B'
        self.listen()
        self.assertNotIn('ahead_wait', lease)

    def test_room_ahead_wait_clears_stale_twin_ahead_wait(self):
        lease = self.room_ahead_at_boundary()
        lease['ahead_wait'] = self.now - 1
        self.listen()
        self.assertNotIn('ahead_wait', lease)

    def test_idle_twin_on_new_room_song_starts_and_queues_next(self):
        self.room_next(); self.listen(); self.advance_twin()
        self.twin['state'] = 'idle'
        self.queue['current_item'] = copy.deepcopy(self.twin['current_item'])
        self.room_next('library://track/C')
        self.player['current_media'].update(uri='library://track/B', elapsed_time=0,
                                           elapsed_time_last_updated=self.now)
        self.calls.clear()
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual([a['option'] for a in self.commands('play_media')], ['add', 'replace_next'])
        self.assertEqual(self.twin['next_item']['media_item']['uri'], 'library://track/C')

    def test_pause_during_pending_start_clears_starting_and_waits(self):
        self.never_play = True
        self.assertEqual(self.listen()['state'], 'pending')
        lease = music._leases[TWIN]; latency = lease['latency']
        self.assertIn('starting', lease)
        lease.update(ahead_wait=self.now - 1, boundary_wait=self.now - 1)
        self.player['playback_state'] = 'paused'; self.twin['state'] = 'playing'
        self.assertEqual(self.listen()['state'], 'paused')
        for key in ['starting', 'ahead_wait', 'boundary_wait']:
            self.assertNotIn(key, lease)
        self.now += 10; self.player['playback_state'] = 'playing'
        self.listen(); self.listen()
        self.assertEqual(lease['latency'], latency)

    def test_duplicate_provider_next_item_is_skipped(self):
        uri = 'spotify:track:duplicate'
        self.player['current_media']['uri'] = uri
        self.queue['current_item'] = {'media_item': {'uri': uri}}
        self.room_next(uri)
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertFalse(any(a['option'] == 'replace_next' for a in self.commands('play_media')))
        self.assertIsNone(music._leases[TWIN]['next'])

    def test_next_equal_to_lease_without_room_current_item_is_skipped(self):
        self.listen()
        self.room_next(music._leases[TWIN]['uri'])
        self.calls.clear()
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertFalse(self.commands('play_media'))
        self.assertIsNone(music._leases[TWIN]['next'])

    def test_song_change_failed_clear_keeps_old_lease_pending_and_retries(self):
        self.player['current_media']['uri'] = 'library://track/A'
        self.listen(); lease = music._leases[TWIN]
        self.player['current_media']['uri'] = 'library://track/B'
        self.calls.clear(); original = self.command
        def fail_clear(cmd, **args):
            if cmd == 'player_queues/clear':
                self.calls.append((cmd, args)); return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail_clear):
            self.assertEqual(self.listen()['state'], 'pending')
        self.assertEqual(lease['uri'], 'library://track/A')
        self.assertEqual(self.twin['current_item']['media_item']['uri'], 'library://track/A')
        for cmd in ['play_media', 'play_index', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(lease['uri'], 'library://track/B')
        self.assertEqual(self.twin['current_item']['media_item']['uri'], 'library://track/B')

    def room_ahead_at_boundary(self, remaining=.3, state='playing', duration_source='item'):
        self.player['current_media'].update(uri='library://track/A', duration=151)
        self.room_next(); self.listen(); self.listen()
        lease = music._leases[TWIN]
        self.twin.update(state=state, elapsed_time=151 - remaining,
                         elapsed_time_last_updated=self.now)
        item = self.twin['current_item']
        (item if duration_source == 'item' else item['media_item'])['duration'] = 151
        self.queue['current_item'] = copy.deepcopy(self.twin['next_item'])
        self.room_next('library://track/C')
        self.player['current_media'].update(uri='library://track/B', title='Song B',
                                           elapsed_time=0, elapsed_time_last_updated=self.now)
        self.calls.clear()
        return lease

    def assert_room_ahead_waits_then_advances(self, source):
        lease = self.room_ahead_at_boundary(duration_source=source)
        before = {key: lease[key] for key in ('uri', 'next', 'offset')}
        self.now += .1
        self.assertEqual(self.listen()['title'], 'Song B')
        self.assertEqual({key: lease[key] for key in before}, before)
        self.assertEqual(lease['boundary_wait'], self.now)
        self.assertAlmostEqual(lease['until'], self.now + 60)
        self.assertTrue(all(c in ('players/get', 'player_queues/get') for c, _ in self.calls))
        self.advance_twin()
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(lease['uri'], 'library://track/B')
        self.assertIsNone(lease['next'])
        self.assertIsNone(lease['offset'])
        self.assertNotIn('boundary_wait', lease)
        self.assertTrue(all(c in ('players/get', 'player_queues/get') for c, _ in self.calls))
        self.twin['elapsed_time'] = 2
        self.listen()
        self.assertAlmostEqual(lease['offset'], 1.9)
        self.assertEqual([a['media'] for a in self.commands('play_media')], ['library://track/C'])
        self.assertFalse(self.commands('seek'))

    def test_room_ahead_waits_for_twin_then_advances_without_commands(self):
        self.assert_room_ahead_waits_then_advances('item')

    def test_room_ahead_uses_media_item_duration_to_wait(self):
        self.assert_room_ahead_waits_then_advances('media_item')

    def assert_boundary_restart(self, lease):
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('clear'), [dict(queue_id=TWIN)])
        self.assertEqual(self.commands('play_media')[0],
                         dict(queue_id=TWIN, media='library://track/B', option='add', timeout=5))
        self.assertEqual(len(self.commands('play_index')), 1)
        self.assertEqual(lease['uri'], 'library://track/B')
        self.assertNotIn('boundary_wait', lease)

    def test_room_ahead_with_twenty_seconds_left_restarts_and_clears_wait(self):
        lease = self.room_ahead_at_boundary(remaining=20)
        lease['boundary_wait'] = self.now - 1  # A previous boundary wait no longer applies.
        self.assert_boundary_restart(lease)

    def test_room_ahead_boundary_stall_restarts_after_six_seconds(self):
        lease = self.room_ahead_at_boundary()
        self.listen()
        self.assertFalse(self.commands('clear'))
        first_wait = lease['boundary_wait']
        self.now += 6
        self.twin['elapsed_time_last_updated'] = self.now  # Queue remains stuck at 150.7.
        self.listen()
        self.assertFalse(self.commands('clear'))
        self.assertEqual(lease['boundary_wait'], first_wait)
        self.now += 1
        self.twin['elapsed_time_last_updated'] = self.now
        self.assert_boundary_restart(lease)

    def test_room_ahead_paused_twin_restarts_and_clears_wait(self):
        lease = self.room_ahead_at_boundary(state='paused')
        lease['boundary_wait'] = self.now - 1
        self.assert_boundary_restart(lease)

    def test_room_ahead_idle_twin_restarts_and_clears_wait(self):
        lease = self.room_ahead_at_boundary(state='idle')
        lease['boundary_wait'] = self.now - 1
        self.assert_boundary_restart(lease)

    def test_room_ahead_without_twin_duration_restarts_and_clears_wait(self):
        lease = self.room_ahead_at_boundary()
        self.twin['current_item'].pop('duration')
        lease['boundary_wait'] = self.now - 1
        self.assert_boundary_restart(lease)

    def assert_stale_next_item_is_skipped(self, current):
        self.player['current_media']['uri'] = 'library://track/12'
        self.queue['current_item'] = current
        self.room_next('library://track/12')
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertFalse(any(a['option'] == 'replace_next' for a in self.commands('play_media')))
        self.assertIsNone(music._leases[TWIN]['next'])

    def test_stale_next_item_equal_to_room_current_is_skipped(self):
        self.assert_stale_next_item_is_skipped({'media_item': {'uri': 'library://track/12'}})

    def test_stale_next_item_equal_to_room_current_uri_fallback_is_skipped(self):
        self.assert_stale_next_item_is_skipped({'uri': 'library://track/12'})

    def test_twin_ahead_of_room_restarts_when_room_skips_to_third_song(self):
        self.player['current_media'].update(uri='library://track/A', duration=200)
        self.room_next(); self.listen(); self.listen()
        self.advance_twin()
        self.queue.update(current_item={'media_item': {'uri': 'library://track/C'}}, next_item=None)
        self.player['current_media'].update(uri='library://track/C', title='Song C',
                                           elapsed_time=0, elapsed_time_last_updated=self.now)
        self.calls.clear()
        status = self.listen()
        self.assertEqual(status['state'], 'playing')
        self.assertEqual(status['title'], 'Song C')
        writes = [(c.rsplit('/', 1)[1], a) for c, a in self.calls
                  if c.startswith('player_queues/') and not c.endswith('/get')]
        self.assertEqual(writes, [
            ('clear', dict(queue_id=TWIN)),
            ('play_media', dict(queue_id=TWIN, media='library://track/C', option='add', timeout=5)),
            ('play_index', dict(queue_id=TWIN, index=0, seek_position=1)),
        ])
        self.assertEqual(self.twin['current_item']['media_item']['uri'], 'library://track/C')
        self.assertEqual(music._leases[TWIN]['uri'], 'library://track/C')

    def test_idle_twin_ahead_of_room_restarts_leased_song(self):
        self.player['current_media'].update(uri='library://track/A', duration=200)
        self.room_next(); self.listen(); self.listen()
        self.advance_twin()
        self.twin['state'] = 'idle'
        self.player['current_media'].update(elapsed_time=12, elapsed_time_last_updated=self.now)
        self.calls.clear()
        self.assertEqual(self.listen()['state'], 'playing')
        writes = [(c.rsplit('/', 1)[1], a) for c, a in self.calls
                  if c.startswith('player_queues/') and not c.endswith('/get')]
        self.assertEqual(writes, [
            ('clear', dict(queue_id=TWIN)),
            ('play_media', dict(queue_id=TWIN, media='library://track/A', option='add', timeout=5)),
            ('play_index', dict(queue_id=TWIN, index=0, seek_position=13)),
            ('play_media', dict(queue_id=TWIN, media='library://track/B', option='replace_next', timeout=5)),
        ])
        self.assertEqual(self.twin['state'], 'playing')
        self.assertEqual(self.twin['current_item']['media_item']['uri'], 'library://track/A')
        self.assertEqual(music._leases[TWIN]['uri'], 'library://track/A')

    def test_paused_idle_twin_keeps_lease_without_queueing_next(self):
        self.listen(); lease = music._leases[TWIN]
        self.player['playback_state'] = 'paused'
        self.twin.update(state='idle', current_item=None)
        self.room_next(); self.queue['state'] = 'paused'
        self.now += 10; self.calls.clear()
        self.assertEqual(self.listen()['state'], 'paused')
        self.assertIs(music._leases[TWIN], lease)
        self.assertAlmostEqual(lease['until'], self.now + 60)
        for cmd in ['play_media', 'play_index', 'play', 'pause', 'seek', 'stop']:
            self.assertFalse(self.commands(cmd), cmd)

    def test_paused_room_queue_failure_still_answers_and_renews(self):
        self.listen(); lease = music._leases[TWIN]; original = self.command
        self.player['playback_state'] = 'paused'
        for error in [None, RuntimeError('offline')]:
            with self.subTest(error=error):
                self.twin['state'] = 'playing'
                self.now += 10; self.calls.clear()
                def fail(cmd, **args):
                    if cmd == 'player_queues/get' and args['queue_id'] == ROOM:
                        if error: raise error
                        return None
                    return original(cmd, **args)
                with patch.object(ma_api, 'command', side_effect=fail):
                    self.assertEqual(self.listen()['state'], 'paused')
                self.assertAlmostEqual(lease['until'], self.now + 60)
                self.assertEqual(len(self.commands('pause')), 1)
                self.assertFalse(self.commands('play_media'))
                self.assertFalse(self.commands('stop'))

    def test_slow_next_item_does_not_inflate_start_latency(self):
        self.room_next(); original = self.command; observations = []
        def slow_next(cmd, **args):
            if cmd == 'player_queues/play_media' and args.get('option') == 'replace_next':
                observations.append((copy.deepcopy(music._leases[TWIN]), args))
                self.now += 4
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=slow_next):
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertAlmostEqual(music._leases[TWIN]['latency'], self.delay)
        self.assertEqual(len(observations), 1)
        lease, args = observations[0]
        self.assertAlmostEqual(lease['latency'], self.delay)
        self.assertNotIn('starting', lease)
        self.assertEqual(args.get('timeout'), 5)
        self.assertEqual(self.twin['next_item']['media_item']['uri'], 'library://track/B')

    def test_pending_start_does_not_queue_next_item(self):
        self.room_next(); self.never_play = True
        self.assertEqual(self.listen()['state'], 'pending')
        self.assertEqual([a['option'] for a in self.commands('play_media')], ['add'])
        self.assertIsNone(music._leases[TWIN]['next'])
        self.assertFalse(self.commands('stop'))

    def test_malformed_next_item_still_answers_and_renews(self):
        self.listen(); lease = music._leases[TWIN]
        for item in ['malformed', {'media_item': 'malformed'}]:
            with self.subTest(item=item):
                self.queue.update(state='playing', next_item=item)
                self.player['current_media']['title'] = 'Updated title'
                self.now += 10; self.calls.clear()
                self.assertEqual(self.listen()['title'], 'Updated title')
                self.assertAlmostEqual(lease['until'], self.now + 60)
                self.assertFalse(self.commands('play_media'))
                self.assertFalse(self.commands('stop'))

    def test_real_skip_requeues_next_even_when_next_uri_is_unchanged(self):
        self.room_next(); self.listen()
        self.player['current_media']['uri'] = 'library://track/skipped-to'
        self.calls.clear(); self.listen()
        self.assertEqual([a['option'] for a in self.commands('play_media')], ['add', 'replace_next'])
        self.assertEqual(len(self.commands('clear')), 1)
        self.assertEqual(len(self.commands('play_index')), 1)
        self.assertFalse(self.commands('stop'))

    def test_natural_advance_skips_stale_next_then_queues_distinct_item(self):
        self.room_next(); self.listen(); self.advance_twin()
        self.queue['current_item'] = copy.deepcopy(self.twin['current_item'])
        self.player['current_media'].update(uri='library://track/B', elapsed_time=0,
                                           elapsed_time_last_updated=self.now)
        self.calls.clear(); self.listen()
        self.assertFalse(self.commands('play_media'))
        self.listen()
        self.assertFalse(self.commands('play_media'))
        self.assertIsNone(music._leases[TWIN]['next'])
        self.room_next('library://track/C'); self.listen()
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://track/C', option='replace_next', timeout=5)])
        for cmd in ['clear', 'play_index', 'seek', 'stop']:
            self.assertFalse(self.commands(cmd))

    def test_idle_room_queue_duration_does_not_make_radio_seekable(self):
        self.queue = dict(state='idle', current_item={'duration': 240,
                          'media_item': {'uri': 'library://track/stale', 'duration': 240}})
        self.player['current_media'].update(uri='library://radio/demo', duration=None)
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('play_media'),
                         [dict(queue_id=TWIN, media='library://radio/demo', option='replace', timeout=5)])
        self.listen(); self.twin['elapsed_time'] += 50; self.listen()
        for command in ['clear', 'play_index', 'seek', 'stop']:
            self.assertFalse(self.commands(command))

    def test_seekable_start_and_song_change_use_one_positioned_start(self):
        for duration_source in ['media', 'item', 'media_item']:
            with self.subTest(duration_source=duration_source):
                self.player['current_media']['duration'] = 298 if duration_source == 'media' else None
                self.queue = dict(state='playing' if duration_source != 'media' else 'idle',
                                  current_item=None if duration_source == 'media' else
                                  {'media_item': {'duration': 298}} if duration_source == 'media_item'
                                  else {'duration': 298})
                self.player['current_media']['uri'] = 'library://track/' + duration_source
                live = music.live_position({**self.player, **self.player['current_media']}, 'playing')
                latency = music._leases.get(TWIN, {}).get('latency', 1.)
                self.calls.clear()
                self.assertEqual(self.listen()['state'], 'playing')
                writes = [(c, a) for c, a in self.calls if c.startswith('player_queues/') and c != 'player_queues/get']
                self.assertEqual([c.rsplit('/', 1)[1] for c, a in writes if 'dont_stop' not in c],
                                 ['clear', 'play_media', 'play_index'])
                self.assertEqual(self.commands('clear'), [{'queue_id': TWIN}])
                self.assertEqual(self.commands('play_media')[-1]['option'], 'add')
                self.assertEqual(self.commands('play_index'), [dict(queue_id=TWIN, index=0,
                                                                          seek_position=round(live + latency))])
                self.assertFalse(self.commands('seek')); self.assertFalse(self.commands('stop'))
                self.assertIsNone(music._leases[TWIN]['offset'])

    def test_song_change_start_exception_retries_new_song(self):
        status = self.listen(); previous = music._leases[TWIN]['uri']
        until = music._leases[TWIN]['until']
        self.player['current_media'].update(uri='library://track/B', title='Song B')
        original = self.command
        def fail(cmd, **args):
            if cmd == 'player_queues/play_media': raise RuntimeError('offline')
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail):
            self.assertEqual(self.listen(), status)
        self.assertEqual(music._leases[TWIN]['uri'], previous)
        self.assertEqual(music._leases[TWIN]['until'], until)
        self.assertEqual(self.twin['current_item']['media_item']['uri'], previous)
        self.assertFalse(self.commands('stop'))
        self.assertEqual(self.listen()['title'], 'Song B')
        self.assertEqual(self.commands('play_media')[-1]['media'], 'library://track/B')
        self.assertEqual(len(self.commands('play_media')), 2)

    def test_song_change_refusals_keep_lease_pending_and_retry_new_song(self):
        for refused in ['play_media', 'play_index']:
            with self.subTest(refused=refused):
                music._leases.clear(); self.twin['state'] = 'idle'
                self.player['current_media'].update(uri='library://track/A', title='Song A')
                self.listen(); lease = music._leases[TWIN]
                self.player['current_media'].update(uri='library://track/B', title='Song B')
                self.calls.clear(); self.now += 10; original = self.command
                def refuse(cmd, **args):
                    if cmd == 'player_queues/' + refused:
                        self.calls.append((cmd, args)); return None
                    return original(cmd, **args)
                with patch.object(ma_api, 'command', side_effect=refuse):
                    self.assertEqual(self.listen(), dict(state='pending', title='Song B', artist='Test artist'))
                self.assertIs(music._leases[TWIN], lease)
                self.assertAlmostEqual(lease['until'], self.now + 60)
                self.assertNotEqual(lease['uri'], 'library://track/B')
                self.assertFalse(self.commands('stop'))
                self.assertFalse(self.commands('dont_stop_the_music'))
                self.calls.clear()
                self.assertEqual(self.listen()['title'], 'Song B')
                self.assertEqual(self.commands('play_media')[0]['media'], 'library://track/B')
                self.assertEqual(len(self.commands('play_index')), 1)
                self.assertFalse(self.commands('dont_stop_the_music'))

    def test_new_lease_has_no_uri_until_positioned_start_succeeds(self):
        original = self.command
        def fail(cmd, **args):
            if cmd == 'player_queues/play_index': raise RuntimeError('offline')
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail):
            self.assertEqual(self.listen(), {'state': 'pending'})
        self.assertIsNone(music._leases[TWIN]['uri'])
        self.assertNotIn('starting', music._leases[TWIN])
        self.assertFalse(self.commands('stop'))
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(len(self.commands('play_media')), 2)

    def test_failed_reads_or_exceptions_preserve_status_and_expiry(self):
        status = self.listen(); until = music._leases[TWIN]['until']
        original = self.command
        for failed in ['players/get', 'room', 'twin', 'exception']:
            def fail(cmd, **args):
                if failed == 'exception': raise RuntimeError('offline')
                if cmd == failed or cmd == 'player_queues/get' and args['queue_id'] == (
                        ROOM if failed == 'room' else TWIN): return None
                return original(cmd, **args)
            with self.subTest(failed=failed), patch.object(ma_api, 'command', side_effect=fail):
                self.now += 10
                self.assertEqual(self.listen(), status)
                self.assertEqual(music._leases[TWIN]['until'], until)
                self.assertFalse(self.commands('stop'))
        self.now = until + .1; music.expire_leases()
        self.assertEqual(len(self.commands('stop')), 1)

    def test_failed_poll_preserves_expiry_and_last_status_during_song_change(self):
        status = self.listen(); until = music._leases[TWIN]['until']
        self.player['current_media']['uri'] = 'library://track/next'
        self.now += 10; original = self.command; reads = 0
        def fail_poll(cmd, **args):
            nonlocal reads
            if cmd == 'player_queues/get' and args['queue_id'] == TWIN:
                reads += 1
                if reads > 1: return None
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail_poll):
            self.assertEqual(self.listen(), status)
        self.assertEqual(music._leases[TWIN]['until'], until)
        self.assertFalse(self.commands('stop'))

    def test_discovery_exception_preserves_playing_lease(self):
        status = self.listen(); until = music._leases[TWIN]['until']; self.now += 10
        with patch.object(music, '_room_player_id', side_effect=RuntimeError('offline')):
            self.assertEqual(self.listen(), status)
        self.assertEqual(music._leases[TWIN]['until'], until)
        self.assertFalse(self.commands('stop'))

    def test_paused_adoption_autofill_exception_still_has_an_expiring_lease(self):
        self.player['playback_state'] = 'paused'; self.twin['state'] = 'paused'
        original = self.command
        def fail(cmd, **args):
            if cmd == 'player_queues/dont_stop_the_music': raise RuntimeError('offline')
            return original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=fail):
            self.assertEqual(self.listen(), {'state': 'pending'})
        self.now += 61; music.expire_leases()
        self.assertEqual(len(self.commands('stop')), 1)

    def test_failed_first_read_returns_pending_without_lease(self):
        with patch.object(ma_api, 'command', return_value=None):
            self.assertEqual(self.listen(), {'state': 'pending'})
        self.assertNotIn(TWIN, music._leases)

    def test_paused_read_failure_does_not_extend_or_stop(self):
        status = self.listen(); until = music._leases[TWIN]['until']
        self.player['playback_state'] = 'paused'; self.now += 10
        original = self.command
        with patch.object(ma_api, 'command', side_effect=lambda cmd, **args:
                          None if cmd == 'player_queues/get' else original(cmd, **args)):
            self.assertEqual(self.listen(), status)
        self.assertEqual(music._leases[TWIN]['until'], until)
        self.assertFalse(self.commands('stop'))

    def test_play_refusals_stop_but_clear_failure_does_not(self):
        original = self.command
        for refused in ['play_media', 'play_index']:
            with self.subTest(refused=refused):
                with patch.object(ma_api, 'command', side_effect=lambda cmd, **args:
                                  None if cmd == 'player_queues/' + refused else original(cmd, **args)):
                    self.assertEqual(self.listen()['reason'], 'refused')
                self.assertNotIn(TWIN, music._leases)
        self.assertEqual(len(self.commands('stop')), 2)
        self.twin.pop('current_item', None); self.twin_items = []  # Explicitly exercise an empty queue.
        with patch.object(ma_api, 'command', side_effect=lambda cmd, **args:
                          None if cmd == 'player_queues/clear' else original(cmd, **args)):
            self.assertEqual(self.listen()['state'], 'playing')

    def test_slow_start_is_pending_and_later_playing_does_not_restart(self):
        self.never_play = True; start = self.now
        self.assertEqual(self.listen(), dict(state='pending', title='Test song', artist='Test artist'))
        self.assertGreaterEqual(self.now - start, 15)
        self.assertAlmostEqual(music._leases[TWIN]['until'], self.now + 60)
        self.assertFalse(self.commands('stop'))
        self.twin['state'] = 'playing'
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(len(self.commands('play_media')), 1)

    def test_start_reports_playing_after_more_than_five_but_under_fifteen_seconds(self):
        self.never_play = True
        original = self.sleep; start = self.now
        def sleep(seconds):
            original(seconds)
            if self.now - start >= 9: self.twin['state'] = 'playing'
        with patch.object(music, '_sleep', side_effect=sleep):
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertGreaterEqual(self.now - start, 9)
        self.assertFalse(self.commands('stop'))

    def test_play_command_taking_over_fifteen_seconds_returns_pending(self):
        self.delay = 16; self.never_play = True
        self.assertEqual(self.listen()['state'], 'pending')
        self.assertIn(TWIN, music._leases)
        self.assertFalse(self.commands('stop'))

    def test_playing_read_after_fifteen_seconds_returns_playing(self):
        self.delay = 16
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertIn(TWIN, music._leases)
        self.assertFalse(self.commands('stop'))

    def test_first_renewal_seeks_large_offset_but_stores_small_offset(self):
        for offset in (8, 1):
            with self.subTest(offset=offset):
                music._leases.clear(); self.twin['state'] = 'idle'; self.calls.clear()
                self.listen()
                live = music.live_position(self.player['current_media'], 'playing')
                self.twin.update(elapsed_time=live + offset, elapsed_time_last_updated=self.now)
                self.assertIsNone(music._leases[TWIN]['offset'])
                self.assertEqual(self.listen()['state'], 'playing')
                if offset == 8:
                    self.assertEqual(self.commands('seek'),
                                     [dict(queue_id=TWIN, position=round(live + music._leases[TWIN]['latency']))])
                    self.assertIsNone(music._leases[TWIN]['offset'])
                else:
                    self.assertFalse(self.commands('seek'))
                    self.assertAlmostEqual(music._leases[TWIN]['offset'], offset)
                self.assertFalse(self.commands('stop'))

    def test_offset_baseline_drift_and_refused_seek(self):
        self.listen(); self.twin['elapsed_time'] += 1
        self.listen(); self.assertFalse(self.commands('seek'), 'small first-renewal offset measures only')
        self.assertIsNotNone(music._leases[TWIN]['offset'])
        self.twin['elapsed_time'] += 4
        self.listen(); self.assertFalse(self.commands('seek'))
        self.twin['elapsed_time'] += 2
        original = self.command
        with patch.object(ma_api, 'command', side_effect=lambda cmd, **args:
                          None if cmd == 'player_queues/seek' else original(cmd, **args)) as command:
            self.assertEqual(self.listen()['state'], 'playing')
            seeks = [c for c in command.call_args_list if c.args == ('player_queues/seek',)]
            self.assertEqual(len(seeks), 1)
        self.assertIsNone(music._leases[TWIN]['offset'])
        self.assertFalse(self.commands('stop'))
        self.listen()  # Retry the refused correction; do not adopt the large offset.
        self.assertEqual(len(self.commands('seek')), 1)
        self.assertIsNone(music._leases[TWIN]['offset'])
        self.listen(); self.assertLessEqual(abs(music._leases[TWIN]['offset']), 5)
        self.assertEqual(len(self.commands('seek')), 1)
        self.twin['elapsed_time'] += 6; self.listen()
        self.assertEqual(len(self.commands('seek')), 2)
        self.assertIsNone(music._leases[TWIN]['offset'])

    def test_autofill_disabled_once_and_retried_after_none(self):
        original = self.command
        with patch.object(ma_api, 'command', side_effect=lambda cmd, **args:
                          None if cmd == 'player_queues/dont_stop_the_music' else original(cmd, **args)):
            self.listen()
        self.assertFalse(music._leases[TWIN].get('dstm'))
        self.calls.clear(); self.listen(); self.listen()
        self.assertEqual(self.commands('dont_stop_the_music'),
                         [dict(queue_id=TWIN, dont_stop_the_music_enabled=False)])
        self.assertTrue(music._leases[TWIN]['dstm'])
        music.stop(TWIN); self.listen()
        self.assertEqual(len(self.commands('dont_stop_the_music')), 2)

    def test_plain_sonos_resolves_sibling_and_deduplicates_ma_match(self):
        self.plain_speaker('  POOL   Lounge ')
        self.room_pid = 'RINCON_X'
        with patch.object(ha_api, 'get_states', return_value=[
                {'entity_id': 'media_player.pool_lounge_2', 'attributes':
                 {'friendly_name': 'Pool Lounge 2', 'mass_player_id': self.room_pid}}]):
            self.assertEqual(self.listen(entity_id='media_player.pool_lounge')['state'], 'playing')
            self.ma_players = {'players': [{'player_id': self.room_pid, 'display_name': 'Pool Lounge'}]}
            music._player_cache = (0, [])
            self.assertEqual(self.listen(entity_id='media_player.pool_lounge')['state'], 'playing', 'same pid from both paths is unambiguous')
        self.assertIn(('players/get', {'player_id': 'RINCON_X'}), self.calls)
        self.assertTrue(self.commands('play_media'))

    def test_ma_players_match_folded_display_name_or_name_and_response_shapes(self):
        self.plain_speaker('  Pool   Lounge ')
        self.room_pid = 'RINCON_X'
        for field, shape in [('display_name', 'players'), ('name', 'items'), ('display_name', None)]:
            with self.subTest(field=field, shape=shape):
                music._player_cache = (0, [])
                rows = [{'player_id': self.room_pid, field: 'pool   LOUNGE'}]
                self.ma_players = {shape: rows} if shape else rows
                self.assertEqual(self.listen()['state'], 'playing')

    def test_ma_player_id_matches_without_friendly_name(self):
        self.plain_speaker('')
        self.room_pid = 'media_player.living'
        self.ma_players = [{'player_id': self.room_pid, 'display_name': 'Another room'}]
        self.assertEqual(self.listen()['state'], 'playing')

    def test_ambiguous_matches_across_ha_and_ma_are_not_ma(self):
        self.plain_speaker()
        self.ma_players = [{'player_id': 'RINCON_Y', 'name': 'Pool Lounge'}]
        with patch.object(ha_api, 'get_states', return_value=[
                {'entity_id': 'media_player.pool_lounge_2', 'attributes':
                 {'friendly_name': 'Pool Lounge', 'mass_player_id': 'RINCON_X'}}]):
            self.assertEqual(self.listen()['reason'], 'not_ma')
        self.assertFalse(any(c == 'players/get' for c, _ in self.calls))
        self.assertFalse(self.commands('play_media'))

    def test_two_ma_candidates_are_not_ma(self):
        self.plain_speaker()
        self.ma_players = [{'player_id': pid, 'name': 'Pool Lounge'} for pid in ['RINCON_X', 'RINCON_Y']]
        self.assertEqual(self.listen()['reason'], 'not_ma')

    def test_twin_candidates_and_empty_names_never_match(self):
        self.plain_speaker()
        self.ma_players = [{'player_id': TWIN, 'name': 'Pool Lounge'},
                           {'player_id': 'RINCON_X', 'name': 'Chauffeur twin demo', 'display_name': 'Chauffeur twin demo'}]
        with patch.object(ha_api, 'get_states', return_value=[
                {'entity_id': 'media_player.pool_lounge_2', 'attributes':
                 {'friendly_name': 'Pool Lounge', 'mass_player_id': TWIN}}]):
            self.assertEqual(self.listen()['reason'], 'not_ma')
        music._player_cache = (0, [])
        self.plain_speaker('')
        self.ma_players = [{'player_id': 'RINCON_X'}]
        self.assertEqual(self.listen()['reason'], 'not_ma')

    def test_players_all_cache_expires_after_sixty_seconds(self):
        self.plain_speaker()
        self.ma_players = [{'player_id': ROOM, 'name': 'Pool Lounge'}]
        self.assertEqual(self.listen()['state'], 'playing')
        self.now += 10
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(sum(c == 'players/all' for c, _ in self.calls), 1)
        self.now += 61
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(sum(c == 'players/all' for c, _ in self.calls), 2)

    def test_provider_mapping_live_position_latency_and_idempotence(self):
        self.assertEqual(self.listen(), dict(state='playing', title='Test song', artist='Test artist'))
        self.assertEqual(self.commands('play_media')[0]['media'], 'spotify--Demo1234://track/4demoTrackId0000000001')
        self.assertEqual(self.commands('play_index')[0]['seek_position'], 12)  # live 11 + stored latency 1
        self.assertFalse(self.commands('seek'))
        self.assertAlmostEqual(music._leases[TWIN]['latency'], .86)
        self.listen(); self.assertEqual(len(self.commands('play_media')), 1)
        self.assertEqual(len(self.commands('seek')), 0)
        self.twin['elapsed_time'] = music.live_position(self.player['current_media'], 'playing', self.now) + 2
        self.listen(); self.assertEqual(len(self.commands('seek')), 0, 'small drift does not re-seek')
        self.twin['elapsed_time'] = 40
        self.listen(); self.assertEqual(len(self.commands('seek')), 1)
        self.assertEqual(sum(c == 'providers' for c, _ in self.calls), 1)
        self.player['current_media']['uri'] = 'spotify:track:next'
        self.listen(); self.assertEqual(len(self.commands('play_media')), 2)

    def test_same_device_identity_wins_before_names_or_ma_discovery(self):
        self.plain_speaker('Pool Lounge')
        self.room_pid = 'RINCON_X'
        registry = [{'entity_id': 'media_player.living', 'device_id': 'speaker'},
                    {'entity_id': 'media_player.ma_sibling', 'device_id': 'speaker'}]
        states = [{'entity_id': 'media_player.ma_sibling', 'attributes':
                   {'friendly_name': 'Different name', 'mass_player_id': self.room_pid}}]
        self.ma_players = [{'player_id': 'RINCON_Y', 'name': 'Pool Lounge'}]
        with patch.object(ha_api, 'get_entity_registry', return_value=registry), \
                patch.object(ha_api, 'get_states', return_value=states):
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertIn(('players/get', {'player_id': self.room_pid}), self.calls)
        self.assertFalse(any(c == 'players/all' for c, _ in self.calls))

    def test_registry_unique_id_matches_ma_before_ambiguous_names(self):
        self.plain_speaker()
        self.room_pid = 'RINCON_X'
        self.ma_players = [{'player_id': self.room_pid, 'name': 'Different name'},
                           {'player_id': 'RINCON_Y', 'name': 'Pool Lounge'}]
        with patch.object(ha_api, 'get_entity_registry', return_value=[
                {'entity_id': 'media_player.living', 'unique_id': self.room_pid}]):
            self.assertEqual(self.listen()['state'], 'playing')
        self.assertIn(('players/get', {'player_id': self.room_pid}), self.calls)

    def test_ambiguous_identity_tiers_do_not_fall_through(self):
        self.plain_speaker()
        self.ma_players = [{'player_id': ROOM, 'name': 'Pool Lounge'}]
        registry = [{'entity_id': 'media_player.living', 'device_id': 'speaker', 'unique_id': ROOM},
                    {'entity_id': 'media_player.one', 'device_id': 'speaker'},
                    {'entity_id': 'media_player.two', 'device_id': 'speaker'}]
        states = [{'entity_id': 'media_player.' + suffix, 'attributes': {'mass_player_id': pid}}
                  for suffix, pid in [('one', 'RINCON_X'), ('two', 'RINCON_Y')]]
        with patch.object(ha_api, 'get_entity_registry', return_value=registry), \
                patch.object(ha_api, 'get_states', return_value=states):
            self.assertEqual(self.listen()['reason'], 'not_ma')
        self.ma_players += [{'player_id': 'media_player.living', 'name': 'Other'}]
        with patch.object(ha_api, 'get_entity_registry', return_value=registry[:1]):
            self.assertEqual(self.listen()['reason'], 'not_ma')
        self.assertFalse(any(c == 'players/get' for c, _ in self.calls))

    def test_same_device_distinct_ids_deduplicate_and_twins_are_excluded(self):
        self.plain_speaker()
        registry = [{'entity_id': eid, 'device_id': 'speaker'} for eid in
                    ['media_player.living', 'media_player.one', 'media_player.two', 'media_player.twin']]
        states = [{'entity_id': row['entity_id'], 'attributes': {'mass_player_id': pid}}
                  for row, pid in zip(registry[1:], [ROOM, ROOM, TWIN])]
        with patch.object(ha_api, 'get_entity_registry', return_value=registry), \
                patch.object(ha_api, 'get_states', return_value=states):
            self.assertEqual(self.listen()['state'], 'playing')

    def test_unrelated_numbered_speaker_does_not_match_by_name(self):
        self.plain_speaker('Kitchen')
        self.ma_players = [{'player_id': 'RINCON_OTHER', 'name': 'Kitchen 2'}]
        with patch.object(ha_api, 'get_states', return_value=[
                {'entity_id': 'media_player.kitchen_speaker', 'attributes':
                 {'friendly_name': 'Kitchen 2', 'mass_player_id': 'RINCON_OTHER'}}]):
            self.assertEqual(self.listen(entity_id='media_player.kitchen')['reason'], 'not_ma')
        # Even a genuinely numbered selected room must not be folded against MA names.
        self.plain_speaker('Kitchen 2')
        self.ma_players = [{'player_id': ROOM, 'name': 'Kitchen'}]
        music._player_cache = (0, [])
        self.assertEqual(self.listen()['reason'], 'not_ma')

    def test_numbered_entity_siblings_match_in_both_directions(self):
        for entity, sibling, name, other in [
                ('pool_lounge', 'pool_lounge_2', 'Pool Lounge', 'Pool Lounge 2'),
                ('pool_lounge_2', 'pool_lounge', 'POOL   Lounge_2', 'Pool Lounge')]:
            with self.subTest(entity=entity):
                self.plain_speaker(name)
                with patch.object(ha_api, 'get_states', return_value=[
                        {'entity_id': 'media_player.' + sibling, 'attributes':
                         {'friendly_name': other, 'mass_player_id': ROOM}}]):
                    self.assertEqual(self.listen(entity_id='media_player.' + entity)['state'], 'playing')

    def test_registry_failure_or_empty_quietly_uses_lower_tiers(self):
        self.plain_speaker()
        self.ma_players = [{'player_id': ROOM, 'name': 'pool  LOUNGE'}]
        for kwargs in [dict(return_value=[]), dict(side_effect=RuntimeError('offline'))]:
            with self.subTest(kwargs=kwargs), patch.object(ha_api, 'get_entity_registry', **kwargs):
                self.assertEqual(self.listen()['state'], 'playing')

    def test_empty_or_failed_players_retry_after_ten_seconds(self):
        rows = [{'player_id': ROOM}]
        for initial in [[], None, RuntimeError('offline')]:
            with self.subTest(initial=initial):
                music._player_cache = (0, [])
                with patch.object(ma_api, 'command', side_effect=[initial, rows]) as command:
                    self.assertEqual(music._players(), [])
                    self.now += 9
                    self.assertEqual(music._players(), [])
                    self.assertEqual(command.call_count, 1)
                    self.now += 1.1
                    self.assertEqual(music._players(), rows)
                    self.assertEqual(command.call_count, 2)

    def test_failed_players_refresh_serves_previous_good_rows_then_recovers(self):
        rows, recovered = [{'player_id': ROOM}], [{'player_id': 'RINCON_RECOVERED'}]
        for failure in [None, RuntimeError('offline')]:
            with self.subTest(failure=failure), \
                    patch.object(ma_api, 'command', side_effect=[rows, failure, recovered]) as command:
                music._player_cache = (0, [])
                self.assertEqual(music._players(), rows)
                self.now += 61
                self.assertEqual(music._players(), rows)
                self.now += 9
                self.assertEqual(music._players(), rows)
                self.assertEqual(command.call_count, 2)
                self.now += 1.1
                self.assertEqual(music._players(), recovered)
                self.assertEqual(command.call_count, 3)

    def test_resolution_is_outside_lease_lock_and_after_token_check(self):
        class RecordingLock:
            held = False
            def __enter__(lock): lock.held = True
            def __exit__(lock, *args): lock.held = False
        lock = RecordingLock()
        def resolve(entity):
            self.assertFalse(lock.held, 'network discovery must not block stop/other leases')
            return ROOM
        with patch.object(music, '_lock', lock), patch.object(music, '_room_player_id', side_effect=resolve) as resolver:
            with patch.object(ma_api, 'token', return_value=''):
                self.assertEqual(self.listen()['reason'], 'no_token')
                resolver.assert_not_called()
            self.assertEqual(self.listen()['state'], 'playing')
            resolver.assert_called_once_with('media_player.living')

    def test_resolution_priority_queue_provider_ma_radio_search_and_no_match(self):
        self.queue = dict(state='playing', current_item={'media_item': {'uri': 'siriusxm--Demo5678://radio/demo'}})
        self.listen(); self.assertEqual(self.commands('play_media')[-1]['media'], 'siriusxm--Demo5678://radio/demo')
        self.assertFalse(any(c in ('providers', 'music/search') for c, _ in self.calls))
        self.queue['state'] = 'idle'
        for domain in ['apple_music', 'tidal', 'deezer']:
            music._provider_cache = (0, {})
            self.providers = [dict(domain=domain, instance_id=domain + '--instance')]
            self.player['current_media']['uri'] = domain + ':track:demo'
            self.listen(); self.assertEqual(self.commands('play_media')[-1]['media'], domain + '--instance://track/demo')
        self.player['current_media']['uri'] = 'tidal--already://track/demo'
        self.listen(); self.assertEqual(self.commands('play_media')[-1]['media'], 'tidal--already://track/demo')
        self.player['current_media'].update(uri='https://radio.invalid/stream', media_type='radio')
        self.search = {'radio': [{'uri': 'radio--instance://radio/one', 'name': 'Test song radio'}]}
        self.listen(); self.assertEqual(self.commands('play_media')[-1]['media'], 'radio--instance://radio/one')
        self.player['current_media'].update(uri='unknown:demo', media_type='track')
        self.search = {'tracks': [{'uri': 'bad', 'duration': 301}, {'uri': 'library://track/one', 'duration': 300}]}
        self.listen(); self.assertEqual(self.commands('play_media')[-1]['media'], 'library://track/one')
        self.search = {'tracks': [{'uri': 'bad', 'duration': 301}]}
        self.assertEqual(self.listen()['reason'], 'no_match')
        self.assertTrue(self.commands('stop'), 'failed resolution must silence the old copy')

    def test_paused_idle_resume_and_lease(self):
        self.listen(); self.player['playback_state'] = 'paused'
        self.assertEqual(self.listen()['state'], 'paused'); self.assertEqual(len(self.commands('pause')), 1)
        self.player['playback_state'] = 'playing'; self.listen()
        self.assertEqual(len(self.commands('play_media')), 1)
        self.assertTrue(self.commands('play'))
        self.now += 59; music.expire_leases(); self.assertFalse(self.commands('stop'))
        self.now += 2; music.expire_leases(); self.assertEqual(len(self.commands('stop')), 1)
        self.assertNotIn(TWIN, music._leases)
        self.listen(); self.player['playback_state'] = 'idle'
        self.assertEqual(self.listen()['state'], 'idle'); self.assertNotIn(TWIN, music._leases)

    def test_library_uri_renewal_trusts_lease_but_restarts_stopped_copy(self):
        self.listen()
        self.twin['current_item']['media_item']['uri'] = 'library://track/1'
        self.now += 10
        self.listen()
        self.assertEqual(len(self.commands('play_media')), 1)
        self.assertEqual(len(self.commands('seek')), 0)
        self.twin['elapsed_time'] += 6
        self.listen()
        self.assertEqual(len(self.commands('seek')), 1)
        self.twin['state'] = 'idle'
        self.listen()
        self.assertEqual(len(self.commands('play_media')), 2)

    def test_unknown_room_player_reports_not_ma_and_stops_copy(self):
        status = self.listen()
        self.player = {}  # An explicit empty player can be a transient unresolved read.
        self.assertEqual(self.listen(), status)
        self.assertFalse(self.commands('stop'))
        self.assertEqual(self.listen()['reason'], 'not_ma')
        self.assertTrue(self.commands('stop'))

    def test_playing_lease_holds_one_not_ma_read_for_each_unresolved_shape(self):
        for pid in [None, TWIN, ROOM]:
            with self.subTest(pid=pid):
                music._leases.clear()
                self.twin['state'] = 'idle'
                status = self.listen()
                lease = music._leases[TWIN]
                expiry = lease['until']
                self.calls.clear(); self.now += 10
                player = self.player
                if pid == ROOM:
                    self.player = {}
                with patch.object(music, '_room_player_id', return_value=pid):
                    self.assertEqual(self.listen(), status)
                    self.assertIs(music._leases[TWIN], lease)
                    self.assertEqual(lease['until'], expiry, 'unresolved reads do not extend the lease')
                    self.assertFalse(self.commands('stop'))
                    self.assertEqual(self.listen(), {'state': 'unavailable', 'reason': 'not_ma'})
                    self.assertEqual(len(self.commands('stop')), 1)
                self.player = player
                self.assertNotIn(TWIN, music._leases)

    def test_resolved_read_resets_not_ma_count(self):
        status = self.listen()
        for _ in range(2):
            with patch.object(music, '_room_player_id', return_value=None):
                self.assertEqual(self.listen(), status)
            self.assertFalse(self.commands('stop'))
            self.assertEqual(self.listen(), status)
        self.player['playback_state'] = 'idle'
        self.assertEqual(self.listen(), {'state': 'idle'})
        self.assertEqual(len(self.commands('stop')), 1)

    def test_different_not_ma_room_stops_playing_lease_immediately(self):
        self.listen()
        self.assertEqual(music._leases[TWIN]['room'], 'living')
        self.calls.clear()
        with patch.object(music, '_room_player_id', return_value=None):
            self.assertEqual(self.listen(room='den', entity_id='media_player.den'),
                             {'state': 'unavailable', 'reason': 'not_ma'})
        self.assertEqual(self.commands('stop'), [dict(queue_id=TWIN)])
        self.assertNotIn(TWIN, music._leases)

    def test_not_ma_without_lease_never_sends_ma_commands(self):
        with patch.object(music, '_room_player_id', return_value=None):
            self.assertEqual(self.listen(), {'state': 'unavailable', 'reason': 'not_ma'})
        self.assertFalse(self.calls)

    def test_paused_lease_does_not_hold_not_ma(self):
        self.listen(); self.player['playback_state'] = 'paused'; self.listen()
        with patch.object(music, '_room_player_id', return_value=None):
            self.assertEqual(self.listen(), {'state': 'unavailable', 'reason': 'not_ma'})
        self.assertEqual(len(self.commands('stop')), 1)

    def test_listen_and_client_stop_decision_logs(self):
        with self.assertLogs(music._log, level='DEBUG') as logs:
            self.listen(); self.listen()
            with patch.object(music, '_room_player_id', return_value=None):
                self.listen()
            response = self.client.post('/api/house/sound/stop', headers=self.headers,
                                        json={'twin_player_id': TWIN})
            self.assertEqual(response.status_code, 200)
            self.listen(); self.player['playback_state'] = 'idle'; self.listen()
        self.assertEqual([r.getMessage().split('decision=')[-1] for r in logs.records],
                         ['start', 'same', 'hold:not_ma', 'stop:client', 'start', 'stop:idle'])
        self.assertEqual([r.levelname for r in logs.records], ['DEBUG'] * 3 + ['INFO', 'DEBUG', 'INFO'])
        for record in logs.records:
            self.assertIn('room=living twin=test-dev decision=', record.getMessage())
            self.assertNotIn(TWIN, record.getMessage())

    def test_unleased_unavailable_and_idle_log_debug_but_leased_idle_logs_info(self):
        with self.assertLogs(music._log, level='DEBUG') as logs:
            with patch.object(music, '_room_player_id', return_value=None):
                self.assertEqual(self.listen(), {'state': 'unavailable', 'reason': 'not_ma'})
            self.player['playback_state'] = 'idle'
            self.assertEqual(self.listen(), {'state': 'idle'})
            self.player['playback_state'] = 'playing'
            self.listen()
            self.player['playback_state'] = 'idle'
            self.assertEqual(self.listen(), {'state': 'idle'})
        self.assertEqual([r.getMessage().split('decision=')[-1] for r in logs.records],
                         ['stop:not_ma', 'stop:idle', 'start', 'stop:idle'])
        self.assertEqual([r.levelname for r in logs.records], ['DEBUG'] * 3 + ['INFO'])
        self.assertEqual(self.commands('stop'), [dict(queue_id=TWIN)])

    def test_tv_and_line_in_nonempty_uri_without_title_have_no_item(self):
        for uri in ['x-sonos-htastream:RINCON_X:spdif', 'x-rincon-stream:RINCON_X']:
            self.player['current_media'] = dict(uri=uri)
            self.assertEqual(self.listen()['reason'], 'no_item')
        self.assertFalse(self.commands('play_media'))

    def test_unrelated_radio_falls_through_to_track_search(self):
        self.player['current_media'].update(uri='https://radio.invalid/live', title='Some Song', media_type='radio')
        self.search = {'radio': [{'uri': 'radio--abc123://radio/1', 'name': 'Other Station'}]}
        self.assertEqual(self.listen()['reason'], 'no_match')
        self.assertFalse(self.commands('play_media'))
        self.assertEqual([a['media_types'] for c, a in self.calls if c == 'music/search'], [['radio'], ['track']])
        self.search['tracks'] = [{'uri': 'library://track/1', 'duration': 298}]
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('play_media')[-1]['media'], 'library://track/1')

    def test_native_speaker_scheme_uses_search_or_reports_no_item_without_title(self):
        uri = 'x-rincon-mp3radio://demo.invalid/live'
        self.player['current_media'].update(uri=uri)
        self.search = {'tracks': [{'uri': 'library://track/native', 'duration': 298}]}
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('play_media')[-1]['media'], 'library://track/native')
        self.assertTrue(any(c == 'music/search' for c, _ in self.calls))
        self.player['current_media'] = dict(uri=uri)
        self.assertEqual(self.listen()['reason'], 'no_item')
        self.assertEqual(len(self.commands('play_media')), 1)

    def test_only_track_provider_uris_map_directly_and_ma_forms_pass_through(self):
        for uri, expected in [
                ('spotify:track:demo', 'spotify--Demo1234://track/demo'),
                ('spotify:legacyDemo', 'spotify--Demo1234://track/legacyDemo'),
                ('library://track/demo', 'library://track/demo'),
                ('spotify--abc123://track/demo', 'spotify--abc123://track/demo')]:
            with self.subTest(uri=uri):
                self.player['current_media']['uri'] = uri
                self.assertEqual(self.listen()['state'], 'playing')
                self.assertEqual(self.commands('play_media')[-1]['media'], expected)
        self.assertFalse(any(c == 'music/search' for c, _ in self.calls))

    def test_non_track_provider_uris_use_metadata_search(self):
        for item in ['episode:demo', 'album:demo', 'playlist:demo', 'artist:demo',
                     'show:demo', 'user:demo:playlist:demo', 'local:demo:album:song']:
            with self.subTest(item=item):
                self.calls.clear()
                self.player['current_media'].update(uri='spotify:' + item, media_type=item.split(':')[0])
                self.search = {'tracks': [{'uri': 'library://track/matched', 'duration': 298}]}
                self.assertEqual(self.listen()['state'], 'playing')
                self.assertTrue(any(c == 'music/search' and a['media_types'] == ['track']
                                    and a['search_query'] == 'Test song Test artist' for c, a in self.calls))
                self.assertFalse(any(c == 'providers' for c, _ in self.calls))
                self.assertEqual(music._leases[TWIN]['uri'], 'library://track/matched')
                self.assertTrue(all(a['media'] == 'library://track/matched' for a in self.commands('play_media')))

    def test_failed_or_empty_providers_retry_after_ten_seconds(self):
        for failed in [None, [], RuntimeError('offline')]:
            music._provider_cache = (0, {})
            with patch.object(ma_api, 'command', side_effect=failed if isinstance(failed, Exception) else None,
                              return_value=failed) as command:
                self.assertEqual(music._providers(), {})
                self.now += 9
                self.assertEqual(music._providers(), {})
                self.assertEqual(command.call_count, 1)
            self.now += 2
            self.assertEqual(music._providers(), {'spotify': 'spotify--Demo1234'})

    def test_reasons_and_no_token_makes_zero_calls(self):
        with patch.object(ma_api, 'token', return_value=''):
            self.assertEqual(self.listen()['reason'], 'no_token'); self.assertFalse(self.calls)
            self.client.post('/api/house/sound/stop', headers=self.headers, json={'twin_player_id': TWIN})
            music.expire_leases(); self.assertFalse(self.calls)
        with patch.object(ha_api, 'get_state', return_value={}):
            self.assertEqual(self.listen()['reason'], 'not_ma')
            self.assertEqual(self.calls, [('players/all', {})], 'fallback discovery is read-only')
        self.player['current_media'] = None
        self.assertEqual(self.listen()['reason'], 'no_item')
        self.player['current_media'] = copy.deepcopy(MEDIA)
        self.refuse = True
        self.assertEqual(self.listen()['reason'], 'refused')
        self.refuse = False; self.never_play = True
        self.assertEqual(self.listen()['state'], 'pending')
        self.assertGreaterEqual(self.now, 1016)

    def test_clock_and_latency_bounds(self):
        self.assertEqual(music.live_position(MEDIA, 'paused', now=1010), 10)
        self.assertEqual(music.live_position(MEDIA, 'playing', now=1010), 20)
        self.assertEqual(music.live_position(MEDIA, 'playing', now=900), 10)
        self.delay = 4; self.listen()
        self.assertEqual(music._leases[TWIN]['latency'], 3)

    def test_empty_airplay_uri_with_metadata_uses_duration_matched_search(self):
        self.player['current_media'].update(uri='', source_id='airplay')
        self.search = {'tracks': [{'uri': 'library://track/airplay', 'duration': 298}]}
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertEqual(self.commands('play_media')[-1]['media'], 'library://track/airplay')

    def test_existing_copy_without_a_lease_is_adopted_without_replaying(self):
        self.twin.update(state='playing', elapsed_time=11,
                         current_item={'media_item': {'uri': 'spotify--Demo1234://track/4demoTrackId0000000001'}})
        self.assertEqual(self.listen()['state'], 'playing')
        self.assertFalse(self.commands('play_media')); self.assertFalse(self.commands('seek'))
        self.assertIn(TWIN, music._leases)

    def test_failed_stop_is_retried_by_lease_worker_and_late_play_is_allowed(self):
        self.listen()
        original = self.command
        def refuse_stop(cmd, **args):
            return None if cmd == 'player_queues/stop' else original(cmd, **args)
        with patch.object(ma_api, 'command', side_effect=refuse_stop):
            self.client.post('/api/house/sound/stop', headers=self.headers, json={'twin_player_id': TWIN})
        self.assertEqual(music._leases[TWIN]['until'], 0)
        music.expire_leases(); self.assertNotIn(TWIN, music._leases)
        self.delay = 6
        self.assertEqual(self.listen()['state'], 'playing')

    def test_main_maintenance_loop_actually_expires_the_copy(self):
        self.listen(); self.now += 61
        ticks = 0
        async def tick(seconds):
            nonlocal ticks
            self.assertEqual(seconds, 5)
            ticks += 1
            if ticks > 1:
                raise asyncio.CancelledError()
        with patch.object(main.asyncio, 'sleep', side_effect=tick):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(main.twin_sound_lease_loop())
        self.assertEqual(len(self.commands('stop')), 1)

    def test_stop_auth_and_target_validation(self):
        for path in ['listen', 'stop']:
            self.assertIn(('POST', '/api/house/sound/' + path, auth.WALL, 'music'), auth.RULES)
            r = self.client.post('/api/house/sound/' + path, headers={'cf-connecting-ip': '203.0.113.7'},
                                 json={'twin_player_id': TWIN})
            self.assertIn(r.status_code, (401, 403))
        for pid in [ROOM, 'other-player', 'chauffeur-twin-', 'chauffeur-twin-../bad']:
            r = self.client.post('/api/house/sound/stop', headers=self.headers, json={'twin_player_id': pid})
            self.assertEqual(r.status_code, 422, r.text)
        self.assertFalse(self.calls)
        self.listen()
        r = self.client.post('/api/house/sound/stop', headers=self.headers, json={'twin_player_id': TWIN})
        self.assertEqual(r.json(), {'state': 'idle'}); self.assertNotIn(TWIN, music._leases)
        self.assertEqual(self.commands('stop')[-1]['queue_id'], TWIN)


if __name__ == '__main__': unittest.main()
