"""Independent Node subprocess scenarios (drivers set BELOW_NORMAL priority)."""
from concurrent.futures import ThreadPoolExecutor
import os

PRIORITY = "import {setPriority as setTestPriority,constants as testOSConstants} from 'node:os'; setTestPriority(0,testOSConstants.priority.PRIORITY_BELOW_NORMAL);\n"


def run_cases(worker, cases):
    workers = max(1, (os.cpu_count() or 1) // 2)
    # TWIN_TEST_WORKERS caps parallel Node cases; unset keeps the CPU-based default.
    workers = min(workers, max(1, int(os.environ.get('TWIN_TEST_WORKERS', workers))))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(worker, cases))
