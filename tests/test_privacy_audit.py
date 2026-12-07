import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import privacy_audit  # noqa: E402


class TestPrivacyAudit(unittest.TestCase):
    def test_repository_has_zero_sensitive_findings(self):
        findings = privacy_audit.audit_repo(ROOT)
        self.assertEqual(findings, [], f"Sensitive findings detected: {findings}")

    def test_audit_catches_leaks(self):
        # Construct synthetic leak patterns dynamically so this test file stays 100% clean
        sample = "\n".join(
            [
                "home = " + "/Us" + "ers/johndoe/secret",
                "ip = " + "192." + "168.1.99",
                "ts = " + "100." + "93.69.3",
                "pat = " + "ghp_" + "abcdefghijklmnopqrstuvwxyz123456",
            ]
        )
        hits = privacy_audit.audit_text(sample, "fake/sample.py", extra_terms=["acme-secret"])
        rules = {h["rule"] for h in hits}
        self.assertIn("personal_home_path", rules)
        self.assertIn("private_lan_ip", rules)
        self.assertIn("tailscale_ip", rules)
        self.assertIn("github_pat", rules)


if __name__ == "__main__":
    unittest.main()
