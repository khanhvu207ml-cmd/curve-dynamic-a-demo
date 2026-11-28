import json
from pathlib import Path
import sys
import time
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


class EvidenceResult(unittest.TextTestResult):
    def startTest(self,test):
        super().startTest(test)
        self.started=time.perf_counter()
    def addSuccess(self,test):
        super().addSuccess(test)
        cases.append({'test':test.id(),'status':'PASS','elapsed_seconds':time.perf_counter()-self.started})
    def addFailure(self,test,err):
        super().addFailure(test,err)
        cases.append({'test':test.id(),'status':'FAIL','message':self._exc_info_to_string(err,test)})
    def addError(self,test,err):
        super().addError(test,err)
        cases.append({'test':test.id(),'status':'ERROR','message':self._exc_info_to_string(err,test)})


if __name__=='__main__':
    root=Path(__file__).resolve().parents[1]
    cases=[]
    suite=unittest.defaultTestLoader.discover(str(root/'tests'))
    result=unittest.TextTestRunner(verbosity=2,resultclass=EvidenceResult).run(suite)
    (root/'evidence/unit_tests.json').write_text(json.dumps({'tests_run':result.testsRun,
        'success':result.wasSuccessful(),'cases':cases},indent=2),encoding='utf-8')
    raise SystemExit(0 if result.wasSuccessful() else 1)
