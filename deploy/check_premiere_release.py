"""Generate or check the shipped Premiere update instructions without installing anything."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import zipfile

if __package__:
    from . import premiere
else:
    import premiere

ROOT = Path(__file__).resolve().parents[1]
STAGE = 'bash deploy/bootstrap.sh premiere --home "$APP_HOME" stage --version '


def download_block(tag, filename, digest):
    return f'''CCX="$(mktemp -d)/{filename}"
curl --fail --location --retry 3 --output "$CCX" \\
  'https://github.com/mattb/field-lab-deployed/releases/download/{tag}/{filename}'
printf '%s  %s\\n' '{digest}' "$CCX" | shasum -a 256 -c - &&
  bash deploy/bootstrap.sh premiere --home "$APP_HOME" attach-ccx --candidate "$CANDIDATE" --ccx "$CCX"'''


def check(root, ccx=None, *, record=False, tag=None):
    release = json.loads((root / 'FIELD-LAB-RELEASE.json').read_text())
    if tag is not None and tag != release['tag']:
        raise ValueError("GitHub release tag differs from FIELD-LAB-RELEASE.json")
    source = root / 'premiere-plugin'
    version = json.loads((source / 'manifest.json').read_text())['version']
    guide = root / 'docs/PREMIERE-UPDATE.md'
    migrations = [m['id'] for m in release['workflow_migrations']
                  if m['procedure'] == 'docs/PREMIERE-UPDATE.md']
    if migrations != ['premiere-panel-' + version]:
        raise ValueError("Update the Premiere migration to match the panel version")
    filename = f'Field-Lab-Premiere-{version}.ccx'
    receipt = root / 'deploy/premiere-release.json'
    with tempfile.TemporaryDirectory() as home:
        candidate = premiere.stage(home, version, source)['candidate_id']
        if ccx is not None:
            if ccx.name != filename:
                raise ValueError(f"Expected release asset {filename}")
            sealed = premiere.verify_candidate(premiere.candidate_path(home, candidate))
            actual = premiere.inspect_ccx(ccx, sealed)['sha256']
    if record:
        if ccx is None:
            raise ValueError("Recording requires the release CCX")
        digest = actual
    else:
        saved = json.loads(receipt.read_text())
        if saved['candidate_id'] != candidate:
            raise ValueError("Panel changed. Run deploy/check_premiere_release.py --record with the final CCX")
        digest = saved['sha256']
        if not re.fullmatch('[0-9a-f]{64}', digest) or (ccx is not None and digest != actual):
            raise ValueError("CCX checksum differs from the recorded installer")

    text = guide.read_text()
    updated, stages = re.subn('^' + re.escape(STAGE) + '.*$', lambda _: STAGE + version, text, flags=re.M)
    block = download_block(release['tag'], filename, digest)
    updated, blocks = re.subn(r'^CCX=.*?(?=\n```)', lambda _: block, updated, flags=re.M | re.S)
    if (stages, blocks) != (1, 1):
        raise ValueError("Expected one staging command and one download block in PREMIERE-UPDATE.md")
    if record:
        receipt.write_text(json.dumps({'candidate_id': candidate, 'sha256': digest}, indent=2) + '\n')
        guide.write_text(updated)
    elif text != updated:
        raise ValueError("PREMIERE-UPDATE.md is stale. Run deploy/check_premiere_release.py --record with the final CCX")
    return filename, digest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--record', type=Path, help='generate receipt and guide from the final CCX')
    mode.add_argument('--ccx', type=Path, help='check the actual release file')
    parser.add_argument('--tag', help='expected GitHub release tag')
    args = parser.parse_args()
    try:
        print(*check(ROOT, args.record or args.ccx, record=bool(args.record), tag=args.tag))
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
