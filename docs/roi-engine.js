/* Exact-cent hypothetical build-versus-buy cash model. No network calls. */
(function(root){
  'use strict';
  const FIELDS=['horizon_months','build_upfront_cents','build_monthly_cents','buy_integration_cents','buy_annual_license_cents','buy_monthly_ops_cents'];
  function integer(v,max,min=0){if(!Number.isSafeInteger(v)||v<min||v>max)throw Error('Expected a bounded nonnegative integer.');return v;}
  function ratio(n,d){let a=BigInt(n),b=BigInt(d),x=a<0n?-a:a,y=b;while(y){const t=x%y;x=y;y=t;}a/=x;b/=x;return b===1n?String(a):a+'/'+b;}
  function calculate(inputs){
    if(!inputs||Object.getPrototypeOf(inputs)!==Object.prototype||Object.keys(inputs).sort().join('|')!==FIELDS.slice().sort().join('|'))throw Error('Supply exactly the six model inputs.');
    const horizon=integer(inputs.horizon_months,120,1);for(const k of FIELDS.slice(1))integer(inputs[k],100000000000);
    let build=0,buy=0;const schedule=[];
    for(let month=0;month<=horizon;month++){
      const buildCash=month===0?inputs.build_upfront_cents:inputs.build_monthly_cents;
      const licenseCash=month%12===0&&month<horizon?inputs.buy_annual_license_cents:0;
      const buyCash=(month===0?inputs.buy_integration_cents:inputs.buy_monthly_ops_cents)+licenseCash;
      build+=buildCash;buy+=buyCash;
      schedule.push({month,build_cash_cents:buildCash,buy_cash_cents:buyCash,annual_license_cash_cents:licenseCash,cumulative_build_cents:build,cumulative_buy_cents:buy,cumulative_savings_cents:build-buy});
    }
    const savings=build-buy,licensePayments=Math.ceil(horizon/12),first=schedule.find(x=>x.cumulative_savings_cents>=0);
    const sustained=schedule.find(x=>schedule.slice(x.month).every(y=>y.cumulative_savings_cents>=0));
    const breakEven=build-inputs.buy_integration_cents-horizon*inputs.buy_monthly_ops_cents;
    return {schema_version:1,currency:'USD',assumptions:{...inputs},assumption_status:'HYPOTHETICAL_CALLER_INPUTS_NOT_QUOTES_OR_BUYER_WTP',cash_timing:'Upfront at month0; monthly cash costs at months1..H; annual license at 0,12,...<H; no proration/refund assumed.',totals:{build_cents:build,buy_cents:buy,savings_cents:savings,license_payments:licensePayments},savings_fraction_of_build:build===0?null:ratio(savings,build),roi_fraction_on_buy_cost:buy===0?null:ratio(savings,buy),first_nonnegative_savings_month:first?first.month:null,sustained_nonnegative_savings_month:sustained?sustained.month:null,break_even_annual_license_cents_fraction:ratio(breakEven,licensePayments),nonnegative_license_break_even_exists:breakEven>=0,monthly_cash_schedule:schedule,excluded:['Taxes, financing/discount rates, revenue uplift, execution risk and integration-time promises.','Opportunity cost is not collected cash; alternate engineering scope and retained responsibilities require buyer inputs.']};
  }
  function parseDollars(text){if(typeof text!=='string'||!/^(?:0|[1-9][0-9]{0,9})(?:\.[0-9]{1,2})?$/.test(text)||/[\r\n]/.test(text))throw Error('Enter nonnegative dollars with at most two decimal places.');const [w,p='']=text.split('.');return integer(Number(w)*100+Number(p.padEnd(2,'0')),100000000000);}
  const api={calculate,parseDollars};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.PRLROI=api;
})(typeof self!=='undefined'?self:globalThis);
