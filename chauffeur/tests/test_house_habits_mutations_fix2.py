"""Each review-table regression must detect its deliberate in-memory break."""
from harness import check
import inspect
import unittest
from unittest.mock import patch
from services import house_habits as habits, house_finder as finder, house_watch as watch
import test_house_habits_fix2 as regression

class Mutations(unittest.TestCase):
    def test_review_table(self):
        rows=[
            (finder,'_habits',"if c and c.get('action') and a.get('call_attempted'):",'if False:', 'test_finder_own_and_nightly_and_edit'),
            (finder,'_habits',"if d.get('attempt_ts'):",'if False:', 'test_finder_own_and_nightly_and_edit'),
            (watch,'tick','try: offer_habits(now, all_checks)','try: pass','test_pass_offers_after_checks_and_isolated'),
            (watch,'offer_habits',"storage.set_app_state('house.habits.offered',sent)",'pass','test_parent_claims_and_stop'),
            (habits,'touched',"c.get('mode')=='always'",'False','test_manual_thresholds_and_last_time'),
            (habits,'touched',"a.get('check_id')==c['id'] and a.get('answer')",'False','test_manual_thresholds_and_last_time'),
            (habits,'find',"cause in ('automation','script','scene')","cause in ('automation',)",'test_manual_thresholds_and_last_time'),
            (habits,'find','            done[day]=','            if day in done: continue\n            done[day]=','test_manual_thresholds_and_last_time'),
            (finder,'_habits','        if nightly_run:','        if True:','test_finder_own_and_nightly_and_edit'),
            (finder,'_habits','_version(current)!=_version(old)','False','test_finder_own_and_nightly_and_edit'),
            (watch,'offer_habits','_halt.is_set() or ','','test_parent_claims_and_stop'),
        ]
        for obj,name,old,new,method in rows:
            original=getattr(obj,name); source=inspect.getsource(original)
            self.assertIn(old,source)
            namespace=vars(obj); exec(compile(source.replace(old,new,1),'<habit mutation>','exec'),namespace)
            mutated=namespace[name]; setattr(obj,name,original)
            result=unittest.TestResult()
            with patch.object(obj,name,mutated): regression.Fix2(method).run(result)
            self.assertTrue(result.failures,f'{name} {old}: unnoticed or errored {result.errors}')
        for name,value in [('MIN_COVERED_DAYS',7),('MIN_DONE_DAYS',5),('ROUND_MINUTES',1),('WINDOW_MINUTES',60)]:
            result=unittest.TestResult()
            with patch.object(habits,name,value): regression.Fix2('test_manual_thresholds_and_last_time').run(result)
            self.assertTrue(result.failures,f'{name}: unnoticed or errored {result.errors}')

if __name__=='__main__': unittest.main()
