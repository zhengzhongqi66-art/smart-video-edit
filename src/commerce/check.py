"""Validate the actual output packets and decode every complete movie, offline."""
from pathlib import Path
import subprocess as sp,hashlib,json,sys
root=Path(__file__).resolve().parent
folder=(root/sys.argv[1]).resolve()
if folder.parent!=root or not folder.name.startswith('proof-'):raise ValueError('run directory expected')
info=json.loads((folder/'files.json').read_text('utf8'))
plan=json.loads((folder/'plan.json').read_text('utf8'))
def packets(path):
    p=sp.check_output(['ffprobe','-v','error','-show_packets','-show_entries','packet=data_hash,pts_time','-show_data_hash','sha256','-of','json',str(path)])
    samples=json.loads(p)['packets']
    if any(abs(float(s['pts_time'])-i/25)>1e-5 for i,s in enumerate(samples)):raise ValueError('pts')
    return [s['data_hash'] for s in samples]
headers={}
tails={}
report={}
if len(info['deliveries'])!=4:raise ValueError('a full four-file set is required')
for name,rec in info['deliveries'].items():
    p=folder/name
    if p.resolve().parent!=folder:raise ValueError('unexpected file path')
    with p.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=rec['sha256']:raise ValueError('checksum')
    label,variant=p.stem.split('-')[-2:]
    data=packets(p)
    if len(data)!=rec['frames']:raise ValueError('unexpected frame count')
    head=sum(row[1] for row in plan['heads'][label])
    if variant in tails and tails[variant]!=data[head:]:raise ValueError('shared body is not identical')
    tails[variant]=data[head:]
    if variant in headers and headers[variant]==data[:head]:raise ValueError('opening did not change')
    headers[variant]=data[:head]
    sp.run(['ffmpeg','-v','error','-xerror','-nostdin','-i',str(p),'-f','null','-'],check=True)
    report[name]={'decode':'pass','frames':len(data),'tail_packets':len(tails[variant]),'duration':len(data)/25}
if tails['clean']==tails['design']:raise ValueError('no graphics difference')
report.update(shared_packet_match=True,opening_changed=True,human_review='pending')
(folder/'check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
print(report)
