'use strict';
importScripts('receipt-engine.js');
self.onmessage=async event=>{
  const {id,mode}=event.data;
  try{
    if(mode==='generate'){
      const receipt=await PRLEvidence.generate(event.data.record),raw=PRLEvidence.canonical(receipt);
      self.postMessage({id,status:'OK',receipt,raw,raw_sha256:await PRLEvidence.sha(raw)});
    }else if(mode==='verify'){
      const verdict=await PRLEvidence.verify(event.data.raw,event.data.options);
      self.postMessage({id,status:'OK',verdict});
    }else throw new Error('Unknown receipt operation.');
  }catch(error){self.postMessage({id,status:'ERROR',error:String(error.message||error).slice(0,250)});}
};
