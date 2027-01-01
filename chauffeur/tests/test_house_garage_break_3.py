"""One garage runtime regression; invented isolated house."""
import unittest
import inspect
from unittest.mock import patch
import test_house_garage_end_to_end as fixture
from services import house_watch as watch, house_checks as checks, control_rules
class RuntimeBreak(unittest.TestCase):
    def test_runtime_break(self):
        rows = [(watch,'_recover_unfinished',"if ask['state'] == 'answered' and not ask.get('result'):","if False:",'test_restart_in_flight_tells_every_recipient')]
        for obj,name,old,new,method in rows:
            source=inspect.getsource(getattr(obj,name)); self.assertIn(old,source)
            namespace=dict(vars(obj));exec(compile(source.replace(old,new,1),'<garage runtime break>','exec'),namespace)
            control=fixture.Garage(method)
            baseline=unittest.TestResult();control.run(baseline)
            self.assertTrue(baseline.wasSuccessful(), (name,baseline.errors,baseline.failures))
            case=fixture.Garage(method)
            case.wait_limits={'restart result missing':1.5}
            result=unittest.TestResult()
            with patch.object(obj,name,namespace[name]): case.run(result)
            self.assertTrue(result.failures, (name,result.errors))
            self.assertFalse(result.errors, result.errors)
            self.assertIn('restart result missing', result.failures[0][1])
            print('CAUGHT garage break:',name)

if __name__=='__main__': unittest.main()
