/* Rounded display helpers. Exact output and exact intermediate ratios stay separate. */
(function(root){
  'use strict';
  const abs=n=>n<0n?-n:n;
  function gcd(a,b){a=abs(a);b=abs(b);while(b){const t=a%b;a=b;b=t;}return a;}
  function fraction(n,d=1n){if(d===0n)throw new Error('Zero display denominator');if(d<0n){n=-n;d=-d;}const g=gcd(n,d);return {n:n/g,d:d/g};}
  function parse(value){if(typeof value==='object')return value;const p=value.split('/');return fraction(BigInt(p[0]),BigInt(p[1]||'1'));}
  function add(a,b){a=parse(a);b=parse(b);return fraction(a.n*b.d+b.n*a.d,a.d*b.d);}
  function subtract(a,b){b=parse(b);return add(a,fraction(-b.n,b.d));}
  function divide(a,b){a=parse(a);b=parse(b);return fraction(a.n*b.d,a.d*b.n);}
  function sum(values){return values.reduce((a,b)=>add(a,b),fraction(0n));}
  function number(value){const f=parse(value);if(!f.n)return 0;const ns=abs(f.n).toString(),ds=f.d.toString();const nl=Math.min(16,ns.length),dl=Math.min(16,ds.length);const exponent=ns.length-nl-ds.length+dl;return (f.n<0n?-1:1)*(Number(ns.slice(0,nl))/Number(ds.slice(0,dl)))*10**exponent;}
  function format(value,d=2){const f=parse(value),v=number(f);if(v===0&&f.n!==0n)return f.n<0n?'>−1e−308':'<1e−308';if(!Number.isFinite(v))return v<0?'<−1e308':'>1e308';if(Math.abs(v)>=1e12||(v!==0&&Math.abs(v)<1e-4))return v.toExponential(4);return v.toLocaleString('en-US',{maximumFractionDigits:d});}
  function percent(value){const f=parse(value);return format(fraction(f.n*100n,f.d),2)+'%';}
  const api={parse,add,subtract,divide,sum,number,format,percent};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.PRLDisplay=api;
})(typeof self!=='undefined'?self:globalThis);
