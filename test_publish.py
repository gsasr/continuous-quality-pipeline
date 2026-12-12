from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json
from publish import KEEP,assemble,load_history,sort_runs,valid

def run(stamp='2026-12-12T12:00:00+00:00'):
    return {'schema_version':1,'source':'live','ran_at':stamp,'projects':[],'regressions':[]}

class HistoryTest(TestCase):
    def test_accept_only_actual_timestamped_runs(self):
        self.assertTrue(valid(run()))
        self.assertFalse(valid({**run(),'source':'sample'}))
        self.assertFalse(valid(run('2026-12-12T12:00:00')))
        self.assertFalse(valid(run('abc')))
    def test_merge_dedupe_time_sort_and_cap(self):
        a=[run(f'2026-12-{i:02}T12:00:00Z') for i in range(1,25)]
        v=sort_runs(a+a)
        self.assertEqual(len(v),KEEP)
        self.assertEqual(v[0],a[-1])
    def test_assemble_preserves_historical_run(self):
        with TemporaryDirectory() as q:
            t=Path(q)
            (t/'base').write_text(json.dumps({'runs':[run()]}))
            v=run('2026-12-13T00:00:00Z')
            (t/'new').write_text(json.dumps(v))
            assemble(t/'base',t/'new',t/'dist')
            self.assertEqual([x['ran_at'] for x in load_history(t/'dist/history.json')],[v['ran_at'],run()['ran_at']])
    def test_invalid_history_never_gets_rewritten(self):
        with TemporaryDirectory() as q:
            t=Path(q)/'bad'
            t.write_text(json.dumps({'runs':[{**run(),'source':'dummy'}]}))
            with self.assertRaises(ValueError):load_history(t)
