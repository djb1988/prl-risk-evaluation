(function(){
  'use strict';
  const el=id=>document.getElementById(id),set=(id,value)=>{el(id).textContent=value;};
  const money=c=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:2}).format(c/100);
  let worker=null,timer=null,seq=0,pendingMode=null,lastROI=null;
  function download(name,text){const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function receiptStatus(text,error=false){set('receipt-status',text);el('receipt-status').classList.toggle('error',error);}
  function staleVerification(label,message){set('receipt-verdict',label);el('receipt-verdict').className='pill';set('receipt-verification','');receiptStatus(message);}
  function cancelPending(){if(pendingMode){seq++;done();receiptStatus('Inputs changed. Run this evidence operation again.');}}
  function canGenerate(){el('receipt-generate').disabled=!!pendingMode||!globalThis.PRL_CURRENT_EVALUATION;}
  function done(){clearTimeout(timer);if(worker)worker.terminate();worker=null;pendingMode=null;canGenerate();el('receipt-verify').disabled=false;el('receipt-alter').disabled=!el('receipt-json').value;}
  function operation(mode,payload){
    if(worker)worker.terminate();clearTimeout(timer);pendingMode=mode;canGenerate();el('receipt-verify').disabled=true;el('receipt-alter').disabled=true;
    staleVerification(mode==='generate'?'Generating receipt…':'Verification in progress…',mode==='generate'?'Creating a receipt from the current calculation.':'Checking the current receipt and supplied fingerprints.');
    worker=new Worker('receipt-worker.js');const id=++seq;
    worker.onmessage=e=>{if(e.data.id!==seq)return;const data=e.data;done();if(data.status!=='OK'){receiptStatus(data.error,true);return;}
      if(mode==='generate'){
        el('receipt-json').value=data.raw;el('receipt-anchor').value=data.receipt.sha256;el('receipt-raw-anchor').value=data.raw_sha256;el('receipt-download').disabled=false;el('receipt-alter').disabled=false;
        receiptStatus('Receipt created. The original policy, request and result bytes are bound to these fingerprints. Save the fingerprint separately before editing the receipt.');
        set('receipt-verdict','Ready to verify');el('receipt-verdict').className='pill';set('receipt-verification','');
      }else{
        const v=data.verdict;set('receipt-verdict',v.valid?'Matches the supplied fingerprint':'Change or invalid record detected');el('receipt-verdict').className=v.valid?'pill good':'pill';
        set('receipt-verification',JSON.stringify(v,null,2));receiptStatus(v.valid?'The receipt is internally consistent and matches the digest you supplied. This does not authenticate its author or validate a suitability decision.':'Verification failed. Inspect the differences below; keep your original fingerprint unchanged.',!v.valid);
      }
    };
    worker.onerror=()=>{done();set('receipt-verdict','Verification unavailable');receiptStatus('The evidence worker could not complete. Try the offline Python component.',true);};
    worker.postMessage({id,mode,...payload});timer=setTimeout(()=>{seq++;done();set('receipt-verdict','Operation timed out');receiptStatus('Stopped after 8 seconds. Use a smaller synthetic record or the offline component.',true);},8000);
  }
  el('receipt-issued').value=new Date().toISOString().replace(/\.\d{3}Z$/,'Z');
  el('receipt-generate').addEventListener('click',()=>{
    const current=globalThis.PRL_CURRENT_EVALUATION;
    if(!current||current.request_json!==el('request').value){receiptStatus('Run the current portfolio input before making a receipt.',true);return;}
    try{
      const request=JSON.parse(current.request_json),policy={policy_id:'HOUSEHOLD-CAP',policy_version:'1.0',scope:'Synthetic fixed-price household cap simulation; no suitability decision.',thresholds:{max_non_cash_weight:request.max_non_cash_weight}};
      operation('generate',{record:{schema_version:'1.0',record_id:el('receipt-record').value,actor_id:el('receipt-actor').value,issued_at:el('receipt-issued').value,policy_json:JSON.stringify(policy,null,2),risk_request_json:current.request_json,risk_response_json:current.response_json}});
    }catch(e){receiptStatus(String(e.message||e),true);}
  });
  el('receipt-verify').addEventListener('click',()=>{
    const raw=el('receipt-json').value;if(new TextEncoder().encode(raw).length>16777216){receiptStatus('Receipt exceeds the 16 MiB limit.',true);return;}
    operation('verify',{raw,options:{expected_sha256:el('receipt-anchor').value||null,expected_raw_sha256:el('receipt-exact').checked?(el('receipt-raw-anchor').value||null):null,require_anchor:true}});
  });
  el('receipt-alter').addEventListener('click',()=>{try{const raw=el('receipt-json').value;if(new TextEncoder().encode(raw).length>262144)throw Error('For the interactive alteration example, use a receipt smaller than 256 KiB.');const r=JSON.parse(raw);r.payload.record_id=r.payload.record_id==='ALTERED'?'ALTERED-AGAIN':'ALTERED';el('receipt-json').value=JSON.stringify(r,null,2);staleVerification('Edited — verify again','The recorded label was changed. The saved fingerprint was preserved. Verify to detect the change.');}catch(e){receiptStatus(String(e.message||e),true);}});
  el('receipt-json').addEventListener('input',()=>{cancelPending();staleVerification('Edited — verify again','The receipt changed. Verify the current record against the saved fingerprint.');el('receipt-download').disabled=!el('receipt-json').value;});
  el('receipt-download').addEventListener('click',()=>{download('prl-evidence-receipt.json',el('receipt-json').value);});
  el('receipt-anchor-download').addEventListener('click',()=>{download('prl-evidence-fingerprints.json',JSON.stringify({schema_version:'1.0',expected_sha256:el('receipt-anchor').value||null,expected_raw_sha256:el('receipt-raw-anchor').value||null,scope:'Caller-retained fingerprints; no signer authentication or timestamp attestation.'},null,2)+'\n');});
  for(const id of ['receipt-anchor','receipt-raw-anchor','receipt-exact'])el(id).addEventListener('input',()=>{cancelPending();staleVerification('Verification inputs changed — verify again','The expected fingerprint or verification option changed. Verify again before relying on a result.');});
  for(const id of ['receipt-record','receipt-actor','receipt-issued'])el(id).addEventListener('input',()=>{if(pendingMode==='generate')cancelPending();});
  document.addEventListener('prl-evaluation-complete',canGenerate);
  document.addEventListener('prl-evaluation-stale',()=>{if(pendingMode==='generate'){seq++;done();receiptStatus('Portfolio input changed during generation. Run the updated input and create a new receipt.',true);}canGenerate();});
  canGenerate();
  const dollarFields=['build_upfront_cents','build_monthly_cents','buy_integration_cents','buy_annual_license_cents','buy_monthly_ops_cents'];
  function renderROI(){try{
    const inputs={horizon_months:Number(el('roi-horizon').value)};for(const key of dollarFields)inputs[key]=PRLROI.parseDollars(el('roi-'+key).value);
    const result=PRLROI.calculate(inputs);lastROI=result;el('roi-download').disabled=false;
    set('roi-build',money(result.totals.build_cents));set('roi-buy',money(result.totals.buy_cents));set('roi-saving',money(result.totals.savings_cents));
    set('roi-saving-label',result.totals.savings_cents===0?'Equal modeled cash cost':result.totals.savings_cents>0?'Modeled cost reduction from buying':'Modeled extra cost from buying');
    set('roi-conclusion',result.totals.savings_cents===0?'Both paths have equal modeled cash cost.':result.totals.savings_cents>0?'Buying costs less under these inputs.':'Building costs less under these inputs.');
    set('roi-timing','First nonnegative savings: '+(result.first_nonnegative_savings_month===null?'none in this horizon':'month '+result.first_nonnegative_savings_month)+'. Sustained through horizon: '+(result.sustained_nonnegative_savings_month===null?'none':'from month '+result.sustained_nonnegative_savings_month)+'.');
    const rows=el('roi-schedule');rows.replaceChildren();
    for(const row of result.monthly_cash_schedule){const tr=document.createElement('tr');for(const value of [String(row.month),money(row.cumulative_build_cents),money(row.cumulative_buy_cents),money(row.cumulative_savings_cents)]){const td=document.createElement('td');td.textContent=value;tr.append(td);}rows.append(tr);}
    const svg=el('roi-chart'),ns='http://www.w3.org/2000/svg';svg.replaceChildren();const schedule=result.monthly_cash_schedule,max=Math.max(1,...schedule.flatMap(x=>[x.cumulative_build_cents,x.cumulative_buy_cents]));
    for(const [key,color]of [['cumulative_build_cents','#355479'],['cumulative_buy_cents','#2468e8']]){const line=document.createElementNS(ns,'polyline');line.setAttribute('points',schedule.map(x=>(30+x.month/inputs.horizon_months*580)+','+(180-x[key]/max*155)).join(' '));line.setAttribute('stroke',color);line.setAttribute('stroke-width','3');line.setAttribute('fill','none');svg.append(line);}
    el('roi-error').textContent='';
  }catch(e){lastROI=null;el('roi-download').disabled=true;for(const id of ['roi-build','roi-buy','roi-saving'])set(id,'—');set('roi-timing','');el('roi-chart').replaceChildren();el('roi-schedule').replaceChildren();set('roi-conclusion','Update the inputs to calculate.');set('roi-error',String(e.message||e));}}
  function roiExample(small){const values={build_upfront_cents:small?'6000':'28800',build_monthly_cents:small?'100':'600',buy_integration_cents:'4800',buy_annual_license_cents:'6000',buy_monthly_ops_cents:'200'};el('roi-horizon').value='36';for(const [k,v]of Object.entries(values))el('roi-'+k).value=v;renderROI();}
  el('roi-form').addEventListener('input',renderROI);el('roi-example').addEventListener('click',()=>roiExample(false));el('roi-small').addEventListener('click',()=>roiExample(true));el('roi-download').addEventListener('click',()=>{if(lastROI)download('prl-build-vs-buy-assumptions.json',JSON.stringify(lastROI,null,2)+'\n');});
  roiExample(false);
})();
