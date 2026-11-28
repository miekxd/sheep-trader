import unittest,tempfile
from pathlib import Path
from scripts.check_public_artifacts import scan_files
from scripts.check_public_artifacts import scan_text
class PublicationPolicyTests(unittest.TestCase):
    def test_known_private_patterns_are_flagged_without_values(self):
        samples=[('/Users/'+'someone'+'/project','personal_home_path'),('-100'+'1234567890','telegram_numeric_identifier'),('person'+'@'+'invalid.example','email_address'),('ghp_'+'x'*30,'github_token')]
        for value,rule in samples:self.assertIn(rule,scan_text(value));self.assertNotIn(value,scan_text(value))
    def test_local_endpoints_and_model_manifest_are_not_pii(self):
        self.assertEqual(scan_text('http://127.0.0.1:18435/v1 Gemma 26B-A4B Q4_0 sha256'),[])

    def test_runtime_json_cannot_be_published_as_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'production.json').write_text('{}')
            self.assertIn(('production.json','private_data_or_binary_artifact'),scan_files(root,['production.json']))
