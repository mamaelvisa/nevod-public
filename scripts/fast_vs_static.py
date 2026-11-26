import sys,json,os; sys.path.insert(0,'.'); sys.path.insert(0,'scripts')
from year_verify_campaign import _py_liquidation, _post_liquidation_cycles, TINY_BASE_USD, GAP_FLAG_PCT
st=json.load(open('run_catalog/YEAR_VERIFY/state.json',encoding='utf-8'))
man=json.load(open('run_catalog/YEAR_VERIFY/manifest.json',encoding='utf-8'))
def load(d):
    o={}
    for j in man['jobs']:
        p=os.path.join(d,j['key']+'.result.json')
        if os.path.exists(p):
            pay=json.load(open(p,encoding='utf-8'))
            if 'error' not in pay and (pay.get('metrics') or {}).get('net_profit_liquidation') is not None:
                o[j['key']]=_py_liquidation(pay)
    return o
static=load('scratch/farmnode_results'); fast=load('scratch/fast_results')
def gap(mt5,py): return (mt5-py)/abs(mt5)*100 if mt5 else float('inf')
both=[j['key'] for j in man['jobs'] if j['key'] in static and j['key'] in fast]
def flag(m):
    n=0
    for k in both:
        mt5=(st['mt5_results'].get(k) or {}).get('result',{}).get('profit')
        if mt5 is None or abs(mt5)<TINY_BASE_USD: continue
        v=static[k] if m=='s' else fast[k]
        if abs(gap(mt5,v))>GAP_FLAG_PCT: n+=1
    return n
print(f'jobs compared: {len(both)}')
print(f'flagged >{GAP_FLAG_PCT}%:  static {flag("s")}  ->  FAST {flag("f")}')
# improvements and regressions
print()
print("%-12s%9s%8s%8s%8s%8s" % ('job','MT5','static%','fast%','delta','note'))
rows=[]
for k in both:
    mt5=(st['mt5_results'].get(k) or {}).get('result',{}).get('profit')
    if mt5 is None or abs(mt5)<TINY_BASE_USD: continue
    gs,gf=gap(mt5,static[k]),gap(mt5,fast[k])
    rows.append((k,mt5,gs,gf))
# show all still-flagged after fast, worst first
still=sorted([r for r in rows if abs(r[3])>GAP_FLAG_PCT], key=lambda r:-abs(r[3]))
print('--- STILL flagged after fast (%d) ---' % len(still))
for k,mt5,gs,gf in still:
    print("%-12s%9.0f%8.1f%8.1f%8.1f" % (k,mt5,gs,gf,gf-gs))
