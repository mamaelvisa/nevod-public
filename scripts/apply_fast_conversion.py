# Apply the fast per-cycle conversion to every stored static payload and show
# the gap distribution at 1.5%, static vs fast. No re-run: reconvert_cycles_fast
# is a post-processing step on the cycle list.
import sys,json,glob,os; sys.path.insert(0,'.'); sys.path.insert(0,'scripts')
from datetime import datetime, timedelta
import numpy as np, pandas as pd
from python_bridge import symbol_spec, tick_cache
from python_bridge.basket_builder import conversion_rule_for_currency
from python_bridge.engine.portfolio import reconvert_cycles_fast
from year_verify_campaign import _post_liquidation_cycles, TINY_BASE_USD, GAP_FLAG_PCT
st=json.load(open('run_catalog/YEAR_VERIFY/state.json',encoding='utf-8'))
man=json.load(open('run_catalog/YEAR_VERIFY/manifest.json',encoding='utf-8'))
sym_of={j['key']:j['symbol'] for j in man['jobs']}
_ct={}
def conv_ticks(sym):
    if sym not in _ct:
        _ct[sym]=tick_cache.load_or_fetch(sym, datetime(2024,7,1), datetime(2025,7,6))
    return _ct[sym]
from dataclasses import dataclass
@dataclass
class C: direction:int; open_time:object; close_time:object; profit:float
def gap(mt5,py): return (mt5-py)/abs(mt5)*100 if mt5 else float('inf')
rows=[]
for j in man['jobs']:
    key=j['key']; sym=j['symbol']
    p=os.path.join('scratch/farmnode_results',key+'.result.json')
    if not os.path.exists(p): continue
    pay=json.load(open(p,encoding='utf-8'))
    if not pay.get('cycles'): continue
    mt5=(st['mt5_results'].get(key) or {}).get('result',{}).get('profit')
    if mt5 is None: continue
    static_net=(pay.get('metrics') or {}).get('net_profit_liquidation')
    spec=symbol_spec.load(sym); rule=conversion_rule_for_currency(spec.currency_profit)
    ghost=_post_liquidation_cycles(pay)
    if rule is None:
        fast_net=static_net
    else:
        conv_sym,inv=rule
        cyc=[C(c['direction'],c['open_time'],c.get('close_time'),c['profit']) for c in pay['cycles']]
        # if the run truncated on liquidation, only the pre-liq cycles count
        n=(pay.get('metrics') or {}).get('trades')
        if ghost>0 and n: cyc=cyc[:n]
        try: fast_net=reconvert_cycles_fast(cyc, conv_ticks(conv_sym), inv, spec.usd_per_unit_per_lot, spec.contract_size)
        except Exception as e: fast_net=static_net
    rows.append((key,sym,mt5,static_net,fast_net,ghost))
# summarize
def flagged(net):
    n=0
    for k,s,mt5,st_,f,g in rows:
        v=net(st_,f)
        if abs(mt5)<TINY_BASE_USD: continue
        if abs(gap(mt5,v))>GAP_FLAG_PCT: n+=1
    return n
fs=flagged(lambda s,f:s); ff=flagged(lambda s,f:f)
print(f'jobs scored: {len(rows)}')
print(f'flagged at >{GAP_FLAG_PCT}%:  static {fs}  ->  fast {ff}')
print()
print("%-12s%-7s%9s%8s%8s%9s%8s%6s" % ('job','sym','MT5','static','gap%','fast','gap%','ghost'))
moved=sorted(rows, key=lambda r:-(abs(gap(r[2],r[3]))-abs(gap(r[2],r[4]))))
for k,s,mt5,stt,f,g in moved:
    if abs(mt5)<TINY_BASE_USD: continue
    g1,g2=gap(mt5,stt),gap(mt5,f)
    if abs(g1)>GAP_FLAG_PCT or abs(g2)>GAP_FLAG_PCT:
        print("%-12s%-7s%9.0f%8.0f%8.1f%9.0f%8.1f%6d" % (k,s,mt5,stt,g1,f,g2,g))
