import argparse, hashlib, json, gzip, sqlite3, pathlib, urllib.request, tempfile, shutil, re
from collections import defaultdict
SOURCE = "https://github.com/yaraamraladl2020-design/smart-service-database-release/releases/download/database-v36/manifest.json"
def sha(path):
    with open(path,"rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def download(url,path):
    with urllib.request.urlopen(url,timeout=90) as r, open(path,"wb") as w: shutil.copyfileobj(r,w)
def write(root,path,obj):
    p=root/path; p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
def build(out):
    with tempfile.TemporaryDirectory() as temp:
        p=pathlib.Path(temp); download(SOURCE,p/"source.json")
        m=json.loads((p/"source.json").read_text(encoding="utf-8")); a=m["asset"]; version=int(m["database_version"])
        if m["schema_version"]!=1 or not a["download_url"].startswith("https://github.com/yaraamraladl2020-design/smart-service-database-release/releases/download/"): raise ValueError("Unexpected source")
        download(a["download_url"],p/"source.gz")
        if sha(p/"source.gz")!=a["sha256_compressed"]: raise ValueError("Compressed checksum mismatch")
        with gzip.open(p/"source.gz","rb") as r,open(p/"source.db","wb") as w: shutil.copyfileobj(r,w)
        if sha(p/"source.db")!=a["sha256_database"]: raise ValueError("Database checksum mismatch")
        c=sqlite3.connect((p/"source.db").as_uri()+"?mode=ro",uri=True); c.row_factory=sqlite3.Row
        if c.execute("pragma quick_check").fetchone()[0]!="ok": raise ValueError("SQLite integrity")
        root=out/("v"+str(version)); root.mkdir(parents=True,exist_ok=True)
        models=[dict(x) for x in c.execute("select id,brand_id,name,normalized_name,type_id,type_name,fault_count from models where active=1 order by sort_order,name")]
        types=[dict(x) for x in c.execute("select id,name from fault_types")]
        counts=0; codes=defaultdict(list); seen=set()
        for model in models:
            mid=model["id"]
            if not re.fullmatch(r"[a-z0-9_]+",mid) or mid in seen: raise ValueError("Unexpected model id")
            seen.add(mid)
            rows=[dict(x) for x in c.execute("select id,code,normalized_code,type_id,title,summary,description,causes_text,remedy_text,extra_text from faults where model_id=? order by sort_order,code,id",(mid,))]
            if len(rows)!=model["fault_count"]: raise ValueError("Model count mismatch "+mid)
            counts+=len(rows); summaries=[]
            for i,row in enumerate(rows):
                ix=i//24
                summary={k:row[k] for k in ("id","code","normalized_code","type_id","title")}
                summary["chunk"]=ix
                summaries.append(summary)
                codes[row["normalized_code"]].append([mid,ix,row["id"]])
            write(root,"models/"+mid+".json",summaries)
            for i in range(0,len(rows),24): write(root,"details/"+mid+"/"+str(i//24)+".json",rows[i:i+24])
        if len(models)!=m["models_count"] or counts!=m["faults_count"]: raise ValueError("Manifest count mismatch")
        buckets=defaultdict(dict)
        for key,rows in codes.items(): buckets[hashlib.sha256(key.encode()).hexdigest()[:2]][key]=rows
        for key,rows in buckets.items(): write(root,"codes/"+key+".json",rows)
        write(root,"catalog.json",{"models":models,"types":types,"codes":sorted(codes)})
        write(out,"manifest.json",{"schema":1,"version":version,"display":m["display_version"],"models":len(models),"faults":counts,"source_sha256":a["sha256_database"],"base":"v"+str(version)})
        c.close()
        files=list(root.rglob("*.json")); print("OK",len(models),counts,len(codes),len(files),sum(x.stat().st_size for x in files),"max",max(x.stat().st_size for x in files))
if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("--out",type=pathlib.Path,default=pathlib.Path("online-data")); args=p.parse_args(); build(args.out.resolve())
