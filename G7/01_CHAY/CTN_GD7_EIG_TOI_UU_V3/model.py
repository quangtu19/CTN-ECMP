"""Declared finite hash-field inference model on K equal-weight egresses."""
import math
import random
HYPOTHESES = ('H_L3', 'H_SPORT', 'H_DPORT', 'H_BOTH')
METHODS = ('sequential', 'random', 'eig')
PROFILES = {'l3': 7, 'sport': 23, 'dport': 39, 'both': 55}
TRUTH = dict(zip(PROFILES, HYPOTHESES))
GROUPS = ('sport', 'dport', 'both')
BUDGETS = (2, 4, 8, 16, 32)
EPSILON = .02
MAP_TOLERANCE = 1e-12

def map_decision(posterior):
    """Locked label order; ties are diagnostic within absolute 1e-12."""
    peak=max(posterior.values())
    exact=[h for h in HYPOTHESES if posterior[h]==peak]
    near=[h for h in HYPOTHESES if peak-posterior[h]<=MAP_TOLERANCE]
    return exact[0],near
BASE_SPORT = 40000
BASE_DPORT = 33434

def prior(values=None):
    if values is None:return dict.fromkeys(HYPOTHESES,.25)
    if set(values)!=set(HYPOTHESES) or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in values.values()):raise ValueError('Invalid positive prior')
    total=sum(values.values())
    return {h:values[h]/total for h in HYPOTHESES}

def relevant(hypothesis, group):
    return (hypothesis == 'H_BOTH' or
            hypothesis == 'H_SPORT' and group in ('sport', 'both') or
            hypothesis == 'H_DPORT' and group in ('dport', 'both'))

def likelihood(hypothesis, group, old, interfaces, epsilon=EPSILON):
    k = len(interfaces)
    if relevant(hypothesis, group):
        return dict.fromkeys(interfaces, 1 / k)
    return {i: (1 - epsilon) * int(i == old) + epsilon / k for i in interfaces}

def entropy(probabilities):
    return -sum(p * math.log2(p) for p in probabilities if p > 0)

def pools(seed):
    """Common disjoint pools, 96 train candidates and 24 holdout candidates."""
    rng = random.Random(seed)
    sports = rng.sample(range(41000, 61000), 80)
    dports = rng.sample(range(35000, 55000), 80)
    train, hold = [], []
    for g, group in enumerate(GROUPS):
        for index in range(40):
            sp = BASE_SPORT if group == 'dport' else sports[index + (40 if group == 'both' else 0)]
            dp = BASE_DPORT if group == 'sport' else dports[index + (40 if group == 'both' else 0)]
            row = dict(flow_id=g * 40 + index + 1, group=group, sport=sp, dport=dp)
            (train if index < 32 else hold).append(row)
    return train, hold

def method_order(seed):
    orders = (('sequential', 'random', 'eig'), ('sequential', 'eig', 'random'),
              ('random', 'sequential', 'eig'), ('random', 'eig', 'sequential'),
              ('eig', 'sequential', 'random'), ('eig', 'random', 'sequential'))
    return list(orders[seed % 6])

def method_rng(seed, mode):
    return random.Random(seed * 1009 + METHODS.index(mode) * 200003 + 97)

# V3 exact marginalization for the declared random-function model.
# A latent next-hop is shared by every observation with the same effective key.
# epsilon is an independent contamination component of this model, not measured loss.
def effective_key(hypothesis, flow):
    source = flow['sport'] if hypothesis in ('H_SPORT', 'H_BOTH') else None
    destination = flow['dport'] if hypothesis in ('H_DPORT', 'H_BOTH') else None
    return source, destination

def baseline_flow():
    return dict(flow_id=0, group='baseline', sport=BASE_SPORT, dport=BASE_DPORT)

def observation_history(old):
    # Three physical baseline repetitions validate stability. Exactly one reference
    # enters the model, so validation repeats do not count as independent evidence.
    return [(baseline_flow(), old)]

def _check_epsilon(epsilon):
    if type(epsilon) not in (int,float) or not math.isfinite(epsilon) or not 0<epsilon<1:
        raise ValueError('epsilon must lie strictly between 0 and 1')

