"""Run from repository root. Treat upstream files as data only."""
import argparse, csv, hashlib, json, re, sqlite3, subprocess, unicodedata
from pathlib import Path

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def strip(s):
    s=s.lstrip('\ufeff \r\n\t')
    for _ in range(3):
        if not s.startswith('---'):break
        m=re.match(r'^---[ \t]*\r?\n.{0,32000}?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)',s,re.S)
        if not m:break
        s=s[m.end():].strip()
    return s.strip()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--rebuild',action='store_true')
    ap.add_argument('--source',type=Path,default=Path('local/artifacts'))
    args=ap.parse_args()
    m=json.loads(Path('manifest.json').read_text())
    import io
    first,second=[Path(f'skills-{i}.csv').read_bytes().replace(b'\r\n',b'\n') for i in (1,2)]
    check(first.partition(b'\n')[0]==second.partition(b'\n')[0],'Header mismatch')
    raw=first+second.partition(b'\n')[2]
    check(hashlib.sha256(raw).hexdigest()==m['index_sha256'],'Index checksum mismatch')
    with io.StringIO(raw.decode('utf-8'),newline='') as f:
        rows=list(csv.DictReader(f))
    check(len(rows)==len({r['id'] for r in rows})==100000,'Count or duplicate ID')
    check(sum(int(r['gold_candidate']) for r in rows)==68258,'Candidate count')
    check(len(m['parts'])==31,'Part count')
    for i,r in enumerate(rows):
        check(int(r['idx'])==i and r['part'] in m['parts'],'Index order')
    check(rows==sorted(rows,key=lambda r:sha('42:'+r['id'])),'Seed order')
    print('Verified 100000 IDs, 68258 candidates,',len({r['repo'].lower() for r in rows}),'repos')
    if not args.rebuild:return
    import pyarrow.parquet as pq
    out=Path('local')
    out.mkdir(exist_ok=True)
    args.source.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(out/'corpus.sqlite')
    db.execute('create table if not exists skills(idx integer primary key,id text unique,name text,description text,body text,gold_candidate int)')
    db.execute('create table if not exists done(part text primary key)')
    for part,h in sorted(m['parts'].items()):
        check(re.fullmatch(r'part-\d{5}\.parquet',part),part)
        if db.execute('select 1 from done where part=?',(part,)).fetchone():continue
        path=args.source/part
        if not path.exists():
            url='https://huggingface.co/datasets/mvaccargiu/gitskills/resolve/'+m['snapshot']+'/data/artifacts/'+part
            tmp=path.with_suffix('.partial')
            subprocess.run(['curl','-fLsS','--proto','=https','--retry','3','-o',str(tmp),url],check=True)
            check(digest(tmp)==h,'Download mismatch '+part)
            tmp.rename(path)
        else:check(digest(path)==h,'File mismatch '+part)
        wanted={(r['repo'],r['path'],r['blob']):r for r in rows if r['part']==part}
        cols=['repo_full_name','path','file_sha','content','name','description','dedup_primary','frontmatter_valid','content_sha_ok']
        with db:
            for batch in pq.ParquetFile(path).iter_batches(512,columns=cols):
                for a in batch.to_pylist():
                    if not (a['dedup_primary'] and a['frontmatter_valid'] and a['content_sha_ok']==1):continue
                    loc=(a['path'] or '').replace(chr(92),'/').removeprefix('./')
                    key=(a['repo_full_name'],loc,a['file_sha'])
                    r=wanted.pop(key,None) or wanted.pop((key[0],'sha256:'+sha(loc),key[2]),None)
                    if not r:continue
                    raw=a['content']
                    check(sha(raw)==r['raw_sha256'],r['id'])
                    body=strip(raw)
                    check(sha(' '.join(unicodedata.normalize('NFKC',body).casefold().split()))==r['id'],r['id'])
                    db.execute('insert into skills values(?,?,?,?,?,?)',(int(r['idx']),r['id'],a['name'].strip(),a['description'].strip(),body,int(r['gold_candidate'])))
            check(not wanted,'Missing rows in '+part)
            db.execute('insert into done values(?)',(part,))
        print('Verified',part,flush=True)
    check(list(db.execute('select idx,id,gold_candidate from skills order by idx'))==[(i,r['id'],int(r['gold_candidate'])) for i,r in enumerate(rows)],'Final membership mismatch')
    db.close()
    print('Ready: local/corpus.sqlite')

if __name__=='__main__':main()
