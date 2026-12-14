#!/usr/bin/env python3
import hashlib, json, os, re, sys, time
import requests

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
PWD_ID = sys.argv[1] if len(sys.argv) > 1 else '7d10502b3b89'
OUTDIR = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser('~/workspace/goals/luigi-s-mansion-2-iphone-port/hidden_files/downloads')
os.makedirs(OUTDIR, exist_ok=True)
DONE_PATH = os.path.join(OUTDIR, 'quark_download.done')
RESULTS_PATH = os.path.join(OUTDIR, 'download_results.json')

def load_done():
    done = {}
    if os.path.exists(DONE_PATH):
        for line in open(DONE_PATH, encoding='utf-8'):
            line=line.strip()
            if not line: continue
            try:
                rec=json.loads(line); done[rec.get('fid')]=rec
            except Exception:
                pass
    return done

def append_done(rec):
    with open(DONE_PATH,'a',encoding='utf-8') as f:
        f.write(json.dumps(rec,ensure_ascii=False)+'\n')

def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()

s=requests.Session()
H={'User-Agent':UA,'Referer':'https://pan.quark.cn/'}
r=s.post('https://drive-pc.quark.cn/1/clouddrive/share/sharepage/token?pr=ucpro&fr=pc',json={'pwd_id':PWD_ID,'passcode':''},headers=H,timeout=30)
print('token http',r.status_code,flush=True)
j=r.json(); print('token code',j.get('code'),j.get('message'),flush=True)
stoken=j['data']['stoken']

files=[]
def walk(fid,prefix=''):
    page=1
    while True:
        r2=s.get('https://drive-pc.quark.cn/1/clouddrive/share/sharepage/detail',params={'pr':'ucpro','fr':'pc','pwd_id':PWD_ID,'stoken':stoken,'pdir_fid':fid,'_page':page,'_size':100,'_sort':'file_type:asc,file_name:asc'},headers=H,timeout=30)
        d=r2.json(); lst=((d.get('data') or {}).get('list')) or []
        for it in lst:
            name=it.get('file_name') or ''
            path=f"{prefix}/{name}" if prefix else name
            if it.get('dir'):
                print('DIR ',path,flush=True); walk(it['fid'],path)
            else:
                rec={'path':path,'name':name,'fid':it.get('fid'),'share_fid_token':it.get('share_fid_token'),'size':it.get('size'),'format_type':it.get('format_type'),'category':it.get('category')}
                files.append(rec); print('FILE',path,rec['size'],flush=True)
        if len(lst)<100: break
        page+=1

walk('0')
manifest_path=os.path.join(OUTDIR,'quark_manifest.json')
json.dump(files,open(manifest_path,'w',encoding='utf-8'),ensure_ascii=False,indent=2)
print('manifest',manifest_path,'files',len(files),flush=True)

game_like=[f for f in files if re.search(r'\.(nsp|nsz|xci|xcz|zip|7z|rar)$',f['name'],re.I)]
# Prefer explicit game containers; archives are also targets because user may share a packed dump.
targets=game_like or files
print('targets',[(t['path'],t['size']) for t in targets],flush=True)

def get_url(f):
    fid=f['fid']; ftok=f['share_fid_token']
    try:
        r=s.post('https://drive-pc.quark.cn/1/clouddrive/file/download?pr=ucpro&fr=pc',json={'fids':[fid],'pwd_id':PWD_ID,'stoken':stoken,'fids_token':[ftok]},headers=H,timeout=30)
        d=r.json(); print(f['name'],'direct',d.get('code'),d.get('message'),flush=True)
        if d.get('code')==0 and d.get('data'):
            return d['data'][0].get('download_url'),'direct'
    except Exception as e:
        print(f['name'],'direct error',e,flush=True)
    try:
        r=s.get('https://drive.quark.cn/1/clouddrive/share/sharepage/rich_text/preview',params={'fid':fid,'fid_token':ftok,'fr':'h5','pr':'ucpro','pwd_id':PWD_ID,'stoken':stoken},headers={'User-Agent':UA,'Referer':'https://vt.quark.cn/','Origin':'https://vt.quark.cn','x-clouddrive-st':'null'},timeout=30)
        d=r.json(); print(f['name'],'rich_text',d.get('code'),d.get('message'),flush=True)
        if d.get('code')==0:
            return (d.get('data') or {}).get('download_url'),'rich_text'
    except Exception as e:
        print(f['name'],'rich_text error',e,flush=True)
    return None,None

done=load_done()
results=[]
for f in targets:
    expected=int(f['size'] or 0)
    safe_name=re.sub(r'[\\/:*?"<>|]','_',f['name'])
    out=os.path.join(OUTDIR,safe_name)
    if f['fid'] in done and os.path.exists(out) and os.path.getsize(out)==expected:
        rec=done[f['fid']]
        print('SKIP done',out,flush=True)
        results.append({**f,'downloaded':True,'via':rec.get('via'),'local_path':out,'local_size':os.path.getsize(out),'sha256':rec.get('sha256')})
        continue
    if os.path.exists(out) and os.path.getsize(out)==expected and expected>0:
        digest=sha256(out); rec={**f,'downloaded':True,'via':'existing','local_path':out,'local_size':expected,'sha256':digest}
        append_done(rec); results.append(rec); print('SKIP exists verified',out,digest,flush=True); continue
    url,via=get_url(f)
    if not url:
        print('NO URL',f['path'],flush=True); results.append({**f,'downloaded':False,'error':'no url'}); continue
    tmp=out+'.part'
    start=os.path.getsize(tmp) if os.path.exists(tmp) else 0
    if start>expected:
        os.remove(tmp); start=0
    headers={'User-Agent':UA}
    if start:
        headers['Range']=f'bytes={start}-'
    print('DOWNLOAD',f['path'],'via',via,'expected',expected,'resume_from',start,flush=True)
    got=start
    last_report=got
    with requests.get(url,headers=headers,timeout=180,stream=True) as resp:
        if start and resp.status_code==200:
            # Server ignored Range; restart cleanly.
            start=0; got=0
            mode='wb'
        else:
            resp.raise_for_status(); mode='ab' if start else 'wb'
        with open(tmp,mode) as fh:
            for chunk in resp.iter_content(chunk_size=1024*1024):
                if chunk:
                    fh.write(chunk); got+=len(chunk)
                    if got-last_report>=100*1024*1024:
                        print(' progress',got,'/',expected,flush=True); last_report=got
    print(' downloaded',got,'expected',expected,'match',got==expected,flush=True)
    if expected and got!=expected:
        results.append({**f,'downloaded':False,'via':via,'local_path':tmp,'local_size':got,'error':'size mismatch'})
    else:
        os.replace(tmp,out); digest=sha256(out)
        rec={**f,'downloaded':True,'via':via,'local_path':out,'local_size':got,'sha256':digest}
        append_done(rec); results.append(rec); print(' verified',out,digest,flush=True)

json.dump(results,open(RESULTS_PATH,'w',encoding='utf-8'),ensure_ascii=False,indent=2)
print('done',[(r['name'],r.get('downloaded'),r.get('local_size')) for r in results],flush=True)
