"""Build and seal the full CS2 1.42.0.1 (2000951 / 27045800) daily-play candidate."""
import argparse
import copy
import difflib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bot-experiment'))
import bot_experiment as tx

REVIEW = Path(__file__).with_name('review-14201-2000951.json')
CSS = 'game/csgo/addons/counterstrikesharp'
BOT_PLUGINS = {'BotAI', 'BotBuy', 'BotControllerImpl', 'BotHiderImpl', 'BotRandomizer', 'BotState'}

ARCHIVES = {
    'metamod': ('mm-1494.zip', 'ee8d163a67aa17b524f50b3b747d65865ca3337bd1d08ea14634e4556ca13f10'),
    'css': ('css-1.0.381-with-runtime.zip', 'df2167c937686b7f7e9612924f5ecf669be33a666dd7e4c690be6954d40944ac'),
    'bot_improver': ('CS2BotImprover-v1.4.10.zip', '8f6013be680236e47ff984e85ca9f6d06224e9f6cde2a293df7296639028b515'),
    'aim_src': ('BotAimImprover-c5a2e0f4.zip', '71bf7a3b433e14b3455ce7523e6be1a8765cb7191562c5d410e6785597007530'),
    'nades_src': ('NadeSystem-7605f272.zip', '50e8c0d0a9c7263fc31a77cf0ddd715df691bbbb591f6c93a859acb0d366b590'),
}

SUBMODULES_1410 = {
    'addons/BotController': '6139b7f1549dc3dea95e3d6bea680f1faaee2e7f',
    'addons/BotHider': '49d84c519f4e769afda53b4ff857daeb7531b39c',
    'addons/BotVision': 'df8f0707c7590cd55d9ffb8f6824ec9f3c959f5f',
    'addons/counterstrikesharp/plugins/BotAI': '9263804c6661ab433ed019e28999e8c3c5f40418',
    'addons/counterstrikesharp/plugins/BotAimImprover': 'c5a2e0f402f151336c820b7efc1b895aa087a953',
    'addons/counterstrikesharp/plugins/BotBuy': '9898a9d9eff9bf88aa59857a0d456b7ea8b77653',
    'addons/counterstrikesharp/plugins/BotRandomizer': '028b6f74c716d31dc153b76eb524bf9ef219d0ca',
    'addons/counterstrikesharp/plugins/BotState': 'ae672d36ab3ba0717bc921187d0aa44786b8a864',
    'addons/counterstrikesharp/plugins/NadeSystem': '7605f272d0500a7bad5b6294555485c7721a40da',
}

