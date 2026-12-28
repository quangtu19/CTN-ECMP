"""Strict persisted-data contract for the V3 measurement format.

This validates representation and consistency, not authenticity of measurements.
Timer chronology and acquisition failure journaling belong to later tasks.
"""
import json
import math
from pathlib import Path
import model as M

POSTERIOR_ATOL = 1e-11
NORMALIZATION_ATOL = 1e-12
TIMER_SUM_ATOL = 1e-9
PACKET_FIELDS = frozenset(('seq', 'phase', 'mode', 'step', 'flow_id', 'group',
                           'sport', 'dport', 'egress', 'ingress', 'status', 'packet_elapsed_s'))
TRAINING_FIELDS = PACKET_FIELDS | {'baseline_egress', 'posterior', 'selection_s', 'update_s'}
PREFIX_FIELDS = frozenset(('posterior', 'training_elapsed_s', 'selection_total_s',
                           'update_total_s', 'capture_total_s'))

def require(ok, message):
    if not ok:
        raise ValueError(message)

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key: ' + key)
        result[key] = value
    return result

def _constant(value):
    raise ValueError('Non-finite JSON constant: ' + value)

def _finite_tree(value, context):
    if isinstance(value, float):
        require(math.isfinite(value), context + ': non-finite JSON number')
    elif isinstance(value, dict):
        for key, item in value.items():
            _finite_tree(item, context + '.' + key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _finite_tree(item, context + '[' + str(index) + ']')

def loads(text, context='JSON'):
    try:
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
        _finite_tree(value, context)  # Also rejects legal-number overflow, e.g. 1e309.
        return value
    except ValueError as error:
        raise ValueError(context + ': ' + str(error)) from error

def load(path):
    return loads(Path(path).read_text(), str(path))

def shape(value, fields, context, exact=True):
    require(type(value) is dict, context + ': expected object')
    keys = set(value)
    require(keys == set(fields) if exact else keys >= set(fields),
            context + ': schema fields mismatch')

def integer(value, context, minimum=0, maximum=None):
    require(type(value) is int and value >= minimum and
            (maximum is None or value <= maximum), context + ': invalid integer')

def nonnegative(value, context):
    require(type(value) in (int, float), context + ': invalid numeric type')
    try:
        valid = math.isfinite(value) and value >= 0
    except OverflowError:
        valid = False
    require(valid, context + ': invalid nonnegative finite number')

def posterior(value, context):
    shape(value, M.HYPOTHESES, context)
    for key, probability in value.items():
        nonnegative(probability, context + '.' + key)
        require(probability <= 1, context + ': probability outside [0,1]')
    require(math.isclose(math.fsum(value.values()), 1., rel_tol=0.,
                         abs_tol=NORMALIZATION_ATOL), context + ': posterior not normalized')

def flow(value, context):
    integer(value['flow_id'], context + '.flow_id')
    require(type(value['group']) is str and value['group'] in ('baseline', *M.GROUPS),
            context + ': invalid group')
    for key in ('sport', 'dport'):
        integer(value[key], context + '.' + key, 1, 65535)

def packet(value, interfaces, ingresses, context, training=False):
    shape(value, TRAINING_FIELDS if training else PACKET_FIELDS, context)
    for key in ('seq', 'step'):
        integer(value[key], context + '.' + key, 1 if key == 'seq' else 0)
    flow(value, context)
    require(type(value['phase']) is str and value['phase'] in
            ('baseline', 'sanity', 'training', 'holdout'), context + ': invalid phase')
    require(type(value['mode']) is str and value['mode'] in M.METHODS,
            context + ': invalid method')
    require(value['status'] == 'OK', context + ': invalid packet status')
    require(type(value['egress']) is str and value['egress'] in interfaces,
            context + ': invalid egress')
    require(value['ingress'] == ingresses[value['egress']], context + ': ingress mismatch')
    nonnegative(value['packet_elapsed_s'], context + '.packet_elapsed_s')
    if training:
        require(value['baseline_egress'] in interfaces, context + ': invalid baseline egress')
        posterior(value['posterior'], context + '.posterior')
        for key in ('selection_s', 'update_s'):
            nonnegative(value[key], context + '.' + key)

def histories(value,timed=False):
    shape(value, M.METHODS, 'histories')
    for mode, item in value.items():
        fields={'history','configure_s','baseline_s','initialization_s'} | ({'sanity_s'} if timed else set())
        shape(item, fields, 'histories.' + mode)
        for key in fields-{'history'}:
            nonnegative(item[key], 'histories.' + mode + '.' + key)
        shape(item['history'], (str(b) for b in M.BUDGETS), 'history budgets.' + mode)
        for budget, prefix in item['history'].items():
            context = 'history.' + mode + '.' + budget
            shape(prefix, PREFIX_FIELDS | ({'timing_end_ns'} if timed else set()), context)
            if timed:integer(prefix['timing_end_ns'],context+'.timing_end_ns')
            posterior(prefix['posterior'], context + '.posterior')
            for key in PREFIX_FIELDS - {'posterior'}:
                nonnegative(prefix[key], context + '.' + key)

def metadata(value):
    shape(value, ('version', 'config', 'code', 'synthetic', 'status', 'start_utc',
                  'pool_preparation_s', 'method_order', 'physical_probes', 'finish_utc'),
          'metadata', exact=False)
    require(type(value['synthetic']) is bool, 'metadata.synthetic: expected boolean')
    integer(value['physical_probes'], 'metadata.physical_probes')
    nonnegative(value['pool_preparation_s'], 'metadata.pool_preparation_s')
    cfg = value['config']
    shape(cfg, ('k', 'profile', 'hash_seed', 'flow_seed', 'epsilon', 'budget'), 'config')
    integer(cfg['k'], 'config.k')
    integer(cfg['budget'], 'config.budget')
    integer(cfg['hash_seed'], 'config.hash_seed', 1, 2**32-1)
    integer(cfg['flow_seed'], 'config.flow_seed')
    require(type(cfg['profile']) is str and cfg['profile'] in M.PROFILES, 'config.profile: invalid')
    nonnegative(cfg['epsilon'], 'config.epsilon')
