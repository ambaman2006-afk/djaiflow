"""Offline checks for the jarvis-zero (Agent Zero overlay) package."""
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JZ = ROOT / "jarvis-zero"
OVERLAY = JZ / "overlay" / "usr"

EXPECTED_MODELS = {
    "orcarouter/Qwen3.8-27B-Uncensored:latest",
    "qwen3-coder:latest",
    "llama3.2:3b",
    "nomic-embed-text",
}


class TestJarvisZero(unittest.TestCase):
    def test_installer_syntax(self):
        r = subprocess.run(
            ["bash", "-n", str(JZ / "install-jarvis-zero.sh")],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_overlay_layout(self):
        for rel in (
            "plugins/_model_config/presets.yaml",
            "plugins/_whisper_stt/config.json",
            "plugins/jarvis_hax/plugin.yaml",
            "plugins/jarvis_hax/tools/kali_kit.py",
            "plugins/jarvis_hax/prompts/agent.system.tool.kali_kit.md",
            "plugins/jarvis_hax/extensions/python/system_prompt/10_security_rules.py",
        ):
            self.assertTrue((OVERLAY / rel).is_file(), rel)

    def test_presets_yaml(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("pyyaml not available")
        presets = yaml.safe_load((OVERLAY / "plugins/_model_config/presets.yaml").read_text())
        self.assertIsInstance(presets, list)
        self.assertEqual(presets[0]["name"], "Default")
        names = {p["name"] for p in presets}
        self.assertEqual(names, {"Default", "Jarvis Coder", "Jarvis Fast"})
        used = set()
        for p in presets:
            for slot in ("chat", "utility", "embedding"):
                sec = p[slot]
                self.assertEqual(sec["provider"], "ollama")
                self.assertEqual(sec["api_base"], "http://host.docker.internal:11434")
                used.add(sec["name"])
        self.assertTrue(EXPECTED_MODELS <= used, used)

    def test_whisper_greek(self):
        cfg = json.loads((OVERLAY / "plugins/_whisper_stt/config.json").read_text())
        self.assertEqual(cfg.get("language"), "el")

    def test_kali_kit_actions(self):
        src = (OVERLAY / "plugins/jarvis_hax/tools/kali_kit.py").read_text()
        for action in ("passive_recon", "http_recon", "tor", "cheatsheet"):
            self.assertIn(f'"{action}"', src)

    def test_security_rules_in_prompt_extension(self):
        ext = (OVERLAY / "plugins/jarvis_hax/extensions/python/system_prompt/10_security_rules.py").read_text()
        self.assertIn("class SecurityRules(Extension)", ext)
        self.assertIn("system_prompt", ext)

    def test_readme_documents_one_command(self):
        readme = (JZ / "README.md").read_text()
        self.assertIn("install-jarvis-zero.sh", readme)
        self.assertIn("http://localhost:5080", readme)


if __name__ == "__main__":
    unittest.main()
