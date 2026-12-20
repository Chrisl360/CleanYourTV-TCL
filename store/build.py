import json, os, re, shutil, subprocess as sp
from pathlib import Path

def run(*args, **kw):
    return sp.run(args, check=True, **kw)

out=Path('work/out').resolve(); out.mkdir(parents=True,exist_ok=True)
up=Path('work/upstream').resolve()
run('git','clone','--depth','1','--filter=blob:none','--sparse','https://github.com/Gathin23/cleanyourtv.git',str(up))
run('git','-C',str(up),'sparse-checkout','set','addons','launcher')
commit=sp.check_output(['git','-C',str(up),'rev-parse','HEAD'],text=True).strip()
# Scheduled runs do not rebuild an unchanged successful feed; dispatch can retry or force a fresh release.
if os.getenv('GITHUB_EVENT_NAME')=='schedule':
    try:
        previous=json.loads(sp.check_output(['gh','release','download','--repo',os.environ['GITHUB_REPOSITORY'],'--pattern','catalog.json','--output','-'],text=True))
        if previous.get('upstreamCommit')==commit and previous.get('signingEpoch')=='store-v1':
            (out/'skip.json').write_text('{}');raise SystemExit(0)
    except (sp.CalledProcessError,ValueError):pass
sdk=Path(os.environ['ANDROID_HOME']); manager=shutil.which('sdkmanager') or str(sdk/'cmdline-tools/latest/bin/sdkmanager')
run(manager,'platforms;android-34','build-tools;34.0.0')
projects=[p for p in (up/'addons').iterdir() if (p/'app/build.gradle').is_file() or (p/'app/build.gradle.kts').is_file()]
expected={x['slug'] for x in json.loads(Path('store/addons.json').read_text())}
if not expected.issubset({p.name for p in projects}):raise RuntimeError('Existing add-on project disappeared; review manually')
notices=out/'notices';notices.mkdir();shutil.copy2(up/'LICENSE',notices)
for p in sorted(projects):
    if not re.fullmatch(r'[a-z0-9_-]+',p.name):raise RuntimeError('Invalid project name')
    print('Building',p.name,flush=True)
    run('bash','gradlew','--no-daemon','assembleRelease','--console=plain',cwd=p,env={k:v for k,v in os.environ.items() if k!='GH_TOKEN'})
    release=p/'app/build/outputs/apk/release'
    apk=next((x for x in [release/'app-release.apk',release/'app-release-unsigned.apk'] if x.is_file()),None)
    if apk is None:raise RuntimeError(f'Missing APK {p.name}')
    shutil.copy2(apk,out/(p.name+'.apk'))
    dest=notices/p.name;dest.mkdir()
    for f in p.iterdir():
        if f.is_file() and re.match(r'^(LICENSE|COPYING|NOTICE|CREDITS|README)',f.name,re.I):shutil.copy2(f,dest)
(notices/'UPSTREAM.txt').write_text('https://github.com/Gathin23/cleanyourtv\n'+commit+'\n')
(out/'build.json').write_text(json.dumps({'commit':commit,'slugs':sorted(p.name for p in projects)}))
