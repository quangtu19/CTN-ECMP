import copy,math,random,unittest
import model_reference as R
import model as O

class EquivalenceTests(unittest.TestCase):
 def test_random_histories_parameters_and_all_predictions(self):
  rng=random.Random(472109)
  for k in (2,4):
   interfaces=('eth2','eth3','eth4','eth5')[:k]
   for eps in (.005,.02,.05,.1):
    for seed in (12001,13001,15001):
     pool,hold=R.pools(seed);history=R.observation_history('eth2');posterior=R.prior()
     for step in range(12):
      flow=rng.choice(pool);outcome=rng.choice(interfaces)
      for h in R.HYPOTHESES:self.assertEqual(R.conditional(h,flow,history,interfaces,eps),O.conditional(h,flow,history,interfaces,eps))
      self.assertEqual(R.predictive(posterior,flow,history,interfaces,eps),O.predictive(posterior,flow,history,interfaces,eps))
      self.assertEqual(R.flow_gain(posterior,flow,history,interfaces,eps),O.flow_gain(posterior,flow,history,interfaces,eps))
      a=R.update_observation(posterior,flow,outcome,history,interfaces,eps);b=O.update_observation(posterior,flow,outcome,history,interfaces,eps)
      self.assertEqual(a,b);posterior=a;history.append((flow,outcome))
     held=[dict(f,egress=rng.choice(interfaces)) for f in hold]
     self.assertEqual(R.scores(posterior,held,'eth2',interfaces,'H_BOTH',history,eps),O.scores(posterior,held,'eth2',interfaces,'H_BOTH',history,eps))
 def test_selection_ties_rng_and_candidate_order(self):
  for k in (2,4):
   interfaces=('eth2','eth3','eth4','eth5')[:k]
   for mode in R.METHODS:
    pool,_=R.pools(15001);p=R.prior();history=R.observation_history('eth2');rng_a=R.method_rng(15001,mode);rng_b=O.method_rng(15001,mode)
    for step in range(10):
     if step%2:pool.reverse()
     a=R.choose(mode,pool,p,'eth2',interfaces,rng_a,history);b=O.choose(mode,pool,p,'eth2',interfaces,rng_b,history)
     self.assertEqual(a,b);self.assertEqual(rng_a.getstate(),rng_b.getstate())
     outcome=interfaces[step%k];p=R.update_observation(p,a,outcome,history,interfaces);history.append((a,outcome));pool.remove(a)
 def test_no_stale_cache_after_mutation(self):
  f=dict(sport=41001,dport=42001);history=R.observation_history('eth2');p=R.prior();i=('eth2','eth3')
  O.flow_gain(p,f,history,i)
  history.append((f,'eth3'));history[0][0]['sport']=41001
  self.assertEqual(O.flow_gain(p,f,history,i),R.flow_gain(p,f,history,i))
  p['H_L3']=.4;p['H_SPORT']=.1
  context=O._Context(history,i,.02)
  self.assertEqual(context.gain(p,f),R.flow_gain(p,f,history,i))
  p['H_L3']=.1;p['H_SPORT']=.4
  self.assertEqual(context.gain(p,f),R.flow_gain(p,f,history,i))
 def test_bad_epsilon_and_inputs_not_mutated(self):
  f=dict(sport=40000,dport=33434);h=R.observation_history('eth2');before=copy.deepcopy(h)
  for eps in (True,0,1,float('nan')):
   with self.assertRaises(ValueError):O.flow_gain(R.prior(),f,h,('eth2','eth3'),eps)
  O.candidate_gains(R.prior(),[f],h,('eth2','eth3'));self.assertEqual(h,before)

if __name__=='__main__':unittest.main(verbosity=2)
