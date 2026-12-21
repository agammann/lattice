import io, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
import app

class HTTPTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(); self.db=str(Path(self.temp.name)/'test.sqlite3')
 def tearDown(self): self.temp.cleanup()
 def request(self,path,data=None,token=True,host='127.0.0.1:8765'):
  handler=object.__new__(app.make_handler(self.db)); handler.server=SimpleNamespace(server_port=8765); handler.path=path
  raw=json.dumps(data).encode() if data is not None else b''
  handler.headers={'Host':host,'Content-Length':str(len(raw)),'X-Lattice-Token':app.TOKEN if token else 'invalid'}; handler.rfile=io.BytesIO(raw); handler.wfile=io.BytesIO(); result={}
  handler.reply=lambda status,payload,content_type=None: result.update(status=status,payload=payload)
  (handler.do_POST if data is not None else handler.do_GET)(); return result
 def test_invalid_database_returns_json_errors(self):
  contents = b"Plain text fixture\n"
  Path(self.db).write_bytes(contents)
  for path, data in [('/api/state', None), ('/api/export', None), ('/api/sample', {})]:
   with self.subTest(path=path):
    result = self.request(path, data)
    self.assertEqual(result['status'], 500 if data is None else 400)
    self.assertIn('database', result['payload']['error'].lower())
    self.assertEqual(Path(self.db).read_bytes(), contents)

 def test_invalid_card_fields_preserve_history(self):
  self.assertEqual(self.request('/api/sample', {})['status'], 200)
  before = self.request('/api/export')['payload']
  for path in ('/api/card', '/api/edit'):
   self.assertEqual(self.request(path, [])['status'], 400)
   for field in ('title', 'body'):
    for value in ('', ' \t\n', None, 3):
     with self.subTest(path=path, field=field, value=value):
      data = dict(edge=1, source='course', passage='amber', title='Title', body='Text')
      data[field] = value
      result = self.request(path, data)
      self.assertEqual(result['status'], 400)
      self.assertIn('Title and card text', result['payload']['error'])
      self.assertEqual(self.request('/api/export')['payload'], before)

 def test_sample_only_in_empty_project(self):
  self.assertEqual(self.request('/api/sample',{},token=False)['status'],403)
  self.assertEqual(self.request('/api/sample',{})['status'],200)
  self.assertEqual(self.request('/api/sample',{})['status'],400)
  exported=self.request('/api/export')['payload']
  self.assertEqual(len(exported['versions']),2)
  row,=exported['queue']
  self.assertEqual((row['old_passage'],row['candidate'],row['status']),('red','amber','changed'))
 def test_sample_rolls_back_on_failure(self):
  from unittest.mock import patch
  with patch.object(app.lattice,'add_card',side_effect=ValueError('Unavailable')):
   self.assertEqual(self.request('/api/sample',{})['status'],400)
  self.assertEqual(self.request('/api/state')['payload']['sources'],[])
 def test_full_api_workflow_and_history(self):
  old='Introduction: abc.\nFirst fact: red.\nSecond fact: blue.\nThird fact: green.\nConclusion: done.'
  self.assertEqual(self.request('/api/import',{'name':'course','text':old})['status'],200)
  for word in ('red','blue','green','Introduction'):
   self.assertEqual(self.request('/api/card',{'source':'course','title':word,'body':'lesson','passage':word})['status'],200)
  self.request('/api/import',{'name':'course','text':old.replace('red','amber').replace('blue','cyan').replace('green','lime')})
  q=self.request('/api/state')['payload']['queue']; self.assertEqual([r['status'] for r in q],['changed','changed','changed','unchanged'])
  self.assertEqual(self.request('/api/edit',{'edge':1,'title':'Edited','body':'revised'})['status'],200)
  self.assertEqual(self.request('/api/review',{'edge':1,'version':2,'note':'checked'})['status'],200)
  evidence=self.request('/api/export')['payload']; self.assertEqual(evidence['card_revisions'][0]['title'],'red'); self.assertEqual(evidence['reviews'][0]['note'],'checked')
  self.request('/api/import',{'name':'course','text':old+' red'})
  self.assertEqual(self.request('/api/state')['payload']['queue'][0]['status'],'unresolvable')
  self.assertEqual(self.request('/api/review',{'edge':1,'version':2,'note':'stale'})['status'],400)
 def test_rejects_invalid_session_and_host(self):
  self.assertEqual(self.request('/api/import',{'name':'a','text':'b'},token=False)['status'],403)
  self.assertEqual(self.request('/api/state',host='evil.example')['status'],403)
if __name__=='__main__': unittest.main()
