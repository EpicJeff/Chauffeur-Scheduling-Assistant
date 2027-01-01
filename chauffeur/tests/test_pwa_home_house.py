"""Run the home's house loader and dismissal wiring in Node."""
from harness import check
from pathlib import Path
import subprocess
import unittest

class HomeHouse(unittest.TestCase):
    def test_hold_forbidden_and_dismissal_wiring(self):
        root=Path(__file__).resolve().parents[1]
        source=(root/'static/pwa_home.js').read_text(encoding='utf-8')
        loader=source[source.index('    async function loadHouseAsks()'):source.index('    let homeSuggestion')]
        dismiss=next(line.strip() for line in source.splitlines() if "dismissed.card === 'house_ask'" in line)
        summary=next(line.strip() for line in source.splitlines() if 'const summary = !waitingLead' in line)
        filtering=next(line.strip() for line in source.splitlines() if 'greetingCandidates = allCandidates.filter' in line)
        cards=(root/'static/pwa_cards.js').read_text(encoding='utf-8')
        script=cards+'\n'+r"""
const assert=require('assert');
let houseAsks=[{id:'accepted'}],houseAsksDenied=false,pwaHouseAskShowing=1;
const pwaHouseAskAllowed=()=>true, epoch=1,currentId=()=> 'quill',live=()=>true,base=()=>'/';
let pendingGreetingRedraw=false,pendingGreetingLead=false,pendingGreetingPreserve=false,redraws=0,reads=0;
const flushGreetingRedraw=()=>{redraws++;};let response={ok:true,status:200,json:async()=>({asks:[{id:'new',state:'open'}]})};
const fetch=async()=>{reads++;return response;};
"""+loader+r"""
(async()=>{
 await loadHouseAsks();assert.deepEqual(houseAsks,[{id:'accepted'}]);assert.equal(redraws,0);
 response={ok:false,status:403};await loadHouseAsks();assert(houseAsksDenied);assert.equal(redraws,0);assert.equal(pwaHouseAskShowing,1);
 const n=reads;await loadHouseAsks();assert.equal(reads,n);
 const dismissedHouseQuestions=new Set(),dismissedGreetingKeys=new Set();
 const candidateKey=c=>c.card+JSON.stringify(c.params);
 let dismissed={card:'house_ask',params:{questions:'a,b'}};
"""+dismiss+r"""
 assert.deepEqual([...dismissedHouseQuestions],['a','b']);assert.equal(dismissedGreetingKeys.size,0);
 let allCandidates=[{card:'house_ask',params:{id:'a'}},{card:'house_ask',params:{questions:'a,b'}},{card:'house_ask',params:{questions:'a,c'}},{card:'day',params:{}}],greetingCandidates;
"""+filtering+r"""
 assert.equal(greetingCandidates.length,2);assert.equal(greetingCandidates[0].params.questions,'a,c');
 const waitingLead=false,greetingIdx=0,rows=[],needs=[],clockOpts={};const briefLine=()=> 'Daily summary';
"""+summary+r"""
 assert.equal(summary,'');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node','-'],input=script,text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__=='__main__':unittest.main()
