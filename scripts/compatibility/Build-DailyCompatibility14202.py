"""Seal a 1.42.0.2 candidate with the unchanged reviewed daily payload."""
import argparse
import copy
from pathlib import Path
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bot-experiment'))
import bot_experiment as tx

REVIEW = Path(__file__).with_name('review-14202.json')
SOURCE = '3bfe8873decacedea0f54c6c56136cc73e5229d6a94df76798091708214eeab1'


def build(source, output, root):
    source, old = tx.load_candidate(source, SOURCE)
    tx.require(not output.exists(), 'Output directory already exists')
    review = tx.read_json(REVIEW)
    m = tx.reviewed_manifest(source / 'experiment-manifest.json', root)
    tx.require(m['targetBuild'] == review['targetBuild'], 'Exact review required')
    m.pop('reviewedRetainedFiles')
    m.pop('reviewedReplacedFiles')
    shutil.copytree(source, output)
    tools = output / 'tools'
    shutil.copyfile(tx.REPO / 'scripts/bot-experiment/bot_experiment.py', tools / 'bot_experiment.py')
    shutil.copyfile(REVIEW, tools / REVIEW.name)
    evidence = {'status': 'ready-for-manual-test', 'targetBuild': m['targetBuild'],
                'gameBinaries': m['gameBinaries'], 'sourceManifestSha256': SOURCE,
                'reviewSha256': tx.sha(REVIEW), 'realGameAccepted': False,
                'evidence': review['evidence']}
    (output / 'integration-review.json').write_bytes(tx.json_bytes(evidence))
    (output / 'README.md').write_text(
        '# CS2 1.42.0.2 (2000955 / 27459479) Daily Local Play Candidate\n\n'
        'Retains every payload and source archive from the previous sealed 1.42.0.1 daily candidate. '\n
        'Exact Steam binary/gameinfo transition reviewed; no new runtime components. '\n
        'Local/offline play only. Pending manual real-game acceptance.\n', encoding='utf-8')
    m['coexistence']['evidenceSha256'] = tx.sha(output / 'integration-review.json')
    m['sourceManifestSha256'] = SOURCE
    m['builderHead'] = subprocess.check_output(['git','rev-parse','HEAD'],cwd=tx.REPO,text=True).strip()
    m['compatibility14202'] = {'sourceManifestSha256': SOURCE, 'reviewSha256': tx.sha(REVIEW),
                              'realGameAccepted': False}
    tx.require(m['files'] == old['files'], 'Payload identity changed')
    m['bundleFiles'] = {p: v['sha256'] for p, v in tx.inventory(output).items()
                        if v['kind']=='file' and p not in {'experiment-manifest.json','MANIFEST.sha256'}}
    manifest = output / 'experiment-manifest.json'
    manifest.write_bytes(tx.json_bytes(m))
    digest = tx.sha(manifest)
    (output / 'MANIFEST.sha256').write_text(digest+'  experiment-manifest.json\n', encoding='utf-8')
    tx.load_candidate(output, digest)
    print(digest)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--root', type=Path, required=True)
    a = p.parse_args()
    build(a.source, a.output, a.root)
