'use strict';
importScripts('engine.js');
self.onmessage=event=>{
  try {
    const request=PRLV3.parseStrict(event.data.raw);
    self.postMessage({id:event.data.id,output:{status:'OK',result:PRLV3.analyze(request)}});
  } catch(error) {
    self.postMessage({id:event.data.id,output:{status:'INVALID_INPUT',error:String(error.message||error).slice(0,250)}});
  }
};
