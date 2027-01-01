from harness import check
import unittest
from unittest.mock import patch
from services import agent_tools_v2 as tools, storage, house_learned, control_rules
from services import agent_router, voice_tools, missions
from types import SimpleNamespace

class Tool(unittest.TestCase):
    def test_watch_for_real_router_and_finder(self):
        import test_house_finder as fixture
        from services import house_finder
        def model(prompt,tools,system_prompt):
            return {'message':'Reply.', 'tool_calls':[] if 'Tool Result' in prompt else [{'name':'house_watch','arguments':{'action':'watch_for','text':'garage'}}]}
        for proven in (False,True):
            with fixture.Fake() as house:
                house.members[0]['name']='Quill Testerson'
                house_finder.start(); house_learned._looking=False
                with patch.object(storage,'get_member',return_value=house.members[0]), patch.object(house_learned,'background',side_effect=lambda fn,*args:fn(*args)), patch.object(agent_router,'call_gemma_with_fallback',side_effect=model):
                    agent_router.process_agent_request('Watch the garage',source='pwa',acting_member=house.members[0],proven=proven)
                job=house_learned._request
                self.assertEqual(job['state'],'done',job)
                self.assertIsNotNone(storage.get_house_check(job['check_id']))

    def test_shared_channel_and_unknown_voice(self):
        from services import subjects
        parent={'id':'quill','role':'parent','name':'Quill'}
        with patch.object(storage,'get_member',return_value=parent), patch.object(storage,'member_has_access',return_value=True), patch.object(subjects,'channel_humans',return_value=[parent,{'id':'testerson','role':'child'}]), patch.object(house_learned,'tool',return_value={'matches':[{'title':'Quill secret check'}]}) as tool:
            for action in ('list','answer','set_mode','forget'):
                result=tools.house_watch(action=action,acting_member=parent,focus_key='conv:quill')
                self.assertEqual(result['message'],'Your checks are on the Learned page.' if action=='list' else 'Choose the check on the Learned page.')
                self.assertNotIn('matches',result)
                self.assertNotIn('Quill secret',str(result))
            self.assertEqual(tool.call_count,3)
        ctx=SimpleNamespace(level='unknown',recognized_this_turn=False,paired=True,member_id=None)
        result=tools.house_watch(voice_context=ctx,source='voice')
        self.assertEqual(result['needs'],'identify')
        self.assertIn('Who is this?',result['message'])

    def test_matching_stems_and_only_question(self):
        parent={'id':'quill','role':'parent','name':'Quill'}
        who=control_rules.Who('parent','quill',None,True)
        rows=[{'id':'lamp','title':'Quill lamp'},{'id':'pool','title':'Pool light is on'}]
        with patch.object(storage,'get_member',return_value=parent), patch.object(storage,'member_has_access',return_value=True), patch.object(storage,'get_house_checks',return_value=rows), patch.object(house_learned,'forget',return_value={'message':'This check is retired.'}) as forget:
            for query,expected in [('the lamps','lamp'),('about pool lights','pool')]:
                house_learned.tool(who,{'action':'forget','check':query})
                self.assertEqual(forget.call_args.args[1],expected)
        with patch.object(storage,'get_member',return_value=parent), patch.object(storage,'member_has_access',return_value=True), patch.object(storage,'get_house_asks',return_value=[{'id':'ask-quill','state':'open','recipients':['quill'],'check_id':'lamp'}]), patch.object(house_learned,'answer',return_value={'message':'I have sent it.'}) as answer:
            house_learned.tool(who,{'action':'answer','answer':'do'})
            self.assertEqual(answer.call_args.args[1],'ask-quill')

    def test_real_router_each_role(self):
        def model(prompt, tools, system_prompt):
            return {'message':'', 'tool_calls': [] if 'Tool Result' in prompt else [{'name':'house_watch','arguments':{'action':'list'}}]}
        for role in ('parent','adult','child','helper','guest',None):
            member=dict(id='testerson',name='Testerson',role=role) if role else None
            with patch.object(storage,'get_member',return_value=member), patch.object(storage,'member_has_access',return_value=True), patch.object(house_learned,'overview',return_value={'checks':[]}) as overview, patch.object(house_learned,'asks',return_value={'asks':[]}), patch.object(agent_router,'call_gemma_with_fallback',side_effect=model):
                result=agent_router.process_agent_request('What are you watching?',source='pwa',acting_member=member,proven=True)
                self.assertEqual(overview.call_count,1 if role=='parent' else 0,(role,result))

    def test_voice_contexts_and_missions(self):
        self.assertNotIn('house_watch',missions.proposable_tools())
        member=dict(id='quill',name='Quill',role='parent')
        for level,recognized in [('unknown',False),('named',True),('verified',True)]:
            ctx=SimpleNamespace(level=level,recognized_this_turn=recognized,member_id='quill' if recognized else None,paired=True,ha_instance_id='',service_revision='',provenance=lambda:{},verified_member=lambda:member if level=='verified' else None,member=lambda:member if recognized else None)
            with patch.object(storage,'get_member',return_value=member), patch.object(storage,'member_has_access',return_value=True), patch.object(house_learned,'overview',return_value={'checks':[]}), patch.object(house_learned,'asks',return_value={'asks':[]}):
                result=voice_tools.dispatch('house_watch',{'action':'list'},ctx)
                self.assertEqual(result['status'],'ok' if recognized else 'refused',result)

    def test_real_entry_and_roles(self):
        for role in ('parent','adult','child','helper','guest'):
            member=dict(id='quill',name='Quill',role=role)
            with patch.object(storage,'get_member',return_value=member), patch.object(storage,'member_has_access',return_value=True), patch.object(house_learned,'overview',return_value={'checks':[], 'asks':[]}) as overview:
                result=tools.execute_tool('house_watch',{'action':'list'},actor=member)
                self.assertEqual(result.get('status'), 'ok' if role=='parent' else 'refused',result)
        result=tools.execute_tool('house_watch',{'action':'list'},actor=None)
        self.assertEqual(result['status'],'refused',result)

    def test_description_and_mission_exclusion(self):
        tool=next(t for t in tools.get_available_tools() if t['name']=='house_watch')
        self.assertLess(len(tool['description']),900)
        self.assertIn('take over means set_mode always',tool['description'])
        with patch.object(storage,'get_mission',return_value={'id':'quill'}):
            result=tools.execute_tool('house_watch',{'action':'list'},actor={'id':'quill','role':'parent'},mission_id='quill')
        self.assertEqual(result['status'],'refused',result)

if __name__=='__main__': unittest.main()
