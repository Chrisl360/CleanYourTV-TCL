import base64, hashlib, json, os, re, shutil, subprocess as sp, tempfile, zipfile
from pathlib import Path

def run(*args, **kw):return sp.run(args,check=True,**kw)
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
root=Path('incoming');out=Path('release');out.mkdir()
if (root/'skip.json').is_file():print('No upstream change. No release.');raise SystemExit(0)
info=json.loads((root/'build.json').read_text());commit=info['commit'];slugs=info['slugs']
if not re.fullmatch(r'[a-f0-9]{40}',commit) or len(slugs)!=len(set(slugs)):raise RuntimeError('Invalid build info')
meta={x['slug']:x for x in json.loads(Path('store/addons.json').read_text())}
if not set(meta).issubset(slugs):raise RuntimeError('Incomplete build')
sdk=Path(os.environ['ANDROID_HOME']);manager=shutil.which('sdkmanager') or str(sdk/'cmdline-tools/latest/bin/sdkmanager');run(manager,'build-tools;34.0.0')
bt=sdk/'build-tools/34.0.0'; sign=str(bt/'apksigner');aapt=str(bt/'aapt');align=str(bt/'zipalign')
repo=os.environ['GITHUB_REPOSITORY'];tag='auto-'+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'];entries=[];seen=set()
# The launcher stays signed with its existing local key. Its staging release is uploaded separately.
launcher_tag=Path('store/launcher-tag.txt').read_text().strip()
if not re.fullmatch(r'launcher-[0-9.]+',launcher_tag):raise RuntimeError('Invalid launcher tag')
run('gh','release','download',launcher_tag,'--repo',repo,'--pattern','launcher-preview.apk','--dir',str(out))
def add(path,slug):
    run(sign,'verify',str(path));badging=sp.check_output([aapt,'dump','badging',str(path)],text=True)
    match=re.search(r"package: name='([^']+)' versionCode='(\d+)'",badging);mins=re.search(r"sdkVersion:'(\d+)'",badging)
    if not match or not mins:raise RuntimeError('Missing APK metadata '+slug)
    pkg,version=match.groups()
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+',pkg) or pkg in seen:raise RuntimeError('Repeated/invalid package '+pkg)
    seen.add(pkg);m=meta.get(slug,{})
    if slug=='launcher-preview' and pkg!='com.gathin.tvhome.tclpreview':raise RuntimeError('Unexpected launcher')
    if slug in meta and m['pkg']!=pkg:raise RuntimeError('Unexpected package '+slug)
    if slug not in meta and slug!='launcher-preview':
        manifest=sp.check_output([aapt,'dump','xmltree',str(path),'AndroidManifest.xml'],text=True)
        dream='android.service.dreams.DreamService' in manifest
        m={'dream':dream,'category':'dreams' if dream else 'tools'}
    entries.append(dict(pkg=pkg,name=m.get('name','CleanYourTV TCL' if slug=='launcher-preview' else slug.replace('-',' ')),slug=slug,dream=m.get('dream',False),category=m.get('category','tools'),description=m.get('description',''),versionCode=int(version),minSdk=int(mins.group(1)),sha256=digest(path),url=f'https://github.com/{repo}/releases/download/{tag}/{path.name}'))
with tempfile.TemporaryDirectory() as td:
    key=Path(td)/'store.p12';key.write_bytes(base64.b64decode(os.environ['STORE_KEY_B64'].strip(),validate=True));key.chmod(0o600)
    for slug in slugs:
        if not re.fullmatch(r'[a-z0-9_-]+',slug) or slug=='launcher-preview':raise RuntimeError('Invalid slug')
        incoming=root/(slug+'.apk');aligned=Path(td)/'aligned.apk';dest=out/(slug+'.apk')
        run(align,'-f','4',str(incoming),str(aligned))
        run(sign,'sign','--ks',str(key),'--ks-key-alias','tclstore','--ks-pass','env:STORE_KEY_PASSWORD','--key-pass','env:STORE_KEY_PASSWORD','--out',str(dest),str(aligned))
        add(dest,slug)
add(out/'launcher-preview.apk','launcher-preview')
(out/'catalog.json').write_text(json.dumps(dict(schema=1,upstreamCommit=commit,signingEpoch='store-v1',entries=entries),ensure_ascii=False),encoding='utf-8')
with zipfile.ZipFile(out/'notices.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted((root/'notices').rglob('*')):
        if p.is_file():z.write(p,p.relative_to(root))
# Preserve the original license/credits for the local launcher and embedded themes too.
# These are staged with the launcher and do not contain personal backups.
run('gh','release','download',launcher_tag,'--repo',repo,'--pattern','launcher-notices.zip','--dir',str(out))
assets=[str(p) for p in out.iterdir() if p.is_file()]
# Draft first: clients never see a partially uploaded release.
run('gh','release','create',tag,'--repo',repo,'--draft','--title','CleanYourTV TCL '+tag,'--notes','Unofficial add-on feed. Upstream '+commit+'. Separate store signing key; older debug-signed APKs may require user-confirmed reinstall.',*assets)
run('gh','release','edit',tag,'--repo',repo,'--draft=false','--latest')
