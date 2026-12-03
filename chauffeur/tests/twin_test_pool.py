"""Independent Node subprocess scenarios (drivers set BELOW_NORMAL priority)."""
from concurrent.futures import ThreadPoolExecutor
import os

PRIORITY = "import {setPriority as setTestPriority,constants as testOSConstants} from 'node:os'; setTestPriority(0,testOSConstants.priority.PRIORITY_BELOW_NORMAL);\n"


def run_cases(worker, cases):
    workers = max(1, (os.cpu_count() or 1) // 2)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(worker, cases))
