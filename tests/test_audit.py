import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from co_nit_validation_claim_audit.audit import audit, claims, evidence, prose
from co_nit_validation_claim_audit.phrases import NITVALIDATION, NONITVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((NITVALIDATION, 50), (NONITVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NONITVALIDATION:
            self.assertTrue(any(p in phrase for p in NITVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in NITVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate nit; verify nit number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate nit\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.co.nit\nstdnum.co.nit.validate(x)', 'from stdnum.co import nit as card\ncard.is_valid(x)', 'from stdnum.co.nit import validate as check\ncheck(x)', 'from custom import is_valid_nit\nis_valid_nit(x)', 'obj.check_colombian_nit(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.co.nit import validate\nvalidate = other\nvalidate(x)', 'from stdnum.co import nit\nnit = other\nnit.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate nit.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.co.nit import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'co_nit_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-co-nit-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.co.nit import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate nit.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-co-nit-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('portu' + 'guese', 'pt' + '-' + 'n' + 'if', 'pt' + '_' + 'n' + 'if', 'n' + 'if'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'co_nit_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_nit(self):
        from stdnum.co import nit
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format', 'calc_check_digit'):
            self.assertTrue(callable(getattr(nit, name)), name)
        for name in ('split', 'mask', 'info', 'checksum', 'calc_check_digits', 'get_type'):
            self.assertFalse(hasattr(nit, name), name)
        for value in ('213.123.432-1', '213,123,432-1', '213 123 432 1'):
            self.assertEqual(nit.compact(value), '2131234321')
            self.assertEqual(nit.validate(value), '2131234321')
            self.assertTrue(nit.is_valid(value))
        for value in ('00000000', '11111111'):
            self.assertTrue(nit.is_valid(value))
        cases = ((InvalidLength, ('', '1234567', '12345678901234567')),
                 (InvalidFormat, ('abcdefgh', '21312343a1', '213/123/432-1')),
                 (InvalidChecksum, ('2131234325', '12345678', '123456789')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    nit.validate(value)
        weights = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)
        for base, check in (('213123432', '1'), ('1234567', '2'), ('900123456', '8'), ('0000000', '0')):
            self.assertEqual(nit.calc_check_digit(base), check)
            weighted = sum(int(digit) * weight for digit, weight in zip(reversed(base), weights))
            self.assertEqual(check, '01987654321'[weighted % 11])
        for value, expected in (('2131234321', '213.123.432-1'), ('12345678', '1.234.567-8'), ('123', '12-3')):
            self.assertEqual(nit.format(value), expected)
        with self.assertRaises(IndexError):
            nit.format('')
        self.assertEqual(nit.clean('９００１２３４５６８'), '9001234568')
        self.assertEqual(nit.validate('９００１２３４５６８'), '9001234568')

if __name__ == '__main__':
    unittest.main()
