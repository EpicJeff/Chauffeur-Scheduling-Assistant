"""Habit rows reuse learned controls, permissions and confirmation."""
from test_house_learned_js import run_js

def run():
    run_js('''
const assert = require('assert');
const offer={id:'quill',title:'Quill light',source:'habit',habit_offer:true,mode:'ask',importance:'minor',new:true,habit:{days_done:18,days_counted:21,around:'23:00'}};
assert.equal(HL.groupChecks([offer,{id:'other',importance:'urgent',mode:'ask'}])[0].key,'habits');
assert.equal(HL.habitSummary(offer),'Done by hand on 18 of 21 days, around 23:00');
assert(HL.habitSummary({...offer,habit:{...offer.habit,days:['mon','tue','wed','thu','fri'],night:true}}).startsWith('Monday to Friday nights.'));
assert.strictEqual(HL.silentReasonText({habit_offer:true,speaks:false,silent_reason:'Waiting'}),'');
assert(HL.habitSummary({...offer,habit:{...offer.habit,around:'07:00',days:['mon','tue','wed','thu','fri'],night:false}}).startsWith('Monday to Friday. '));
assert(HL.habitSummary({...offer,habit:{...offer.habit,days:['sat','sun'],night:true}}).startsWith('Weekend nights.'));
assert.equal(HL.replaySummary({status:'ready',days:10,asks_count:4,true_days:10,tested_days:10,recent:[{at:'secret'}],drives_assumed:true}).text,'The rest of this was true on 10 of 10 days. It asks only before a drive.');
assert.deepEqual(HL.replaySummary({status:'ready',days:10,drives_assumed:true,recent:[{at:'secret'}]}).recent,[]);
assert.equal(HL.groupChecks([{...offer,mode:'always',habit_offer:false,new:false}])[0].key,'minor');
assert.equal(HL.groupChecks([{...offer,mode:'off'}],'off')[0].key,'habits');
''')

if __name__=='__main__':
    run(); print('house habits Node helpers passed')
