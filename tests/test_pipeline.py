import unittest
from pathlib import Path
from analyze import ingest,screen
ROOT=Path(__file__).resolve().parents[1]
class Screening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d,bad,q=ingest(ROOT/'data/synthetic.csv');cls.d,cls.flags=screen(d);cls.bad=bad;cls.q=q
    def test_integrity(self):
        self.assertEqual(len(self.d),907);self.assertEqual(len(self.bad),0);self.assertFalse(self.q['row_count_matches_dashboard']);self.assertEqual(self.d.source_row.nunique(),907)
    def test_duplicate(self):
        self.assertTrue(self.d.loc[self.d.merchant.eq('TEST DUP'),'duplicate_candidate'].all())
    def test_split(self):
        s=self.d.loc[self.d.merchant.eq('TEST SPLIT')];self.assertTrue(s.split_1000.all());self.assertFalse(s.split_5000.any());self.assertFalse(s.above_1000.any())
    def test_large(self):
        s=self.d.loc[self.d.merchant.eq('TEST LARGE')];self.assertTrue(s.above_5000.all());self.assertTrue(s.peer_high.all())
    def test_credit(self):
        self.assertTrue(self.d.loc[self.d.merchant.eq('TEST CREDIT'),'credit_no_matching_charge_90d'].all())
    def test_near(self):
        self.assertTrue(self.d.loc[self.d.merchant.eq('TEST NEAR'),'near_1000'].all())
    def test_model(self):
        self.assertEqual(int(self.d.isolation_top_1pct.sum()),10)
