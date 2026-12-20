import json, subprocess, sys, tempfile, unittest
from pathlib import Path
import lattice

class LatticeTests(unittest.TestCase):
 def setUp(self):
  self.db=lattice.connect(':memory:')
  self.old='Introduction: abc.\nFirst fact: red.\nSecond fact: blue.\nThird fact: green.\nConclusion: done.'
  lattice.add_source(self.db,'course',self.old)
 def tearDown(self): self.db.close()
 def add(self,quote): return lattice.add_card(self.db,'course',quote,'Lesson body',quote)
 def test_three_changes_and_unrelated(self):
  for s in ('red','blue','green','Introduction'): self.add(s)
  lattice.add_source(self.db,'course',self.old.replace('red','amber').replace('blue','cyan').replace('green','lime'))
  states=[x['status'] for x in lattice.queue(self.db)]
  self.assertEqual(states,['changed','changed','changed','unchanged'])
 def test_duplicate_and_missing_passage_rejected(self):
  lattice.add_source(self.db,'duplicate','x x')
  for quote in ('x','missing',''):
   with self.assertRaises(ValueError): lattice.add_card(self.db,'duplicate','T','B',quote)
 def test_unique_quote_in_a_different_context_needs_review(self):
  lattice.add_source(self.db, 'signals', 'Stop: red. Go: green.')
  lattice.add_card(self.db, 'signals', 'Stop', 'Lesson', 'red')
  lattice.add_source(self.db, 'signals', 'Stop: amber. Go: red.')
  row, = lattice.queue(self.db)
  self.assertEqual((row['status'], row['candidate'], row['review']), ('unresolvable', None, None))
  self.assertEqual(lattice.classify('red means stop. green means go.',
                                    'amber means stop. red means go.', 0, 3), ('unresolvable', None))

 def test_unique_quote_keeps_context_despite_unrelated_edits(self):
  old = 'Stop: red. Go: green.'
  for new in ('Intro. Stop: red. Go: blue.', 'Go: green. Stop: red.'):
   self.assertEqual(lattice.classify(old, new, 6, 9), ('unchanged', 'red'))

 def test_duplicate_new_passage_is_unresolvable(self):
  self.add('red'); lattice.add_source(self.db,'course',self.old+' red')
  self.assertEqual(lattice.queue(self.db)[0]['status'],'unresolvable')
 def test_overlapping_passages_are_not_unique_anchors(self):
  lattice.add_source(self.db, 'spelling', 'Practice letters: anana.')
  with self.assertRaisesRegex(ValueError, 'exactly once'):
   lattice.add_card(self.db, 'spelling', 'Spelling drill', 'Fictional example', 'ana')
  self.assertEqual(lattice.queue(self.db), [])

 def test_new_overlapping_passage_or_boundary_is_unresolvable(self):
  lattice.add_source(self.db, 'spelling', 'Practice letters: canary.')
  lattice.add_card(self.db, 'spelling', 'Spelling drill', 'Fictional example', 'ana')
  lattice.add_source(self.db, 'spelling', 'Practice letters: anana.')
  row = lattice.queue(self.db)[0]
  self.assertEqual((row['status'], row['candidate']), ('unresolvable', None))
  self.assertEqual(lattice.classify('abaQz', 'ababaYz', 3, 4), ('unresolvable', None))

 def test_deleted_boundaries_unresolvable(self):
  self.add('red'); lattice.add_source(self.db,'course','completely different')
  self.assertEqual(lattice.queue(self.db)[0]['status'],'unresolvable')
 def test_review_is_version_specific_and_history_preserved(self):
  edge=self.add('red'); v=lattice.add_source(self.db,'course',self.old.replace('red','amber'))
  self.db.execute('INSERT INTO reviews(edge_id,version_id,status,note) VALUES (?,?,?,?)',(edge,v,'changed','checked'))
  self.assertEqual(lattice.queue(self.db)[0]['review']['note'],'checked')
  lattice.add_source(self.db,'course',self.old.replace('red','orange'))
  self.assertIsNone(lattice.queue(self.db)[0]['review'])
  self.assertEqual(self.db.execute('SELECT count(*) FROM reviews').fetchone()[0],1)
 def test_queue_cli_keeps_json_and_counts_only_pending_changes(self):
  with tempfile.TemporaryDirectory() as folder:
   path = Path(folder) / 'queue.sqlite3'
   db = lattice.connect(path)
   def check_queue(hint):
    result = subprocess.run([sys.executable, lattice.__file__, '--db', path, 'queue'],
                            capture_output=True, text=True, timeout=10, check=True)
    self.assertEqual(result.stdout, json.dumps(lattice.queue(db), indent=2, ensure_ascii=False) + '\n')
    self.assertEqual(result.stderr, hint + '\n')
   try:
    check_queue('Queue: 0 of 0 awaiting review.')
    lattice.add_source(db, 'course', self.old)
    for quote in ('Introduction', 'red', 'blue'):
     lattice.add_card(db, 'course', quote, 'Lesson', quote)
    latest = lattice.add_source(db, 'course', self.old.replace('red', 'amber') + ' blue')
    check_queue('Queue: 2 of 3 awaiting review (1 changed, 1 unresolvable). Start with edge 2 (unreviewed) "red" -> "amber".')
    with db:
     db.execute("INSERT INTO reviews(edge_id,version_id,status,note) VALUES (2,?,'changed','checked')", (latest,))
    check_queue('Queue: 1 of 3 awaiting review (0 changed, 1 unresolvable). Start with edge 3 (unreviewed) "blue" -> unresolvable.')
   finally:
    db.close()

 def test_html_and_pdf(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.html'; p.write_text('<p>Hello</p><script>secret</script>',encoding='utf8')
   self.assertIn('Hello',lattice.read_source(p)); self.assertNotIn('secret',lattice.read_source(p))
   with self.assertRaises(ValueError): lattice.read_source(Path(d)/'a.pdf')
if __name__=='__main__': unittest.main()
