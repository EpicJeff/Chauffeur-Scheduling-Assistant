import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from harness import check
from argyle_look_helpers import LookFixture
from fastapi.testclient import TestClient
from services import storage, argyle_look as looks
import main

class LastRoutes(LookFixture, unittest.TestCase):
    def test_general_routes_keep_look(self):
        client=TestClient(main.app)
        headers={'X-Member-Token':storage.create_member_token('look-test')}
        looks.set_own('look-test',{'tint':'#123456'})
        looks.set_household({'tint':'#654321'})
        before=looks.household()
        with patch.object(storage,'update_settings',side_effect=lambda d:self.settings.update(d)), patch.object(main,'trigger_background_refresh'):
            r=client.put('/api/members/look-test',headers=headers,json={'argyle_look':None,'name':'Test'})
            self.assertEqual(r.status_code,200)
            self.assertEqual(looks.own(storage.get_member('look-test'))['tint'],'#123456')
            self.assertEqual(storage.get_member('look-test')['name'],'Test')
            r=client.post('/api/settings',headers=headers,json={'argyle_look':None,'school_state':'CA'})
            self.assertEqual(r.status_code,200)
            self.assertEqual(looks.household(),before)
            self.assertEqual(self.settings['school_state'],'CA')
    def test_reset_and_empty_picture(self):
        client=TestClient(main.app)
        self.settings['auth_enforce']=False
        self.assertEqual(client.post('/api/argyle/look',json={'look':None}).status_code,200)
        self.settings['auth_enforce']=True
        self.assertIn(client.post('/api/argyle/look',json={'look':None}).status_code,(401,403))
        headers={'X-Member-Token':storage.create_member_token('look-test')}
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks,'root',lambda:Path(tmp)):
            k=looks.key({}); p=looks.picture_path(k,'idle_light');p.parent.mkdir();p.write_bytes(b'')
            r=client.get('/api/argyle/look/pictures/'+k+'/idle_light.webp',headers=headers)
            self.assertEqual(r.status_code,404)
            self.assertIn('no-store',r.headers['cache-control'])
        self.assertEqual(main.USAGE_PAGE_SLUGS['/people'],'people')

if __name__=='__main__': unittest.main()
