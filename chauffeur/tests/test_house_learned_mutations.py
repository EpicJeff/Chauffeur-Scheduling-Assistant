"""Deliberately break each previously uncovered behavior, in memory only."""
from harness import check
import inspect
import unittest
from unittest.mock import patch
import test_house_watch_endpoints as api
import test_house_learned_fix1 as fixes
import test_house_watch_push as push
from services import house_learned as learned, house_watch as watch, house_finder as finder, agent_router
import main


class Mutations(unittest.TestCase):
    def test_review_gaps_are_detected(self):
        rows=[
            ('adult parent routes',learned,'person',"member.get('role') == 'parent'", "member.get('role') in ('parent','adult')",fixes.Fixes,'test_included_adult_can_answer_but_not_edit'),
            ('check replay',learned,'edit_check','if evidence: finder.retest([cid])','if False: finder.retest([cid])',fixes.Fixes,'test_hours_always_keeps_episode_and_fresh_choice'),
            ('place replay',learned,'edit_place','if affected: finder.retest(affected); background(watch.reload)','if False: finder.retest(affected); background(watch.reload)',fixes.Fixes,'test_evidence_removed_for_away_and_added_for_place'),
            ('outdoor resets Always',learned,'edit_place',"p['outdoor']!=before[p['id']]['outdoor']",'False',fixes.Fixes,'test_evidence_removed_for_away_and_added_for_place'),
            ('away evidence resets Always',learned,'edit_place',"(indoor_places if 'nobody_home' in kinds else set())",'set()',fixes.Fixes,'test_evidence_removed_for_away_and_added_for_place'),
            ('edit closes question',learned,'_edit_evidence',"watch._end_asks(c['id'])",'pass',api.Endpoints,'test_edit_regressions'),
            ('person importance',learned,'edit_check','importance_by_person=True','importance_by_person=False',api.Endpoints,'test_edit_regressions'),
            ('replay loses to edit',finder,'_retest','_version(current) == _version(old)','True',fixes.Fixes,'test_replay_cannot_save_over_edit'),
            ('settings reload',learned,'apply_settings','background(watch.reload)','pass',fixes.Fixes,'test_settings_executes_reload'),
            ('answer acts',watch,'answer',"    if answer not in ('do', 'not_now', 'always', 'never'):","    return {'message':'Done.'}\n    if answer not in ('do', 'not_now', 'always', 'never'):",api.Endpoints,'test_router_actions_store_changes_and_proof'),
            ('mode acts',watch,'set_mode','    if mode not in checks.MODES:',"    return {'message':'Done.'}\n    if mode not in checks.MODES:",api.Endpoints,'test_router_actions_store_changes_and_proof'),
            ('forget acts',watch,'retire',"return set_mode(check_id, 'off', who, _retired=True)","return {'message':'Done.'}",api.Endpoints,'test_router_actions_store_changes_and_proof'),
            ('chat proof',agent_router,'process_agent_request','focus_key=focus_key, proven=proven)','focus_key=focus_key, proven=True)',api.Endpoints,'test_router_actions_store_changes_and_proof'),
            ('push button address',main,'_house_watch_deliver',"'/api/house-watch/asks/'","'/api/house-watch/wrong/'",push.Push,'test_lanes_buttons_quiet_and_test'),
            ('startup sender',main,'lifespan','house_watch.configure(_house_watch_send)','house_watch.configure(None)',push.Push,'test_startup_connects_sender'),
        ]
        for label,obj,name,old,new,cls,method in rows:
            original=getattr(obj,name)
            source=inspect.getsource(original)
            self.assertIn(old,source,label)
            namespace=vars(obj)
            exec(compile(source.replace(old,new,1),'<deliberate house break: '+label+'>','exec'),namespace)
            mutated=namespace[name]
            setattr(obj,name,original)
            result=unittest.TestResult()
            with patch.object(obj,name,mutated):
                cls(method).run(result)
            self.assertTrue(result.failures,'Break unnoticed or errored: '+label+' '+str(result.errors))
            print('CAUGHT:',label)


if __name__=='__main__': unittest.main()