AIM_DIAGNOSTICS_CS = r'''using System.Text.Json;
using CounterStrikeSharp.API.Core;
using CounterStrikeSharp.API.Core.Capabilities;
using Microsoft.Extensions.Logging;
namespace BotAimImprover;

public partial class BotAimImprover
{
    private long _localKitCount, _localKitEpoch, _hookCalls, _controllerMisses, _visibilityMisses, _writeFailures;
    private string _session = Guid.NewGuid().ToString("N");
    private readonly Dictionary<string,long> _points = new();
    private readonly Dictionary<int,long> _hitgroups = new();
    private object? _lastWrite;
    private void SetLocalKitMode(string mode)
    {
        _aimMode = mode switch { "head"=>AimMode.HEAD,"body"=>AimMode.BODY,"mixed"=>AimMode.MIXED,_=>throw new ArgumentException("Invalid aim mode") };
        _localKitEpoch++;_localKitCount=0;_hookCalls=0;_controllerMisses=0;_visibilityMisses=0;_writeFailures=0;
        _points.Clear();_hitgroups.Clear();_lastWrite=null;_firstOverrideLogged=false;
        Logger.LogInformation("{AimEvidence}",LocalKitEvidence());
    }
    private string LocalKitEvidence()=>JsonSerializer.Serialize(new {
        Kind="localkit-aim-v2",Session=_session,Epoch=_localKitEpoch,Mode=_aimMode.ToString().ToLowerInvariant(),
        Count=_localKitCount,HookCalls=_hookCalls,ControllerMisses=_controllerMisses,VisibilityMisses=_visibilityMisses,
        WriteFailures=_writeFailures,Points=_points,Hitgroups=_hitgroups,LastWrite=_lastWrite,
        Scope="PostHook target memory readback and separate damage observations; gameplay comparison still required"
    });
    private void RegisterLocalKitDiagnostics()
    {
        Capabilities.RegisterPluginCapability(new PluginCapability<Tuple<Action<string>,Func<string>>>("localkit:aim:v1"),
            ()=>Tuple.Create<Action<string>,Func<string>>(SetLocalKitMode,LocalKitEvidence));
        RegisterListener<Listeners.OnMapStart>(_=>{_session=Guid.NewGuid().ToString("N");SetLocalKitMode(_aimMode.ToString().ToLowerInvariant());});
        RegisterEventHandler<EventPlayerHurt>((ev,_)=>{
            if(ev.Attacker is {IsValid:true,IsBot:true}) { _hitgroups.TryGetValue(ev.Hitgroup,out var n);_hitgroups[ev.Hitgroup]=n+1; }
            return HookResult.Continue;
        });
        AddCommand("css_localkit_aim_status","Read Hook entries, actual target writes and observed damage",(_,info)=>{
            info.ReplyToCommand(LocalKitEvidence());Logger.LogInformation("{AimEvidence}",LocalKitEvidence());
        });
    }
    private void RecordLocalKitWrite(CCSBot bot,int point,string? weapon,int slot,int? userId,uint enemy,float x,float y,float z)
    {
        var result=bot.TargetSpot;
        if(result.X!=x||result.Y!=y||result.Z!=z){_writeFailures++;return;}
        _localKitCount++;var name=_aimPoints[point].Name;_points.TryGetValue(name,out var n);_points[name]=n+1;
        _lastWrite=new {Point=name,Weapon=weapon,Slot=slot,UserId=userId,Enemy=enemy,X=x,Y=y,Z=z,Readback=true};
        if(n<3)Logger.LogInformation("[localkit-aim-write] {AimEvidence}",LocalKitEvidence());
    }
}
'''


