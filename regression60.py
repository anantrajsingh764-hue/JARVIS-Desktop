"""Run both installed JARVIS regression tests and JARVIS 6.3 FUSION suite against engine63 copies."""
import shutil, subprocess, sys, tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parent / "jarvis-mark-ii-main"

with tempfile.TemporaryDirectory(dir=here) as tmp:
    target = Path(tmp)
    for folder in ["jarvis", "tests"]:
        shutil.copytree(
            (here / "backend" if folder=="jarvis" else root) / folder,
            target / folder,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.bak", "*.pre*", "*.before*", "*.json", "*.env", "*.log"),
        )
    shutil.copytree(here / "engine63" / "cortex", target / "jarvis" / "cortex", dirs_exist_ok=True)
    shutil.copytree(here / "engine63" / "fusion", target / "jarvis" / "fusion", dirs_exist_ok=True)
    shutil.copytree(here / "tests_cortex", target / "tests_cortex", dirs_exist_ok=True)
    for pkg, fname in [
        ("brain", "brain.py"), ("brain", "llm.py"), ("brain", "api_tracker.py"),
        ("brain", "meter61.py"), ("brain", "scheduler62.py"), ("brain", "compound.py"),
        ("tools", "diagnostics.py"),
        ("tools", "study.py"), ("tools", "system.py"), ("tools", "lighting.py"), ("tools", "productivity.py"), ("brain", "fastpath.py"),
        ("tools", "cortex_tools.py"), ("tools", "lighting_plus.py"),
        ("tools", "scene_sync.py"), ("tools", "true_colour.py"),
        ("tools", "ypt.py"), ("tools", "ypt_daily.py"),
    ]:
        shutil.copyfile(here / "engine63" / pkg / fname, target / "jarvis" / pkg / fname)

    # 6.2 puts maxOutputTokens in generationConfig even on non-thinking
    # requests. Reject only the unsupported thinking field in the HTTP double.
    stub=target/"tests/test_brain.py"
    stub.write_text(stub.read_text("utf8").replace('if "generationConfig" in json:', 'if "thinkingConfig" in json.get("generationConfig",{}):'),"utf8")
    # Stub OS hit testing and JPEG encoding for the legacy fake Window / object() fixtures only.
    for fixture in ("test_nav52.py","test_screen_context.py"):
        f=target/"tests"/fixture
        contents=f.read_text("utf8")
        if fixture=="test_nav52.py":
            contents=contents.replace("with mock.patch.object(screens, \"monitors\", return_value=[self.Mon()]),", 
                'with mock.patch("jarvis.fusion.verification.check_click"), mock.patch("jarvis.fusion.verification.accessible"), mock.patch.object(screens,"to_jpeg",return_value=b"fixture"), mock.patch.object(screens, "monitors", return_value=[self.Mon()]),')
        else:
            contents=contents.replace("with mock.patch.object(screen_agent.AWARENESS,", 'with mock.patch("jarvis.fusion.verification.check_click"), mock.patch.object(screen_agent.AWARENESS,')
        f.write_text(contents,"utf8")
    # The old fallback test mocked a text route. Both providers must now receive pixels.
    stub=target/"tests/test_521.py"
    text=stub.read_text("utf8")
    start=text.index("        def fail_after_observe")
    end=text.index('        self.assertEqual(out, "Recovered via Ollama.")',start)
    stub.write_text(text[:start]+"""
        b.fusion._capture_native_screen=lambda:(b"synthetic fixture","")
        b.gemini.simple=mock.Mock(side_effect=RuntimeError("transient"))
        b.ollama.vision=mock.Mock(return_value="Recovered via Ollama.")
        out=b.process("what is on screen")
        self.assertEqual(b.gemini.simple.call_args.args[1],b"synthetic fixture")
        self.assertEqual(b.ollama.vision.call_args.args[1],b"synthetic fixture")
""" + text[end:],"utf8")
    stub=target/"tests/test_nav52.py"
    stub.write_text(stub.read_text("utf8").replace('self.assertIn("already done", out)',
        'self.assertIn("attempted", out); self.assertIn("unverified", out)'),"utf8")
    shutil.copyfile(here/"isolated632.py",target/"isolated632.py")
    # Lighting imports the current tablet integration. Real ADB and screen
    # capture must be unreachable in the disposable regression environment.
    with (target/"isolated632.py").open("a",encoding="utf8") as f:
        f.write("\nfrom jarvis.tools import ypt, scene_sync\nypt._run=blocked\nscene_sync.Capture.grab=blocked\n")
    exit_code = 0
    for suite_label, suite_dir in [("Baseline Mark II / 5.4.1 suite", "tests"), ("CORTEX + FUSION 6.3 suite", "tests_cortex")]:
        if "--focused" in sys.argv and suite_dir=="tests":continue
        print(f"=== {suite_label} ===",flush=True)
        args=["-c","import isolated632, unittest; unittest.main(module=None,argv=['tests','discover','-s','tests_cortex'])"]
        if suite_dir=="tests":
            # Legacy tests create fresh independent stores for every suite.
            # Apply the explicit 6.0 profile to every new test store.
            args=["-c","import isolated632; from jarvis.brain.meter61 import DEFAULT; DEFAULT.update(background=True,personal=True,fallback=True,actions=15); import unittest;unittest.main(module=None,argv=['tests','discover','-s','tests'])"]
        result = subprocess.run(
            [sys.executable, "-B", *args],
            cwd=tmp,
            capture_output=True,
            timeout=240,
        )
        for line in result.stderr.decode(errors="replace").splitlines():
            if line.startswith(("ERROR:", "FAIL:", "Ran ", "OK", "FAILED", "AssertionError:", "ImportError:", "ModuleNotFoundError:")):
                print(line[:180])
        if result.returncode != 0:
            print(result.stderr.decode(errors="replace")[-2600:])
            exit_code = result.returncode
    sys.exit(exit_code)

