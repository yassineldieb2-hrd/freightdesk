# Records real API responses for the public demo build (frontend/src/lib/demo.ts).
# Needs the local stack running (db, api, Ollama). Usage: python scripts/record_demo.py frontend/public/demo/recordings.json
import json, urllib.request, urllib.error, re, datetime, sys
env=open(r'C:/Users/mahmo/projects/freightdesk/.env',encoding='utf-8').read()
KEY=re.search(r'^API_KEY=(.*)$',env,re.M).group(1).strip()
def call(m,p,b=None):
    r=urllib.request.Request('http://127.0.0.1:8800'+p,method=m,data=None if b is None else json.dumps(b).encode(),headers={'X-API-Key':KEY,'Content-Type':'application/json'})
    try: return json.load(urllib.request.urlopen(r,timeout=300))
    except urllib.error.HTTPError as e: return json.load(e)
states={}
def snap(name, extra=None):
    s=dict(extra or {})
    for p in ['/health','/incidents','/vehicles','/drivers','/shipments','/customers','/simulate/scenarios','/activity?limit=12','/notifications']:
        s['GET '+p]=call('GET',p)
    for it in s['GET /incidents'].get('data') or []:
        i=it['id']
        s[f'GET /incidents/{i}']=call('GET',f'/incidents/{i}')
        s[f'GET /activity?entity_type=incident&entity_id={i}&limit=30']=call('GET',f'/activity?entity_type=incident&entity_id={i}&limit=30')
        s[f'GET /notifications?incident_id={i}']=call('GET',f'/notifications?incident_id={i}')
    states[name]=s
    print('state',name,len(s),flush=True)
def sim(sc): return call('POST','/simulate',{'scenario':sc,'via':'api','reset_first':True})
DRIVER_PHONE=None
# clear
snap('clear',{'POST /demo/reset':call('POST','/demo/reset')})
def approve_all(base, inc, setup):
    for rec in inc['recommendations']:
        if not rec['feasible']: continue
        setup()
        cur=call('GET',f"/incidents/{inc['id']}")['data']
        a=call('POST',f"/incidents/{inc['id']}/approve",{'decided_by':'x','recommendation_id':rec['id'],'expected_version':cur['version']})
        d=call('POST',f"/notifications/dispatch?incident_id={inc['id']}")
        snap(f"{base}|approved:{rec['id']}",{'POST approve':a,'POST dispatch':d})
    setup()
    r=call('POST',f"/incidents/{inc['id']}/reject",{'decided_by':'x','reason':'demo'})
    snap(f"{base}|rejected",{'POST reject':r})
for sc in ['warehouse_delay','breakdown','uncertain_delay']:
    res=sim(sc)
    inc=res['data']['incident']
    snap(sc,{'POST simulate':res})
    if inc['status']=='awaiting_approval':
        approve_all(sc, inc, lambda sc=sc: sim(sc))
    elif inc['status']=='needs_clarification':
        drivers=call('GET','/drivers')['data']
        phone=next(d['phone'] for d in drivers if d['full_name']==inc['driver_name'])
        for m in [60,120,240]:
            def setup(m=m, sc=sc):
                sim(sc)
                return call('POST','/incidents',{'text':f'Estimated delay is about {m} minutes.','sender_phone':phone,'channel':'dispatcher','analyse':True})
            cr=setup()
            ci=call('GET',f"/incidents/{inc['id']}")['data']
            base=f'{sc}|clarified:{m}'
            snap(base,{'POST create':cr})
            print(' clarified',m,ci['status'],flush=True)
            if ci['status']=='awaiting_approval':
                approve_all(base, ci, setup)
out={'recordedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'states':states}
json.dump(out,open(sys.argv[1],'w',encoding='utf-8'),ensure_ascii=False)
print('done',len(states))
