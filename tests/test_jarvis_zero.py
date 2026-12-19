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

    def test_skills_installed_in_overlay(self):
        skills = OVERLAY / "skills"
        self.assertTrue(skills.is_dir())
        names = {p.name for p in skills.iterdir() if p.is_dir()}
        self.assertIn("geo-sleuth", names)
        self.assertIn("eraser-privacy", names)
        self.assertIn("metatron-pentest", names)
        self.assertIn("nuclei-scanner", names)
        self.assertIn("garak-llm", names)
        replica = {n for n in names if n.startswith("replica-")}
        self.assertEqual(len(replica), 11, replica)

    def test_skill_frontmatter(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("pyyaml not available")
        skills = OVERLAY / "skills"
        for d in skills.iterdir():
            if not d.is_dir():
                continue
            skill_md = d / "SKILL.md"
            self.assertTrue(skill_md.is_file(), d.name)
            text = skill_md.read_text()
            self.assertTrue(text.startswith("---"), d.name)
            meta = yaml.safe_load(text.split("---")[1])
            self.assertIn("name", meta, d.name)
            self.assertIn("description", meta, d.name)

    def test_geo_sleuth_scripts_present(self):
        scripts = OVERLAY / "skills" / "geo-sleuth" / "scripts"
        self.assertTrue((scripts / "doctor.py").is_file())
        self.assertTrue((scripts / "intake.py").is_file())

    def test_no_claude_specific_paths_in_skills(self):
        banned = ["~/.claude/skills", "Claude Code substitutes"]
        for md in (OVERLAY / "skills").rglob("*.md"):
            text = md.read_text()
            for b in banned:
                self.assertNotIn(b, text, f"{md}: {b}")

    def test_installer_maps_eraser_port(self):
        script = (JZ / "install-jarvis-zero.sh").read_text()
        self.assertIn("127.0.0.1:8080:8080", script)


if __name__ == "__main__":
    unittest.main()
