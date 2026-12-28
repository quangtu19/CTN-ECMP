#!/usr/bin/env python3
"""Pure, offline unit tests; does not touch Docker."""
import math
from ctn_gd5_probe_4ecmp import HYP, EGRESSES, GROUPS, entropy, bayes_update, information_gain, outcome_prob
p={h:.25 for h in HYP}
for group in GROUPS:
    for h in HYP:
        assert math.isclose(sum(outcome_prob(h,group,o,'eth2') for o in EGRESSES),1.0,abs_tol=1e-12)
    assert information_gain(p,group,'eth2') >= -1e-10
assert math.isclose(entropy(p.values()),2.0)
new=bayes_update(p,'sport','eth4','eth2')
assert new['H_SPORT']>new['H_L3'] and new['H_BOTH']>new['H_DPORT']
new=bayes_update(new,'dport','eth3','eth2')
assert new['H_BOTH'] == max(new.values())
print('MODEL TEST PASS: categorical probabilities, entropy, EIG and updates')