def run_dotnet(dotnet, args, work, label):
    env = os.environ.copy()
    env.update(DOTNET_CLI_HOME=str(work / 'dotnet-home'), DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='1')
    p = subprocess.run([dotnet, *args], cwd=tx.REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = work / f'{label}.log'
    log.write_bytes(p.stdout)
    tx.require(p.returncode == 0, f'dotnet failed ({label}); see {log}')


def extract_vpk_db(data):
    sig, ver, tree_size = struct.unpack_from('<III', data, 0)
    tx.require(sig == 0x55AA1234 and ver == 2, 'Invalid upstream profile VPK')
    tree = data[28:28 + tree_size]
    idx = tree.find(b'botprofile\x00')
    tx.require(idx >= 0, 'botprofile entry missing in VPK')
    off = idx + len(b'botprofile\x00')
    _, _, archive, entry_offset, length, term = struct.unpack_from('<IHHIIH', tree, off)
    tx.require(archive == 0x7fff and term == 0xffff, 'Unexpected VPK metadata')
    return data[28 + tree_size + entry_offset:28 + tree_size + entry_offset + length]


def build_aim(stage, work, dotnet):
    out = work / 'aim'
    source = out / 'source'
    with ZipFile(stage / ARCHIVES['aim_src'][0]) as z:
        prefix = z.namelist()[0].split('/')[0] + '/'
        for e in z.infolist():
            if e.is_dir(): continue
            rel = e.filename[len(prefix):] if e.filename.startswith(prefix) else e.filename
            p = tx.under(source, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(z.read(e))
    csproj = source / 'BotAimImprover.csproj'
    csproj.write_text(csproj.read_text(encoding='utf-8-sig').replace('1.0.378', '1.0.380'), encoding='utf-8')
    main = source / 'BotAimImprover.cs'
    old = main.read_text(encoding='utf-8-sig')
    text = old

    def replace(a, b):
        nonlocal text
        tx.require(text.count(a) == 1, 'Aim patch anchor mismatch: ' + a[:80])
        text = text.replace(a, b)

    replace('public class BotAimImprover : BasePlugin', 'public partial class BotAimImprover : BasePlugin')
    replace('        AddCommand("bot_aim",', '        RegisterLocalKitDiagnostics();\n        AddCommand("bot_aim",')
    replace('            Server.PrintToConsole(reply);',
            '            if (arg is "head" or "body" or "mixed") SetLocalKitMode(arg);\n            info.ReplyToCommand(reply);\n            Server.PrintToConsole(reply);')
    replace('AimMode.HEAD => wpn == "weapon_awp" ? _priorityTrunk : _priorityHead,', 'AimMode.HEAD => _priorityHead,')
    replace('            IntPtr pCCSBot = hook.GetParam<IntPtr>(0);',
            '            _hookCalls++;\n            IntPtr pCCSBot = hook.GetParam<IntPtr>(0);')
    replace('            if (!bot.IsEnemyVisible)\n                return HookResult.Continue;',
            '            if (!bot.IsEnemyVisible)\n            { _visibilityMisses++; return HookResult.Continue; }')
    replace('            if (botController == null || !TryGetBotEyePosition(botController, out var botEye))\n                return HookResult.Continue;',
            '            if (botController == null || !TryGetBotEyePosition(botController, out var botEye))\n            { _controllerMisses++; return HookResult.Continue; }')
    replace('            // One-time confirmation that the override path actually runs end-to-end.',
            '            RecordLocalKitWrite(bot,chosenIdx,wpn,botController.Slot,botController.UserId,enemyIdx,rx,ry,rz);\n            // One-time confirmation that the override path actually runs end-to-end.')
    main.write_text(text, encoding='utf-8', newline='\n')
    (source / 'LocalKitDiagnostics.cs').write_text(AIM_DIAGNOSTICS_CS, encoding='utf-8', newline='\n')
    diff = list(difflib.unified_diff(old.splitlines(True), text.splitlines(True), fromfile='a/BotAimImprover.cs', tofile='b/BotAimImprover.cs'))
    diff += list(difflib.unified_diff([], AIM_DIAGNOSTICS_CS.splitlines(True), fromfile='/dev/null', tofile='b/LocalKitDiagnostics.cs'))
    (out / 'aim-localkit.patch').write_text(''.join(diff), encoding='utf-8', newline='\n')
    run_dotnet(dotnet, ['restore', str(csproj), '--source', str(Path.home() / '.nuget/packages'), '-p:NuGetAudit=false', '-p:RestoreFallbackFolders='], out, 'aim-restore')
    run_dotnet(dotnet, ['build', str(csproj), '-c', 'Release', '--no-restore', '-p:NuGetAudit=false', '-p:SourceRevisionId=c5a2e0f+14201-localkit'], out, 'aim-build')
    zip_path = out / 'BotAimImprover-patched-source.zip'
    with ZipFile(zip_path, 'w', ZIP_DEFLATED) as z:
        for p in sorted(source.rglob('*')):
            if p.is_file() and not {'bin', 'obj'} & set(p.relative_to(source).parts):
                z.write(p, p.relative_to(source))
        z.write(out / 'aim-localkit.patch', 'aim-localkit.patch')
    return source / 'bin/Release/net10.0', zip_path


def build_nades(stage, work, dotnet):
    out = work / 'nades'
    source = out / 'source'
    with ZipFile(stage / ARCHIVES['nades_src'][0]) as z:
        prefix = z.namelist()[0].split('/')[0] + '/'
        for e in z.infolist():
            if e.is_dir(): continue
            rel = e.filename[len(prefix):] if e.filename.startswith(prefix) else e.filename
            p = tx.under(source, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(z.read(e))
    csproj = source / 'NadeSystem.csproj'
    csproj.write_text(csproj.read_text(encoding='utf-8-sig').replace('1.0.378', '1.0.380'), encoding='utf-8')
    # Apply the existing LocalKit NadeSystem evidence/capability chunks (SmokeCreate is already upstream in 7605f272).
    patch_text = (tx.REPO / 'experiments/nades-14192/nade-14192.patch').read_text(encoding='utf-8-sig')
    chunks = []
    cur = []
    for line in patch_text.splitlines(True):
        if line.startswith('--- ') and cur:
            chunks.append(''.join(cur))
            cur = [line]
        else:
            cur.append(line)
    if cur: chunks.append(''.join(cur))
    for idx, ch in enumerate(chunks):
        header = ch.splitlines()[0] + ' ' + ch.splitlines()[1]
        if 'NadeSystem.cs' in header or 'NadeSystemPlugin.Data.cs' in header:
            continue
        pfile = out / f'chunk-{idx}.patch'
        pfile.parent.mkdir(parents=True, exist_ok=True)
        pfile.write_text(ch, encoding='utf-8', newline='\n')
        r = subprocess.run(['git', 'apply', '--ignore-space-change', str(pfile.resolve())], cwd=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        tx.require(r.returncode == 0, f'NadeSystem chunk {idx} failed: {r.stdout}')
    # Patch NadeSystemPlugin.Data.cs directly around the upstream indexed-load anchor.
    data_cs = source / 'NadeSystemPlugin.Data.cs'
    data_text = data_cs.read_text(encoding='utf-8-sig')
    tx.require('using Microsoft.Extensions.Logging;' not in data_text, 'Unexpected logging import')
    data_text = 'using Microsoft.Extensions.Logging;\n' + data_text
    err_anchor = '            catch (Exception ex)\n            {\n                Server.PrintToConsole('
    tx.require(data_text.count(err_anchor) == 1, 'NadeSystem Data catch anchor mismatch')
    data_text = data_text.replace(
        err_anchor,
        '            catch (Exception ex)\n            {\n                Skip("database_file_error");\n'
        '                Logger.LogError("[NadeSystem] DB file {File}: {Error}", Path.GetFileName(file), ex.Message);\n'
        '                Server.PrintToConsole(',
    )
    loaded_anchor = '        Server.PrintToConsole($"[NadeSystem] Loaded {loaded} grenades from {DataDir}");'
    tx.require(data_text.count(loaded_anchor) == 1, 'NadeSystem Data loaded anchor mismatch')
    data_text = data_text.replace(loaded_anchor, loaded_anchor + '\n        LogEvidence("database-loaded");')
    data_cs.write_text(data_text, encoding='utf-8', newline='\n')
    run_dotnet(dotnet, ['restore', str(csproj), '--source', str(Path.home() / '.nuget/packages'), '-p:NuGetAudit=false', '-p:RestoreFallbackFolders='], out, 'nades-restore')
    run_dotnet(dotnet, ['build', str(csproj), '-c', 'Release', '--no-restore', '-p:NuGetAudit=false', '-p:SourceRevisionId=7605f27+14201-localkit'], out, 'nades-build')
    zip_path = out / 'NadeSystem-patched-source.zip'
    with ZipFile(zip_path, 'w', ZIP_DEFLATED) as z:
        for p in sorted(source.rglob('*')):
            if p.is_file() and not {'bin', 'obj'} & set(p.relative_to(source).parts):
                z.write(p, p.relative_to(source))
    return source / 'bin/Release/net10.0', zip_path


def build_match_setup(bi_zip, work, dotnet):
    out = work / 'match-setup'
    out.mkdir(parents=True, exist_ok=True)
    hider_api = out / 'BotHiderApi.dll'
    with ZipFile(bi_zip) as z:
        hider_api.write_bytes(z.read('addons/counterstrikesharp/shared/BotHiderApi/BotHiderApi.dll'))
    proj = tx.REPO / 'src/CS2LocalKit.MatchSetup/CS2LocalKit.MatchSetup.csproj'
    bin_out = out / 'publish'
    run_dotnet(dotnet, [
        'build', str(proj), '-c', 'Release', '-o', str(bin_out),
        f'-p:BotHiderApiPath={hider_api}', '-p:NuGetAudit=false',
    ], out, 'matchsetup-build')
    return bin_out


def strip_subclass_bind(raw):
    text = raw.decode('utf-8-sig')
    lines = text.splitlines(True)
    kept = [line for line in lines if 'subclass_create' not in line]
    tx.require(len(kept) == len(lines) - 1, 'Expected exactly one subclass_create bind line')
    return ''.join(kept).encode('utf-8')


def build(stage, root, data, dotnet):
    tx.MARKER = tx.INTEGRATION_MARKER
    tx.ensure_closed()
    stage = stage.resolve()
    root = tx.validate_root(root, False)
    data = tx.no_links(data)
    marker = tx.read_json(tx.under(root, tx.MARKER))
    backup = tx.under(data / 'backups/bot-experiment', marker['installId'])
    manifest_path = backup / 'candidate-manifest.json'
    manifest_sha = tx.sha(manifest_path)
    review = tx.read_json(REVIEW)
    tx.require(manifest_sha in review['sourceManifests'] and manifest_sha == marker['manifestSha256'], 'Wrong active source transaction')
    old = tx.reviewed_manifest(manifest_path, root)
    tx.integration_context(old, root)
    tx.require(old['targetBuild'] == review['targetBuild'], 'Wrong target build')
    tx.daily_startup(root)

    for key, (archive, expected) in ARCHIVES.items():
        tx.require(tx.sha(stage / archive) == expected, f'Upstream archive mismatch: {key} ({archive})')

    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=tx.REPO, text=True).strip()
    tx.require(subprocess.run(['git', 'diff', '--quiet'], cwd=tx.REPO).returncode == 0 and
               subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=tx.REPO).returncode == 0,
               'Commit implementation before sealing')

    work = stage.parent / f'build-work-{head[:7]}'
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    aim_bin, aim_src_zip = build_aim(stage, work, dotnet)
    nades_bin, nades_src_zip = build_nades(stage, work, dotnet)
    match_bin = build_match_setup(stage / ARCHIVES['bot_improver'][0], work, dotnet)

    baseline = old['baselineFiles']
    old_daily = data / 'releases/bot-experiment/bot-daily-14196-dc94191'
    old_daily_manifest = tx.read_json(old_daily / 'experiment-manifest.json')

    payload_items = {}  # target -> (bytes, surface)

    # 1. MetaMod 2.0.0-git1494
    with ZipFile(stage / ARCHIVES['metamod'][0]) as mm:
        for rel in sorted(tx.MM_FILES):
            payload_items[f'game/csgo/{rel}'] = (mm.read(rel), 'framework')

    # 2. CounterStrikeSharp v1.0.381 (official native + API + patched gamedata + AutoUpdateEnabled=false)
    core_target = f'{CSS}/configs/core.json'
    core_cfg = tx.read_json(backup / 'preimages' / core_target)
    tx.require(tx.sha(backup / 'preimages' / core_target) == baseline[core_target], 'CSS core preimage drift')
    core_cfg['AutoUpdateEnabled'] = False
    payload_items[core_target] = (tx.json_bytes(core_cfg), 'human-framework')

    with ZipFile(stage / ARCHIVES['css'][0]) as css:
        for name in css.namelist():
            if name.endswith('/'): continue
            target = f'game/csgo/{name}'
            if target.startswith(f'{CSS}/dotnet/'):
                tx.require(tx.digest(css.read(name)) == baseline[target], 'CSS host runtime drift: ' + target)
            elif target.startswith(f'{CSS}/api/'):
                content = css.read(name)
                if tx.digest(content) != baseline.get(target):
                    payload_items[target] = (content, 'human-framework')
        payload_items[f'{CSS}/bin/win64/counterstrikesharp.dll'] = (
            css.read('addons/counterstrikesharp/bin/win64/counterstrikesharp.dll'), 'human-framework')
        gd = tx.read_json(work / 'css-gd.json') if False else __import__('json').loads(
            css.read('addons/counterstrikesharp/gamedata/gamedata.json').decode('utf-8-sig'))
        gd['CBasePlayerPawn_RemovePlayerItem']['signatures']['windows'] += ' ? ? ? ? 48 3B C3'
        payload_items[f'{CSS}/gamedata/gamedata.json'] = (tx.json_bytes(gd), 'human-framework')

    # 3. Bot-Improver v1.4.10 native + shared + managed + grenades + cfgs
    with ZipFile(stage / ARCHIVES['bot_improver'][0]) as bi:
        for name in sorted(bi.namelist()):
            if name.endswith('/'): continue
            target = f'game/csgo/{name}'
            if name.startswith(('addons/BotController/', 'addons/BotHider/', 'addons/BotVision/')):
                payload_items[target] = (bi.read(name), 'bot')
            elif name in {'addons/metamod/BotController.vdf', 'addons/metamod/BotHider.vdf', 'addons/metamod/BotVision.vdf'}:
                payload_items[target] = (bi.read(name), 'bot')
            elif name in {
                'addons/counterstrikesharp/shared/0Harmony/0Harmony.dll',
                'addons/counterstrikesharp/shared/BotControllerApi/BotControllerApi.dll',
                'addons/counterstrikesharp/shared/BotHiderApi/BotHiderApi.dll',
                'addons/counterstrikesharp/shared/BotHiderApi/BotHiderApi.deps.json',
            }:
                payload_items[target] = (bi.read(name), 'bot')
            elif name.startswith('addons/counterstrikesharp/plugins/'):
                parts = name.split('/')
                if len(parts) < 5 or parts[3] not in BOT_PLUGINS or name.endswith('.pdb'):
                    continue
                payload_items[target] = (bi.read(name), 'bot')
            elif name.startswith('cfg/') and name.endswith('.cfg') and 'rush' not in name.lower():
                raw = bi.read(name)
                if name in {'cfg/my_bot_normal_config.cfg', 'cfg/my_bot_ffa_config.cfg'}:
                    raw = strip_subclass_bind(raw)
                payload_items[target] = (raw, 'bot')

        # NadeSystem 48 grenade JSONs
        nade_jsons = sorted(n for n in bi.namelist() if n.startswith('addons/counterstrikesharp/plugins/NadeSystem/grenades/') and n.endswith('.json'))
        tx.require(len(nade_jsons) == 48, f'Expected 48 grenade files, got {len(nade_jsons)}')
        for name in nade_jsons:
            payload_items[f'game/csgo/{name}'] = (bi.read(name), 'bot')

        # Verify Low/Medium/High botprofile.db match our deterministic VPK v2 files
        for lvl in ('Low', 'Medium', 'High'):
            upstream_db = extract_vpk_db(bi.read(f'overrides/{lvl}/botprofile.vpk'))
            local_db = (old_daily / f'profiles/{lvl}/botprofile.db').read_bytes()
            tx.require(upstream_db == local_db, f'botprofile.db changed upstream for {lvl}')

    # 4. Patched BotAimImprover, patched NadeSystem, rebuilt LocalKitMatchSetup
    for name in ('BotAimImprover.dll', 'BotAimImprover.deps.json'):
        payload_items[f'{CSS}/plugins/BotAimImprover/{name}'] = ((aim_bin / name).read_bytes(), 'bot')
    for name in ('NadeSystem.dll', 'NadeSystem.deps.json'):
        payload_items[f'{CSS}/plugins/NadeSystem/{name}'] = ((nades_bin / name).read_bytes(), 'bot')
    for name in ('LocalKitMatchSetup.dll', 'LocalKitMatchSetup.deps.json', 'CS2LocalKit.Core.dll'):
        payload_items[f'{CSS}/plugins/LocalKitMatchSetup/{name}'] = ((match_bin / name).read_bytes(), 'bot')

    # 5. Deterministic Low/Medium/High profile VPKs
    output = data / 'releases/bot-experiment' / f'bot-daily-14201-{head[:7]}'
    tx.require(not output.exists(), f'Immutable candidate already exists: {output}')
    output.mkdir(parents=True)

    profiles = {}
    for lvl in ('Low', 'Medium', 'High'):
        db_src = old_daily / f'profiles/{lvl}/botprofile.db'
        db_dst = output / f'profiles/{lvl}/botprofile.db'
        db_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(db_src, db_dst)
        vpk_bytes = (old_daily / f'bot/overrides/localkit-profiles/{lvl}.vpk').read_bytes()
        target = f'game/csgo/overrides/localkit-profiles/{lvl}.vpk'
        payload_items[target] = (vpk_bytes, 'bot')
        p_meta = copy.deepcopy(old_daily_manifest['dailyPlay']['profiles'][lvl]['profile'])
        tx.require(tx.digest(vpk_bytes) == p_meta['vpkSha256'] and tx.sha(db_dst) == p_meta['dbSha256'], 'Profile hash mismatch')
        profiles[lvl] = dict(target=target, sha256=tx.digest(vpk_bytes), profile=p_meta)
    payload_items[tx.DAILY_PROFILE] = (payload_items['game/csgo/overrides/localkit-profiles/Medium.vpk'][0], 'bot')

    # Write payload files
    files = []
    for target, (content, surface) in sorted(payload_items.items()):
        tx.require(not tx.human_path(target), 'Refused Human path in daily candidate: ' + target)
        rel = 'payload/' + target
        dest = output / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        files.append(dict(target=target, source=rel, sha256=tx.digest(content), surface=surface))

    # Tools
    tools = output / 'tools'
    tools.mkdir()
    scripts = tx.REPO / 'scripts/bot-experiment'
    wrapper = (scripts / 'Invoke-BotExperiment.ps1').read_text(encoding='utf-8-sig')
    (tools / 'Invoke-BotExperiment.ps1').write_text(wrapper.replace("'bot_experiment.py'", "'runtime_integration.py'"), encoding='utf-8')
    for name in ('bot_experiment.py', 'runtime_integration.py'):
        shutil.copyfile(scripts / name, tools / name)
    for name in ('review-14201.json', 'review-14201-2000951.json'):
        shutil.copyfile(Path(__file__).with_name(name), tools / name)

    # Corresponding sources & licenses
    sources_dir = output / 'sources'
    sources_dir.mkdir()
    shutil.copyfile(aim_src_zip, sources_dir / aim_src_zip.name)
    shutil.copyfile(nades_src_zip, sources_dir / nades_src_zip.name)
    local_archive = sources_dir / f'LocalKitDailyPlay-{head[:12]}.zip'
    subprocess.run(['git', 'archive', '--format=zip', '-o', str(local_archive), head,
                    'src/CS2LocalKit.Core', 'src/CS2LocalKit.MatchSetup', 'data/match-setup',
                    'scripts/bot-experiment', 'scripts/compatibility'], cwd=tx.REPO, check=True)
    # Copy upstream licenses preserved from previous sealed candidates
    if (old_daily / 'licenses').is_dir():
        shutil.copytree(old_daily / 'licenses', output / 'licenses')
    human_release = data / 'releases/bot-experiment/human-14201-16f2ab4'
    for lic in sorted(human_release.glob('CounterStrikeSharp-LICENSE*')):
        if lic.is_file():
            shutil.copyfile(lic, output / 'licenses' / lic.name)

    evidence = dict(
        status='ready-for-manual-test',
        targetBuild=old['targetBuild'],
        gameBinaries=old['gameBinaries'],
        sourceManifestSha256=manifest_sha,
        reviewSha256=tx.sha(REVIEW),
        metamod='2.0.0-git1494',
        cssVersion='1.0.381',
        botImproverTag='v1.4.10',
        botRef=tx.BOT_REF_1410,
        realGameAccepted=False,
        evidence=review['evidence'],
    )
    (output / 'integration-review.json').write_bytes(tx.json_bytes(evidence))

    (output / 'README.md').write_text('''# CS2 1.42.0.1 (2000951 / 27045800) Daily Local Play Candidate

Full Enhanced Bot + Human Cosmetics daily-play substrate over the preserved three parent
transactions and Human fixture sidecar.

- Framework: MetaMod 2.0.0-git1494 + official CounterStrikeSharp v1.0.381 (with unique
  Windows CBasePlayerPawn_RemovePlayerItem gamedata pattern and AutoUpdateEnabled=false).
- Bot Runtime: CS2-Bot-Improver v1.4.10 (bbbad35fb7e86988aee11149ed749dc47ce3ebaa),
  including BotController v0.9.2, BotHider v0.7.2, BotVision v0.4.0, BotAI gamedata patches
  (41/41 Windows original-byte verified), BotRandomizer, BotState, BotBuy, plus LocalKit
  Aim (Head/AWP policy + localkit:aim:v1), NadeSystem (localkit:nades:v1 + NadeEvidence),
  and LocalKitMatchSetup.
- Excluded: RoundDamageRecap, RayTrace, Rush mode overrides, and subclass_create keybinds.
- Human Cosmetics: InventorySimulator 3.3.0 + C1.1 preserved untouched; personal preset and
  active Human fixture sidecar transferred across migration.
- Offline -insecure listen server only. Real-game acceptance remains pending user testing.
''', encoding='utf-8')

    coexistence = dict(
        old['coexistence'],
        isolatedModules={},
        evidenceSha256=tx.sha(output / 'integration-review.json'),
    )
    m = {
        'schemaVersion': 1,
        'lane': 'bot-experiment',
        'status': 'candidate',
        'testFixture': False,
        'botRef': tx.BOT_REF_1410,
        'botImproverTag': 'v1.4.10',
        'submodules': SUBMODULES_1410,
        'metamod': {
            'build': 1494,
            'ref': '551efc551e811a88370d7d77e9199bc8dbfcde2a',
            'url': 'https://github.com/alliedmodders/metamod-source/releases/download/2.0.0.1494/mmsource-2.0.0-git1494-windows.zip',
            'archiveSha256': ARCHIVES['metamod'][1],
            'selectedFiles': sorted(tx.MM_FILES),
        },
        'cssVersion': '1.0.381',
        'cssRef': '832d3893ee67de8d7c0fcc1ce837779ccf77b626',
        'cssArchiveSha256': ARCHIVES['css'][1],
        'botImproverArchiveSha256': ARCHIVES['bot_improver'][1],
        'targetBuild': old['targetBuild'],
        'gameBinaries': old['gameBinaries'],
        'baselineFiles': old['baselineFiles'],
        'moduleInventory': old['moduleInventory'],
        'runtimeIntegration': old['runtimeIntegration'],
        'humanPolicy': 'preserve',
        'coexistence': coexistence,
        'defaultDifficulty': 'Medium',
        'profile': profiles['Medium']['profile'],
        'rushActive': False,
        'excludedModules': ['RoundDamageRecap', 'RayTrace'],
        'excludedSubclassBindings': ['my_bot_normal_config.cfg', 'my_bot_ffa_config.cfg'],
        'localKitPatch': {
            'version': 4,
            'dataLayout': 'plugin-grenades-v1',
            'aim': 'c5a2e0f (schema offsets) + uniform Head policy + localkit:aim:v1 + write readback evidence',
            'nades': '7605f27 (upstream SmokeCreate + indexed records) + localkit:nades:v1 + NadeEvidence; all 48 files retained',
            'cssGamedata': 'v1.0.381 + unique Windows CBasePlayerPawn_RemovePlayerItem suffix + AutoUpdateEnabled=false',
        },
        'matchSetup': {
            'schemaVersion': 1,
            'adapter': 'LocalKitMatchSetup',
            'sourceHead': head,
            'sourceArchive': local_archive.relative_to(output).as_posix(),
            'sourceArchiveSha256': tx.sha(local_archive),
        },
        'dailyPlay': {
            'schemaVersion': 1,
            'profiles': profiles,
            'modeFiles': sorted(tx.DAILY_LOADERS),
            'settings': 'app-data/match-setup/daily-play.json',
            'manualAcceptance': 'pending',
        },
        'files': files,
        'builderHead': head,
        'sourceManifestSha256': manifest_sha,
        'compatibility14201': {
            'sourceManifestSha256': manifest_sha,
            'reviewSha256': tx.sha(REVIEW),
            'realGameAccepted': False,
        },
    }
    m['bundleFiles'] = {p: v['sha256'] for p, v in tx.inventory(output).items()
                        if v['kind'] == 'file' and p not in {'experiment-manifest.json', 'MANIFEST.sha256'}}
    manifest_out = output / 'experiment-manifest.json'
    manifest_out.write_bytes(tx.json_bytes(m))
    digest = tx.sha(manifest_out)
    (output / 'MANIFEST.sha256').write_text(digest + '  experiment-manifest.json\n', encoding='utf-8')
    tx.load_candidate(output, digest)
    result = dict(Difficulty=1, Directory=output.name, ManifestSha256=digest,
                  PreservesHuman=True, MatchSetup=True, RuntimeIntegration=True, DailyPlay=True)
    target = tx.REPO / 'temp/compat-14201-20261204/candidate.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(tx.json_bytes(result))
    print(tx.json_bytes(result).decode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--root', type=Path, default=Path('E:/SteamLibrary/steamapps/common/Counter-Strike Global Offensive'))
    parser.add_argument('--data', type=Path, default=Path('E:/CS2MOD'))
    parser.add_argument('--dotnet', default=str(tx.REPO / 'temp/tooling/dotnet/dotnet.exe'))
    args = parser.parse_args()
    build(args.stage, args.root, args.data, args.dotnet)
