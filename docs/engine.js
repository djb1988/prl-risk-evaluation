/* PRL 0.3.0 browser evaluation mirror. Integer/rational math, no dependencies. */
(function (root) {
  'use strict';
  const S = 100000000n, VS = S*S, MAX_BITS = 8192;
  const classes = ['equity','technology_equity','bond','cash','tbill','other'];
  const categories = ['taxable','tax_deferred','tax_exempt'];
  const tiers = ['declared_priority','loss','long_term_nonloss','short_term_nonloss'];
  const limits = [
    'Hypothetical gain-comparison simulation, not tax advice, tax optimization, a tax bill or guaranteed tax savings.',
    'Account categories and holding periods are caller declarations, not verified legal classifications.',
    'Priority account gains are reported economically; exclusion from the taxable-category proxy does not assert zero actual tax.',
    'No withdrawal, distribution, transfer, exemption, contribution or account-eligibility conclusion is made.',
    'Wash-sale, related-party, household attribution, jurisdiction, tax rates, loss limits, fees and trading constraints are excluded.',
    'Single caller valuation unit and one price/class per ticker; no FX, derivatives, shorts, leverage or market-data retrieval.',
    'Fractional fixed-price sales; proceeds stay in the source account only in this model; no executable orders.',
    'Minimum notional meets the non-cash ticker cap only; declared lot priority is not a global gain/tax optimizer.',
    'All cash aggregates to one concentration bucket; HHI can increase after cap remediation; effective positions are not independent bets.',
    'A household ticker weight is an account-value-weighted average; it cannot exceed the largest corresponding account weight.',
    'Numeric output strings are exact reduced rationals; aggregate rational numerator/denominator complexity is bounded to 8192 bits.'
  ];
  function fail(message) { throw new Error(message); }
  function keys(value, wanted, name) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) fail(name+' must be an object.');
    const actual=Object.keys(value);
    if (actual.length!==wanted.length || wanted.some(k=>!Object.hasOwn(value,k))) fail(name+' has missing or unsupported fields.');
  }
  function decimal(value, name, positive=false, cap=false) {
    if (typeof value!=='string' || value.length>27 || !/^(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?$/.test(value)) fail(name+' must be a plain nonnegative decimal string with at most 18 integer and 8 fractional digits.');
    const p=value.split('.'), n=BigInt(p[0])*S+BigInt((p[1]||'').padEnd(8,'0'));
    if(positive && n===0n) fail(name+' must be positive.');
    if(cap && n>S) fail('max_non_cash_weight must be between 0 and 1.');
    return n;
  }
  function ident(value,name,max=64) {
    if(typeof value!=='string' || Array.from(value).length>256) fail(name+' must be a bounded identifier string.');
    const clean=value.replace(/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+|[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/g,'').toUpperCase();
    if(clean.length<1 || clean.length>max || !/^[A-Z0-9][A-Z0-9._:-]*$/.test(clean)) fail(name+' has unsupported characters or length.');
    return clean;
  }
  const abs=n=>n<0n?-n:n;
  function gcd(a,b) {a=abs(a);b=abs(b);while(b){const t=a%b;a=b;b=t;}return a;}
  function frac(n,d=1n) { if(d===0n) fail('Zero denominator.'); if(d<0n){n=-n;d=-d;}const g=gcd(n,d);return {n:n/g,d:d/g}; }
  function bounded(f) {if(abs(f.n).toString(2).length>MAX_BITS || f.d.toString(2).length>MAX_BITS) fail('Exact rational aggregation exceeds the supported 8192-bit complexity boundary.');return f;}
  function text(n,d=1n) {const f=bounded(typeof n==='object'?n:frac(n,d));return f.d===1n?String(f.n):f.n+'/'+f.d;}
  function add(a,b) {return bounded(frac(a.n*b.d+b.n*a.d,a.d*b.d));}
  function parseRatio(s) {const p=s.split('/');return frac(BigInt(p[0]),BigInt(p[1]||'1'));}
  const cmp=(a,b)=>a<b?-1:a>b?1:0;
  function prepare(accounts) {
    if(!Array.isArray(accounts)||accounts.length<1||accounts.length>1000) fail('accounts must contain 1 through 1000 accounts.');
    const ac=new Map(),groups=new Map();let total=0n,cash=0n,lotCount=0;
    for(const rawAccount of accounts) {
      keys(rawAccount,['account_id','category','lots'],'account');
      const id=ident(rawAccount.account_id,'account_id');
      if(ac.has(id)) fail('Duplicate normalized account_id.');
      const cat=rawAccount.category, lots=rawAccount.lots;
      if(!categories.includes(cat)) fail('Unsupported caller-declared account category.');
      if(!Array.isArray(lots)||!lots.length||lotCount+lots.length>10000) fail('Every account needs lots; the household supports at most 10000 lots.');
      lotCount+=lots.length;
      const a={account_id:id,category:cat,value:0n,cash:0n,groups:new Map(),lot_count:lots.length},seen=new Set();
      for(const raw of lots) {
        keys(raw,['lot_id','ticker','asset_class','shares','price','cost_basis_per_share','holding_period'],'lot');
        const lid=ident(raw.lot_id,'lot_id');if(seen.has(lid)) fail('Duplicate normalized lot_id within an account.');seen.add(lid);
        const ticker=ident(raw.ticker,'ticker',32),cls=raw.asset_class,period=raw.holding_period;
        if(!classes.includes(cls)) fail('Unsupported explicit asset_class.');
        if(!(cls==='cash'?['not_applicable']:['long_term','short_term']).includes(period)) fail('Cash requires not_applicable; non-cash holding_period must be long_term or short_term.');
        const shares=decimal(raw.shares,'shares',true),price=decimal(raw.price,'price',true),basis=decimal(raw.cost_basis_per_share,'cost_basis_per_share'),value=shares*price;
        let g=groups.get(ticker);
        if(!g) {g={ticker,asset_class:cls,price,shares:0n,value:0n,accounts:new Set(),lots:[]};groups.set(ticker,g);}
        else if(g.price!==price||g.asset_class!==cls) fail('Every normalized ticker must use one price and asset_class across the household.');
        g.lots.push({account_id:id,category:cat,lot_id:lid,ticker,asset_class:cls,shares,price,basis,period,value});
        g.shares+=shares;g.value+=value;g.accounts.add(id);a.value+=value;a.groups.set(ticker,(a.groups.get(ticker)||0n)+value);total+=value;
        if(cls==='cash'){a.cash+=value;cash+=value;}
      }
      ac.set(id,a);
    }
    return {accounts:ac,groups,total,cash,lot_count:lotCount};
  }
  function metrics(raw,total) {
    const values=raw.filter(v=>v>0n).sort((a,b)=>cmp(b,a)),sq=values.reduce((a,b)=>a+b*b,0n);
    return {position_count:values.length,hhi:text(sq,total*total),effective_positions:text(total*total,sq),top1_weight:text(values[0],total),top5_weight:text(values.slice(0,5).reduce((a,b)=>a+b,0n),total)};
  }
  function sorted(map){return [...map.entries()].sort((a,b)=>cmp(a[0],b[0]));}
  function aggregate(p,cap) {
    const holdings=[],breaches=[],noncash=[];
    for(const [ticker,g] of sorted(p.groups)) {
      const v=g.value;
      holdings.push({ticker,asset_class:g.asset_class,shares:text(g.shares,S),price:text(g.price,S),market_value:text(v,VS),weight:text(v,p.total),account_count:g.accounts.size,lot_count:g.lots.length});
      if(g.asset_class!=='cash'){noncash.push(v);if(v*S>p.total*cap) breaches.push({ticker,weight:text(v,p.total),minimum_sale_notional:text(v*S-p.total*cap,S*VS)});}
    }
    const accounts=sorted(p.accounts).map(([id,a])=>({account_id:id,category:a.category,lot_count:a.lot_count,total_market_value:text(a.value,VS),cash_value:text(a.cash,VS),concentration:metrics([...a.groups].filter(([t])=>p.groups.get(t).asset_class!=='cash').map(([,v])=>v).concat([a.cash]),a.value)}));
    return {account_count:p.accounts.size,lot_count:p.lot_count,ticker_count:p.groups.size,total_market_value:text(p.total,VS),cash_value:text(p.cash,VS),holdings,accounts,concentration:metrics(noncash.concat([p.cash]),p.total),cash_concentration_method:'all_cash_tickers_combined_into_one_bucket',max_non_cash_weight:text(cap,S),cap_breaches:breaches};
  }
  function rank(l) {return l.category!=='taxable'?0:l.basis>l.price?1:l.period==='long_term'?2:3;}
  function sortLots(a,b) {return cmp(rank(a),rank(b))||cmp(b.basis,a.basis)||cmp(a.account_id,b.account_id)||cmp(a.lot_id,b.lot_id);}
  function remediate(p,cap) {
    const trades=[],targets=[],proceeds=new Map([...p.accounts.keys()].map(k=>[k,0n]));
    let policyGain=frac(0n),policyProxy=frac(0n),proGain=frac(0n),proProxy=frac(0n),minimum=0n;
    for(const [ticker,g] of sorted(p.groups)) {
      if(g.asset_class==='cash') continue;
      const value=g.value,needed=value*S>p.total*cap?value*S-p.total*cap:0n;
      targets.push(value*S-needed);if(!needed) continue;
      minimum+=needed;let remaining=needed,gainNum=0n,proxyNum=0n,totalGain=0n,taxGain=0n;const price=g.price;
      for(const l of g.lots) {const u=l.shares*(price-l.basis);totalGain+=u;if(l.category==='taxable')taxGain+=u;}
      const den=value*S*VS;
      proGain=add(proGain,frac(needed*totalGain,den));proProxy=add(proProxy,frac(needed*taxGain,den));
      for(const l of [...g.lots].sort(sortLots)) {
        if(!remaining) break;
        const sale=remaining<l.value*S?remaining:l.value*S;remaining-=sale;proceeds.set(l.account_id,proceeds.get(l.account_id)+sale);
        const gain=sale*(price-l.basis),included=l.category==='taxable',gd=S*price*VS;
        gainNum+=gain;if(included)proxyNum+=gain;
        trades.push({account_id:l.account_id,account_category:l.category,lot_id:l.lot_id,ticker,priority_tier:tiers[rank(l)],sell_shares:text(sale,S*price*S),sell_notional:text(sale,S*VS),basis_allocated:text(sale*l.basis,gd),economic_realized_gain:text(gain,gd),taxable_category_gain_proxy:text(included?gain:0n,gd)});
      }
      if(remaining) fail('Internal allocation failed to meet the required sale notional.');
      policyGain=add(policyGain,frac(gainNum,S*price*VS));policyProxy=add(policyProxy,frac(proxyNum,S*price*VS));
    }
    const cashByAccount=sorted(p.accounts).map(([id,a])=>({account_id:id,initial_cash_value:text(a.cash*S,S*VS),sale_proceeds:text(proceeds.get(id),S*VS),ending_cash_value:text(a.cash*S+proceeds.get(id),S*VS)}));
    const cash=p.cash*S+minimum,total=p.total*S;
    if(targets.reduce((a,b)=>a+b,0n)+cash!==total||[...proceeds.values()].reduce((a,b)=>a+b,0n)!==minimum) fail('Internal exact value conservation check failed.');
    return {policy:'declared_priority_then_loss_long_short',model:'fixed_value_fractional_sales_cash_stays_in_source_account',max_non_cash_weight:text(cap,S),minimum_sale_notional:text(minimum,S*VS),trades,cash_by_account:cashByAccount,comparison:{baseline:'proportional_sale_of_each_lot_within_each_capped_ticker',policy_economic_realized_gain:text(policyGain),pro_rata_economic_realized_gain:text(proGain),policy_taxable_category_gain_proxy:text(policyProxy),pro_rata_taxable_category_gain_proxy:text(proProxy),hypothetical_gain_proxy_difference:text(add(proProxy,frac(-policyProxy.n,policyProxy.d)))},post_trade_concentration:metrics(targets.concat([cash]),total),post_trade_max_non_cash_weight:text(targets.reduce((a,b)=>a>b?a:b,0n),total),cap_satisfied:targets.every(v=>v*S<=total*cap),exact_value_conservation:true};
  }
  function analyze(request) {
    keys(request,['schema_version','accounts','max_non_cash_weight'],'request');
    if(request.schema_version!=='3.0') fail('Unsupported schema_version; expected string 3.0.');
    const cap=decimal(request.max_non_cash_weight,'max_non_cash_weight',false,true),p=prepare(request.accounts);
    return {schema_version:'3.0',component_version:'0.3.0',arithmetic:'exact_decimal_input_rational_output',household:aggregate(p,cap),remediation:remediate(p,cap),limitations:[...limits]};
  }
  // A bounded JSON reader rejects duplicate keys before normal JSON parsing can discard them.
  function parseStrict(raw) {
    if(typeof raw!=='string'||new TextEncoder().encode(raw).length>4194304) fail('Request exceeds 4194304 bytes.');
    let pos=0; const ws=()=>{while(/[\x20\t\r\n]/.test(raw[pos]||'x'))pos++;};
    function str(){const start=pos++;while(pos<raw.length){const c=raw[pos++];if(c==='"')return JSON.parse(raw.slice(start,pos));if(c==='\\')pos++;}fail('Unterminated JSON string.');}
    function value(depth){if(depth>128)fail('JSON nesting exceeds 128.');ws();const c=raw[pos];
      if(c==='"')return str();
      if(c==='{'){pos++;ws();const obj=Object.create(null);if(raw[pos]==='}'){pos++;return obj;}while(true){ws();if(raw[pos]!=='"')fail('Expected JSON object key.');const k=str();if(Object.hasOwn(obj,k))fail('Duplicate JSON key: '+k);ws();if(raw[pos++]!==':')fail('Expected colon.');obj[k]=value(depth+1);ws();const t=raw[pos++];if(t==='}')return obj;if(t!==',')fail('Expected comma.');}}
      if(c==='['){pos++;ws();const a=[];if(raw[pos]===']'){pos++;return a;}while(true){a.push(value(depth+1));ws();const t=raw[pos++];if(t===']')return a;if(t!==',')fail('Expected comma.');}}
      const m=/^(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)/.exec(raw.slice(pos));if(!m)fail('Invalid JSON value.');pos+=m[0].length;const v=JSON.parse(m[0]);if(typeof v==='number'&&!Number.isFinite(v))fail('Nonfinite JSON number.');return v;
    }
    const result=value(0);ws();if(pos!==raw.length)fail('Unexpected trailing JSON.');return result;
  }
  const presets={
    ILLUSTRATIVE_EQUITY_CREDIT:[-450,-450,-150,-10,-20,-300],
    ILLUSTRATIVE_LIQUIDITY:[-340,-400,-120,-5,-10,-250],
    ILLUSTRATIVE_RATE_DURATION:[-250,-330,-200,-5,-20,-150],
    ILLUSTRATIVE_TECH_CONCENTRATION:[-150,-450,-50,-5,-10,-100]
  };
  function sensitivity(household,name) {
    if(!Object.hasOwn(presets,name))fail('Unknown preset.');let pnl=frac(0n);
    for(const h of household.holdings){const v=parseRatio(h.market_value);pnl=add(pnl,frac(v.n*BigInt(presets[name][classes.indexOf(h.asset_class)]),v.d*1000n));}
    const total=parseRatio(household.total_market_value);
    return {name,total_pnl:text(pnl),portfolio_return:text(frac(pnl.n*total.d,pnl.d*total.n)),stressed_total:text(add(total,pnl)),shocks:Object.fromEntries(classes.map((c,i)=>[c,text(BigInt(presets[name][i]),1000n)])),scope:'Separate exact-rational sensitivity illustration using the SDK v2 preset assumptions; not part of the v3 API result or a forecast.'};
  }
  const api={analyze,parseStrict,sensitivity,presets,classes};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.PRLV3=api;
})(typeof self!=='undefined'?self:globalThis);
