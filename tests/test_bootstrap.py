"""Regression tests for Bothost's partial /app mount."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from main import select_source, source_version
from rakmarket.release import RELEASE


ROOT = Path(__file__).resolve().parent.parent


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.image = self.base / "opt"
        self.mount = self.base / "app"
        self.mount.mkdir()
        self.image.mkdir()
        shutil.copytree(ROOT / "rakmarket", self.image / "rakmarket", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "web", self.image / "web")
        shutil.copy2(ROOT / "main.py", self.mount / "main.py")

    def tearDown(self):
        self.temp.cleanup()

    def test_partial_bind_mount_uses_complete_image(self):
        # Exact reported situation: main.py visible, package app.py missing.
        self.assertIsNone(source_version(self.mount))
        self.assertEqual(select_source(self.mount, self.image, self.mount), self.image)

    def test_import_from_selected_image_when_mount_is_missing_package(self):
        code = (
            "from pathlib import Path; import sys; from main import select_source; "
            "root=select_source(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[1])); "
            "sys.path.insert(0,str(root)); import rakmarket.app; "
            "assert Path(rakmarket.app.__file__).resolve().parent.parent == root"
        )
        result=subprocess.run([sys.executable,"-c",code,str(self.mount),str(self.image)],
                              cwd=self.mount,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_permission_error_during_stat_falls_back(self):
        original = Path.is_file
        def deny_mount(path):
            if self.mount in path.parents:
                raise PermissionError(13,"Permission denied",str(path))
            return original(path)
        with patch.object(Path, "is_file", deny_mount):
            self.assertEqual(select_source(self.mount,self.image,self.mount),self.image)

    def test_unreadable_package_falls_back_and_imports(self):
        package = self.mount / "rakmarket"
        package.mkdir()
        (package / "__init__.py").touch()
        package.chmod(0)
        try:
            # Run the actual import inside another interpreter; no external services.
            code = (
                "from pathlib import Path; import sys; from main import select_source; "
                "root=select_source(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[1])); "
                "sys.path.insert(0,str(root)); import rakmarket.app; "
                "assert Path(rakmarket.app.__file__).resolve().parent.parent == root"
            )
            result=subprocess.run([sys.executable,"-c",code,str(self.mount),str(self.image)],
                                  cwd=self.mount,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
        finally:
            package.chmod(0o700)

    def test_partial_package_cannot_shadow_image(self):
        (self.mount / "rakmarket").mkdir()
        (self.mount / "rakmarket" / "__init__.py").touch()
        self.assertEqual(select_source(self.mount, self.image, self.mount), self.image)

    def test_newer_complete_checkout_beats_old_image(self):
        shutil.copytree(self.image / "rakmarket", self.mount / "rakmarket")
        shutil.copytree(self.image / "web", self.mount / "web")
        for filename in ("rakmarket/release.py", "web/index.html"):
            p = self.mount / filename
            old = p.read_text(encoding="utf-8")
            p.write_text(old.replace(RELEASE, "2027.01.01-r1"), encoding="utf-8")
        self.assertEqual(select_source(self.image, self.image, self.mount), self.mount)

    def test_mixed_release_tree_does_not_override_image(self):
        shutil.copytree(self.image / "rakmarket", self.mount / "rakmarket")
        shutil.copytree(self.image / "web", self.mount / "web")
        p = self.mount / "rakmarket/release.py"
        p.write_text('RELEASE = "2027.01.01-r1"\n', encoding="utf-8")
        self.assertEqual(select_source(self.mount, self.image, self.mount), self.image)
