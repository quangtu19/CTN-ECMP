import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import campaign_guard
import experiment
import g7
from audit import audit_run


class PairedLikelihoodTests(unittest.TestCase):
    def test_campaign_pairs_balance_order_and_separate_seeds(self):
        counts = {'likelihood-pilot': 16, 'likelihood-dev': 240, 'likelihood-confirm': 400}
        flow_seeds = set(range(12001, 12003)) | set(range(13001, 13011))
        for stage, pairs in counts.items():
            configs = g7.configs(stage)
            self.assertEqual(len(configs), 2 * pairs)
            stage_seeds = {cfg['flow_seed'] for cfg in configs}
            self.assertTrue(stage_seeds.isdisjoint(flow_seeds))
            flow_seeds.update(stage_seeds)
            self.assertEqual(sum(cfg['epsilon'] == .005 for cfg in configs[::2]), pairs // 2)
            for a, b in zip(configs[::2], configs[1::2]):
                self.assertEqual({a['epsilon'], b['epsilon']}, {.005, .02})
                self.assertEqual(dict(a, epsilon=b['epsilon']), b)

    def test_epsilon_used_in_acquisition_audit_and_paired_analysis(self):
        stage = 'likelihood-pilot'
        configurations = g7.configs(stage)[:4]
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            campaign = Path(temp) / 'campaign'
            analysis = Path(temp) / 'analysis'
            campaign.mkdir()
            code = experiment.hashes()
            experiment.dump(campaign / 'campaign.json', dict(name=stage, code=code,
                            configs=configurations, synthetic=True,
                            environment=campaign_guard.current_environment(True)))
            for cfg in configurations:
                experiment.run(campaign / g7.ident(cfg), cfg, simulate=True)
            target = campaign / g7.ident(configurations[0])
            original = experiment.load(target / 'metadata.json')
            updated = dict(original, config=dict(original['config'], epsilon=configurations[1]['epsilon']))
            experiment.dump(target / 'metadata.json', updated)
            with self.assertRaisesRegex(ValueError, 'replay mismatch'):
                audit_run(target)
            experiment.dump(target / 'metadata.json', original)

            with patch.object(g7, 'configs', return_value=configurations):
                g7.analyze(campaign, analysis)
            design = experiment.load(analysis / 'design.json')
            self.assertEqual((design['runs'], design['scores'], design['pairs']), (4, 60, 2))
            self.assertIs(design['synthetic'], True)
            with (analysis / 'paired_differences.csv').open(newline='') as output:
                self.assertEqual(len(list(csv.DictReader(output))), 50)


if __name__ == '__main__':
    unittest.main(verbosity=2)
