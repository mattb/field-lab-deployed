"""Real configure/make/install fixture for homes, caches and TMPDIR with spaces."""
import hashlib
import importlib.util
import os
import json
import shlex
import sys
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('bootstrap_paths_subject',ROOT/'deploy/bootstrap.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)

CONFIGURE=r'''#!/bin/sh
set -eu
for arg do
  case "$arg" in --prefix=*) prefix=${arg#*=} ;; esac
done
mkdir -p ffbuild
# Reproduce the real FFmpeg config.sh prefix quoting limitation.
printf 'prefix=%s\n' "$prefix" > ffbuild/config.sh
printf 'prefix = %s\n' "$prefix" > Makefile
cat >> Makefile <<'MAKE'
all:
	@/bin/sh -ec '. ./ffbuild/config.sh; test -n "$$prefix"'
install: all
	@mkdir -p "$(prefix)/bin" "$(prefix)/lib/pkgconfig"
	@printf '#!/bin/sh\necho build-prefix=%s\n' "$(prefix)" > "$(prefix)/bin/ffmpeg"
	@chmod +x "$(prefix)/bin/ffmpeg"
	@if [ "$${SKIP_PROBE:-0}" != 1 ]; then cp "$(prefix)/bin/ffmpeg" "$(prefix)/bin/ffprobe"; fi
	@printf 'do not publish disposable build prefixes\n' > "$(prefix)/lib/pkgconfig/fake.pc"
MAKE
'''

@unittest.skipUnless(Path('/private/tmp').is_dir() and Path('/usr/bin/make').is_file(),'macOS build fixture')
class BootstrapPaths(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='Field Lab path fixture ');self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve();self.root=self.base/'Ariel’s Application Support/Field Lab';self.root.mkdir(parents=True)
        self.cache=self.base/'Download Cache with spaces';self.cache.mkdir()
        source=self.base/'fixture-source';source.mkdir();(source/'configure').write_text(CONFIGURE);(source/'configure').chmod(0o755)
        archive=self.base/'fixture.tar.gz'
        with tarfile.open(archive,'w:gz') as tar:tar.add(source,arcname='ffmpeg-fixture')
        sha=hashlib.sha256(archive.read_bytes()).hexdigest();(self.cache/sha).write_bytes(archive.read_bytes())
        self.lock={'ffmpeg':{'url':'https://example.invalid/never-download','sha256':sha,'folder':'ffmpeg-fixture'}}
        self.tmpdir=self.base/'Temporary Files with spaces';self.tmpdir.mkdir()
        self.env=dict(os.environ,TMPDIR=str(self.tmpdir))
    def test_build_and_relocated_binaries_work_in_space_home(self):
        with patch.dict(os.environ,{'TMPDIR':str(self.tmpdir)}):
            target=bootstrap.build_ffmpeg(self.root,self.lock,self.cache,True,self.env)
        self.assertEqual(target,self.root/'tools/ffmpeg')
        for name in ('ffmpeg','ffprobe'):
            output=subprocess.check_output([target/'bin'/name,'-version'],text=True).strip()
            self.assertTrue(output.startswith('build-prefix=/private/tmp/field-lab-ffmpeg-'))
            prefix=Path(output.split('=',1)[1]);self.assertNotIn(' ',str(prefix));self.assertFalse(prefix.exists())
        self.assertFalse((target/'lib').exists(),'Disposable build package metadata must not ship')
        self.assertEqual(sorted(p.name for p in target.iterdir()),['bin'])
    def test_missing_binary_does_not_publish_incomplete_tool(self):
        target=self.root/'tools/ffmpeg';target.mkdir(parents=True);(target/'diagnostic').write_text('old incomplete build')
        env=dict(self.env,SKIP_PROBE='1')
        with self.assertRaisesRegex(RuntimeError,'both standalone binaries'):
            bootstrap.build_ffmpeg(self.root,self.lock,self.cache,True,env)
        self.assertEqual((target/'diagnostic').read_text(),'old incomplete build');self.assertFalse((target/'bin').exists())
    def test_rebuild_preserves_old_diagnostics(self):
        target=self.root/'tools/ffmpeg';target.mkdir(parents=True);(target/'diagnostic').write_text('earlier failure')
        bootstrap.build_ffmpeg(self.root,self.lock,self.cache,True,self.env)
        preserved=list((self.root/'tools').glob('ffmpeg-incomplete-*'))
        self.assertEqual(len(preserved),1);self.assertEqual((preserved[0]/'diagnostic').read_text(),'earlier failure')

@unittest.skipUnless(Path('/bin/zsh').is_file() and os.uname().machine=='arm64','Apple Silicon launchers')
class OfflineRecovery(unittest.TestCase):
    """Real bootstrap, manager, dispatcher and launcher. No network, media or AI."""
    def setUp(self):
        spec=importlib.util.spec_from_file_location('offline_manager',ROOT/'deploy/manager.py')
        self.manager=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.manager)
        temp=tempfile.TemporaryDirectory(prefix='Offline recovery ')
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve()
        self.cache=self.base/'Empty cache'
        self.network=self.base/'unexpected-download'
        self.log=self.base/'service.log'
        curl=self.base/'curl'
        curl.write_text('#!/bin/sh\ntouch "$NETWORK"\nexit 6\n')
        curl.chmod(0o755)
        self.env=dict(os.environ,HOME=str(self.base),FIELD_LAB_CACHE=str(self.cache),
                      NETWORK=str(self.network),LOG=str(self.log),PATH=f'{self.base}:/usr/bin:/bin')
        self.home=self.base/'Library/Application Support/Field Lab'
        self.source=self.base/'source'
        (self.source/'deploy').mkdir(parents=True)
        (self.source/'deploy/assets.lock.json').write_text('{}')
        (self.source/'deploy/launcher.py').write_bytes((ROOT/'deploy/launcher.py').read_bytes())
        (self.source/'deploy/bootstrap.py').write_text(
            'import sys,json\nassert "--check" in sys.argv\nprint(json.dumps(dict(ready=True)))\n')
        (self.source/'ingest_service.py').write_text(
            'import os,sys\nwith open(os.environ["LOG"],"a") as f: print(sys.argv[1],file=f)\n')

    def activate(self,home):
        m=self.manager
        release=Path(m.stage(self.source,home)['release'])
        files={'.venv/pyvenv.cfg':'fixture','viewer/dist/index.html':'fixture',
               '.venv/bin/python':'#!/bin/sh\nexec '+shlex.quote(sys.executable)+' "$@"\n'}
        for relative,value in files.items():
            path=release/relative
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(value)
        (release/'.venv/bin/python').chmod(0o755)
        m.atomic_json(release/'deploy-ready.json',{'release_id':release.name,'ready':True,
                      'generated_files':{k:m.digest(release/k) for k in files}})
        m.mark_ready(home,release.name)
        m.activate(home,release.name)
        return release

    def command(self,*args):
        result=subprocess.run(['/bin/bash',ROOT/'deploy/bootstrap.sh',*args],env=self.env,
                              capture_output=True,text=True,timeout=15)
        self.assertFalse(self.network.exists(),'bootstrap tried to download Python')
        return result

    def test_recovery_without_cache(self):
        release=self.activate(self.home)
        for action in ('status','doctor','start','stop','reconcile'):
            with self.subTest(action=action):
                result=self.command(action)
                if action=='doctor':
                    # The runtime is available offline, but this fresh home has no destination.
                    self.assertEqual(result.returncode,1,result.stderr)
                    report=json.loads(result.stdout)
                    self.assertTrue(report['offline']['ready'])
                    self.assertTrue(report['software_ready'])
                    self.assertFalse(report['configured'])
                    self.assertFalse(report['ready'])
                    self.assertIn('ingest destination',report['next_step'])
                    continue
                self.assertEqual(result.returncode,0,result.stderr)
                if action=='status':
                    self.assertEqual(json.loads(result.stdout)['current'],str(release))
        self.assertEqual(self.log.read_text().splitlines(),['start','stop','reconcile'])
        self.assertFalse(self.cache.exists())

    def test_explicit_home_with_spaces_and_offline_flag(self):
        home=self.base/'Other home'
        self.activate(home)
        for args in (['--offline','--home',home],[f'--home={home}','--offline']):
            result=self.command('start',*args)
            self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(self.log.read_text().splitlines(),['start','start'])
        self.assertFalse(self.home.exists())

    def test_missing_active_runtime_does_not_bootstrap_or_switch(self):
        release=self.activate(self.home)
        (release/'.venv/bin/python').unlink()
        result=self.command('start')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('active installation',result.stderr)
        self.assertEqual((self.home/'current').resolve(),release)
        self.assertFalse(self.cache.exists())

    def test_preparation_still_requires_pinned_archive(self):
        self.activate(self.home)
        result=self.command('update','--offline')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Pinned Python archive',result.stderr)
        self.assertFalse(self.log.exists())

if __name__=='__main__':unittest.main()
