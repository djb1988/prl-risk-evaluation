/* Portfolio Risk Labs — explicit local draft actions only. */
(() => {
'use strict';
const catalog = {"before_agreement": "Confirm the legal contracting provider, authorized signers, scope, capacity, acceptance procedure and verified payment instructions in a separate written agreement.", "boundary": "This unsigned request is for scope review. It does not create a contract, license, invoice, payment obligation or delivery reservation.", "catalog_version": "2026.12.12-v24", "common_terms": ["Prices are proposed in USD, excluding applicable taxes and agreed pass-through charges.", "Scope, capacity, rights, payment timing and acceptance require a separate written agreement.", "No automatic payment, renewal, production permission or ownership transfer occurs through this page.", "The components run in the customer environment. Customer hosting, data permissions and operational controls remain with the customer.", "Portfolio Risk Labs is a trading name. Provider legal identity, authorized signers and verified payment instructions remain to be agreed; no formed legal entity or signed deal is asserted."], "company": "Portfolio Risk Labs", "components": {"prl-fiduciary-evidence": "Evidence Byte-Integrity Component 0.2.0", "prl-risk-component": "Household Portfolio Risk Component 0.4.0", "prl-treasury-concentration": "Treasury Concentration Component 0.1.0"}, "contact": "hello@portfoliorisklabs.com", "credit": "Proposed credit, only if included in the signed upgrade agreement: actual settled pilot fees, up to $2,500, applied once to one eligible annual OEM or internal source upgrade executed within 60 calendar days of agreed pilot kickoff. Full advertised net prices assume the full pilot fee has settled. No credit against unpaid fees, cash refund, automatic renewal or automatic license grant.", "default_component": "prl-risk-component", "deliverables": ["One named component version for one organization, one application and one agreed evaluation deployment.", "Up to ten agreed synthetic fixtures, a versioned input/output mapping and one acceptance summary.", "Up to four hours of bounded asynchronous integration assistance during the agreed 30-day period."], "limits": "Up to 10 agreed synthetic fixtures and 4 support hours. No automatic renewal.", "payment": "Proposed total: $2,500 USD for 30 calendar days. $1,250 at agreed kickoff and $1,250 on acceptance under the written agreement.", "scope": "One selected released component, one legal entity, one named application and one agreed evaluation deployment for 30 calendar days. Added environments or live operations require a new scope.", "title": "Portfolio Risk Labs \u2014 unsigned pilot request", "upgrades": "Proposed annual OEM upgrades: $24,000/year for one component, $30,000/year for any two, or $36,000/year for all three. A nonexclusive internal source license for one defined component snapshot is proposed at $45,000 once. Proposed credit, only if included in the signed upgrade agreement: actual settled pilot fees, up to $2,500, applied once to one eligible annual OEM or internal source upgrade executed within 60 calendar days of agreed pilot kickoff. Full advertised net prices assume the full pilot fee has settled. No credit against unpaid fees, cash refund, automatic renewal or automatic license grant. With the full $2,500 settled-fee credit, proposed net fees are $21,500, $27,500, $33,500 for Year 1, or $42,500 once for source. Rights, acceptance and payment require a separate signed agreement."};
const ids = ['buyer-organization','project-name','pilot-component','start-date','acceptance-case'];
const byId = id => document.getElementById(id);
const clean = (id, limit) => Array.from(String(byId(id).value || '').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g,'').trim()).filter(char=>!(char.length===1&&char.charCodeAt(0)>=0xD800&&char.charCodeAt(0)<=0xDFFF)).slice(0,limit).join('');
const selection = () => catalog.components[clean('pilot-component',100)] || '[Select a released component]';
function draftText() {
  return [catalog.title,'UNSIGNED REQUEST — NO ORDER PLACED','',
    'Buyer organization: '+(clean('buyer-organization',120)||'[To be agreed]'),
    'Application: '+(clean('project-name',120)||'[To be agreed]'),
    'Component: '+selection(),
    'Preferred start: '+(clean('start-date',10)||'[To be agreed]'),'',
    'Synthetic acceptance case: '+(clean('acceptance-case',1200)||'[Agree in writing]'),'',
    'Scope: '+catalog.scope,catalog.limits,...catalog.deliverables,'',catalog.payment,'',
    catalog.upgrades,'',...catalog.common_terms,'',catalog.before_agreement,catalog.boundary,'',
    'Catalog: '+catalog.catalog_version,catalog.company,catalog.contact,''].join('\n');
}
function refresh() {
  const text=draftText();byId('request-preview').textContent=text;
  const summary=['Unsigned pilot request for review',
    'Organization: '+clean('buyer-organization',120),'Application: '+clean('project-name',120),
    'Component: '+selection(),'Preferred start: '+clean('start-date',10),
    'Synthetic acceptance case: '+clean('acceptance-case',300),
    catalog.payment,catalog.boundary,'Catalog: '+catalog.catalog_version,
    'Please agree scope and acceptance criteria before any invoice or license.'].join('\n');
  byId('email-request').href='mailto:'+catalog.contact+'?subject='+encodeURIComponent('PRL unsigned pilot request')+'&body='+encodeURIComponent(summary);
  return text;
}
ids.forEach(id=>byId(id).addEventListener('input',refresh));
byId('prepare-request').addEventListener('click',()=>{refresh();byId('request-status').textContent='Unsigned draft prepared locally. No message, order or payment submitted.';});
byId('download-request').addEventListener('click',()=>{
  const url=URL.createObjectURL(new Blob([refresh()],{type:'text/plain;charset=utf-8'}));
  const link=document.createElement('a');link.href=url;link.download='PRL_Pilot_Request_UNSIGNED.txt';
  document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  byId('request-status').textContent='Unsigned draft downloaded. Review it before sending. No message or payment submitted.';
});
byId('print-request').addEventListener('click',()=>{refresh();window.print();});
window.addEventListener('beforeprint',refresh);
byId('clear-request').addEventListener('click',()=>{
  ids.forEach(id=>{byId(id).value=id==='pilot-component'?catalog.default_component:'';});
  refresh();byId('request-status').textContent='Entries cleared. Nothing was submitted.';
});
byId('email-request').addEventListener('click',()=>{refresh();byId('request-status').textContent='Review the draft in your email application and choose whether to send it.';});
refresh();
})();
