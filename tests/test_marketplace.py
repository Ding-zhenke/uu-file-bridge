"""Exercise the actual Windows plugin cache without touching a user's profile."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MARKET = 'uu-file-bridge-local'
PLUGIN = 'uu-file-bridge'
PACKAGE = ROOT / 'plugins' / PLUGIN
INDEX = Path('.agents/plugins/marketplace.json')
MANIFEST = Path('.codex-plugin/plugin.json')


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


class MarketplaceTests(unittest.TestCase):
    def test_release_layout(self):
        market = load(ROOT / INDEX)
        self.assertEqual(market['name'], MARKET)
        entry, = market['plugins']
        self.assertEqual(entry['name'], PLUGIN)
        self.assertEqual(entry['source'], {'source':'local', 'path':'./plugins/'+PLUGIN})
        self.assertEqual(load(PACKAGE / MANIFEST)['name'], PLUGIN)
        scripts = PACKAGE / 'skills/uu-transfer/scripts'
        for module in ('UUFileBridge', 'UUFilePanel', 'isolation/UUIsolation'):
            self.assertTrue((scripts / (module+'.psm1')).is_file())
        self.assertTrue((PACKAGE / 'requirements.txt').is_file())
        # A single loose .ps1 reproduced Windows access denied at cache activation.
        self.assertFalse([p for p in PACKAGE.rglob('*') if p.suffix.lower()=='.ps1'])
        self.assertNotIn('uu.ps1', (scripts.parent/'SKILL.md').read_text(encoding='utf-8-sig'))

    @unittest.skipUnless(os.name=='nt' and shutil.which('codex'), 'Windows Codex CLI required')
    def test_install_upgrade_reinstall(self):
        with tempfile.TemporaryDirectory(prefix='UU 市场 ') as root:
            home = Path(root) / 'profile'
            home.mkdir()
            src = Path(root) / 'checkout'
            (src/INDEX).parent.mkdir(parents=True)
            shutil.copyfile(ROOT/INDEX, src/INDEX)
            package = src / 'plugins' / PLUGIN
            shutil.copytree(PACKAGE, package, ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            def cli(*args):
                result = subprocess.run(
                    ['codex','plugin',*args,'--json'], cwd=root,
                    env=dict(os.environ, CODEX_HOME=str(home)), timeout=60,
                    capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                self.assertEqual(result.returncode,0,result.stderr.decode('utf-8','replace'))
                return json.loads(result.stdout)
            current = load(package / MANIFEST)
            older = dict(current, version='0.0.1')
            (package / MANIFEST).write_text(json.dumps(older),encoding='utf-8')
            selector = PLUGIN+'@'+MARKET
            cli('marketplace','add',str(src))
            for version in (older['version'], current['version'], current['version']):
                if version==current['version']:
                    shutil.copyfile(PACKAGE/MANIFEST,package/MANIFEST)
                install = cli('add',selector)
                self.assertEqual(install['version'],version)
                target = Path(install['installedPath'])
                self.assertIn(home.resolve(),target.resolve().parents)
                self.assertEqual(load(target/MANIFEST)['version'],version)
                for path in package.rglob('*'):
                    if path.is_file():
                        self.assertEqual((target/path.relative_to(package)).read_bytes(),path.read_bytes())
                installed, = cli('list','-m',MARKET)['installed']
                self.assertEqual(installed['version'],version)
                self.assertTrue(installed['enabled'])
