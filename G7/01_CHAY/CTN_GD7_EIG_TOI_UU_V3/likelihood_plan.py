"""Fixed campaign matrix for a paired likelihood comparison."""

from itertools import product

ARM_EPSILONS = (0.02, 0.005)
PAIRED_STAGES = {
    'likelihood-pilot': ((12345,), range(15001, 15003)),
    'likelihood-dev': ((12345, 23456, 34567), range(14001, 14011)),
    'likelihood-confirm': ((45678, 56789, 67890, 78901, 89012), range(16001, 16011)),
}


def paired_configs(name, profiles):
    hash_seeds, flow_seeds = PAIRED_STAGES[name]
    configurations = []
    for k, profile, hash_seed, flow_seed in product((2, 4), profiles, hash_seeds, flow_seeds):
        condition = dict(k=k, profile=profile, hash_seed=hash_seed, flow_seed=flow_seed, budget=32)
        # Alternate across consecutive flow seeds within every K/profile/hash seed.
        order = ARM_EPSILONS if flow_seed % 2 == 0 else ARM_EPSILONS[::-1]
        configurations.extend(dict(condition, epsilon=epsilon) for epsilon in order)
    return configurations
