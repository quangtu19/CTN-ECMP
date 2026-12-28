import unittest
from phase4 import HYPOTHESES, entropy, eig, update_posterior, make_candidates
import random

class TestEIG(unittest.TestCase):
    def test_entropy(self):
        self.assertAlmostEqual(entropy([0.25]*4),2.0)
    def test_eig_nonnegative(self):
        prior={h:0.25 for h in HYPOTHESES}
        for var in ('sport','dport','both'):
            self.assertTrue(0 <= eig(prior,var) <= 2.0)
    def test_update_normalized(self):
        prior={h:0.25 for h in HYPOTHESES}
        post=update_posterior(prior,'sport',True)
        self.assertAlmostEqual(sum(post.values()),1.0)
        self.assertLess(post['H_L3'], post['H_SPORT'])
    def test_candidates_distinct(self):
        rows=make_candidates(40000,33434,random.Random(42))
        self.assertEqual(len(rows),240)
        self.assertEqual(len(set((a,b) for _,a,b in rows)),240)

if __name__=='__main__': unittest.main()