class _Context:
    """Per-call sufficient statistics; no persistent cache across observations."""
    def __init__(self,history,interfaces,epsilon):
        _check_epsilon(epsilon)
        self.interfaces=tuple(interfaces);self.epsilon=epsilon
        counts_by_hypothesis = {h: {} for h in HYPOTHESES}
        branch_index = {outcome: index for index, outcome in enumerate(self.interfaces)}
        self.conditionals = {}
        self.zero_vector = (0,) * len(self.interfaces)
        for previous, outcome in history:
            index = branch_index[outcome]
            for h in HYPOTHESES:
                key = effective_key(h, previous)
                counts = counts_by_hypothesis[h].get(key)
                if counts is None:
                    counts = list(self.zero_vector)
                    counts_by_hypothesis[h][key] = counts
                counts[index] += 1
        self.vectors = {
            h: {key: tuple(counts) for key, counts in by_key.items()}
            for h, by_key in counts_by_hypothesis.items()
        }
    def conditional(self,hypothesis,flow):
        vector = self.vectors[hypothesis].get(effective_key(hypothesis, flow), self.zero_vector)
        return self.conditional_from_vector(vector)

    def conditional_from_vector(self, vector):
        if vector not in self.conditionals:
            # Identical summation order and arithmetic as the frozen reference.
            counts=dict(zip(self.interfaces,vector));epsilon=self.epsilon;interfaces=self.interfaces
            logweights={latent:sum(counts[y]*math.log((1-epsilon)*int(y==latent)+epsilon/len(interfaces)) for y in interfaces) for latent in interfaces}
            highest=max(logweights.values())
            weights={i:math.exp(v-highest) for i,v in logweights.items()};denominator=sum(weights.values())
            latent_probability={i:weights[i]/denominator for i in interfaces}
            self.conditionals[vector]={y:(1-epsilon)*latent_probability[y]+epsilon/len(interfaces) for y in interfaces}
        return self.conditionals[vector]
    def components(self,flow):return {h:self.conditional(h,flow) for h in HYPOTHESES}
    def predictive(self,posterior,flow):
        parts=self.components(flow)
        return {y:sum(posterior[h]*parts[h][y] for h in HYPOTHESES) for y in self.interfaces}
    def gain(self,posterior,flow):
        return self.candidate_gains(posterior, (flow,))[0]

    def candidate_gains(self, posterior, available):
        # These projected keys are in the declared hypothesis order.
        l3, sport, dport, both = (self.vectors[h] for h in HYPOTHESES)
        zero = self.zero_vector
        l3_vector = l3.get((None, None), zero)
        gains = {}
        values = []
        for flow in available:
            source, destination = flow['sport'], flow['dport']
            signature = (l3_vector, sport.get((source, None), zero),
                         dport.get((None, destination), zero),
                         both.get((source, destination), zero))
            if signature not in gains:
                parts = {h: self.conditional_from_vector(vector)
                         for h, vector in zip(HYPOTHESES, signature)}
                predictive = {y: sum(posterior[h] * parts[h][y] for h in HYPOTHESES)
                              for y in self.interfaces}
                gains[signature] = max(0., entropy(predictive.values()) - sum(
                    posterior[h] * entropy(parts[h].values()) for h in HYPOTHESES))
            values.append(gains[signature])
        return values

def conditional(hypothesis,flow,history,interfaces,epsilon=EPSILON):
    return dict(_Context(history,interfaces,epsilon).conditional(hypothesis,flow))

def predictive(posterior,flow,history,interfaces,epsilon=EPSILON):
    return _Context(history,interfaces,epsilon).predictive(posterior,flow)

def update_observation(posterior,flow,observation,history,interfaces,epsilon=EPSILON):
    parts=_Context(history,interfaces,epsilon).components(flow)
    weights={h:posterior[h]*parts[h][observation] for h in HYPOTHESES}
    denominator=sum(weights.values())
    return {h:value/denominator for h,value in weights.items()}

def flow_gain(posterior,flow,history,interfaces,epsilon=EPSILON):
    return _Context(history,interfaces,epsilon).gain(posterior,flow)

def candidate_gains(posterior,available,history,interfaces,epsilon=EPSILON):
    return _Context(history, interfaces, epsilon).candidate_gains(posterior, available)

def choose(mode, available, posterior, old, interfaces, rng, history=None, epsilon=EPSILON):
    history = observation_history(old) if history is None else history
    if mode == 'sequential':
        preferred = (96-len(available)) % len(GROUPS)
        for offset in range(len(GROUPS)):
            choices=[f for f in available if f['group']==GROUPS[(preferred+offset)%len(GROUPS)]]
            if choices:return min(choices,key=lambda f:(f['sport'],f['dport']))
        raise ValueError('No available candidates')
    if mode == 'random':return rng.choice(available)
    if mode != 'eig':raise ValueError('Unknown method: '+mode)
    values=candidate_gains(posterior,available,history,interfaces,epsilon)
    best=max(values)
    return rng.choice([f for f,value in zip(available,values) if abs(value-best)<1e-11])

def scores(posterior, holdout, old, interfaces, truth, history=None, epsilon=EPSILON):
    history=observation_history(old) if history is None else history
    context=_Context(history,interfaces,epsilon)
    losses=[];briers=[];top=[]
    for row in holdout:
        probability=context.predictive(posterior,row)
        losses.append(-math.log(probability[row['egress']]))
        briers.append(sum((probability[i]-int(i==row['egress']))**2 for i in interfaces))
        top.append(int(max(probability,key=probability.get)==row['egress']))
    state,tied=map_decision(posterior)
    return dict(state_map=state,correct=int(state==truth),map_tie_count=len(tied),
                tie_fractional_accuracy=int(truth in tied)/len(tied),confidence=max(posterior.values()),
                entropy_bits=entropy(posterior.values()),logloss=sum(losses)/len(losses),
                brier=sum(briers)/len(briers),egress_top1=sum(top)/len(top))
