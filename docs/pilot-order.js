(() => {
  'use strict';
  const fields = ['buyer-organization', 'project-name', 'pilot-component', 'start-date', 'acceptance-case'];
  const byId = id => document.getElementById(id);
  const value = id => byId(id).value.trim();
  const components = {risk: 'Risk 0.4.0', evidence: 'Evidence 0.2.0', treasury: 'Treasury concentration 0.1.0'};
  function draftText() {
    return [
      '# Portfolio Risk Labs — proposed pilot scope',
      'UNSIGNED PROPOSAL — NO ORDER PLACED', '',
      'Buyer organization: ' + (value('buyer-organization') || '[To be agreed]'),
      'Application/project: ' + (value('project-name') || '[To be agreed]'),
      'Component: ' + components[value('pilot-component')],
      'Proposed start: ' + (value('start-date') || '[To be agreed]'), '',
      'Acceptance case: ' + (value('acceptance-case') || '[Agree a synthetic/anonymized input and exact expected result]'), '',
      'Scope: One component in one application; up to 10 synthetic/anonymized cases and four support hours. Thirty days from a mutually agreed start, subject to written scope and capacity.', '',
      'Deliverables: Agreed evaluation inputs, component outputs, comparison with written acceptance criteria, and an integration findings note. Production deployment and redistribution rights require separate terms.', '',
      'Proposed total: $2,500. Proposed payment: $1,250 at agreed kickoff and $1,250 on acceptance under the written agreement. No invoice, payment link or charge is created by this draft.', '',
      "Possible next step: Proposed annual OEM upgrades: $24,000/year for one component, $30,000/year for any two, or $36,000/year for all three. A nonexclusive internal source license for one defined component snapshot is proposed at $45,000 once. Proposed credit, only if included in the signed upgrade agreement: actual settled pilot fees, up to $2,500, applied once to one eligible annual OEM or internal source upgrade executed within 60 calendar days of agreed pilot kickoff. Full advertised net prices assume the full pilot fee has settled. No credit against unpaid fees, cash refund, automatic renewal or automatic license grant. With the full $2,500 settled-fee credit, proposed net fees are $21,500, $27,500, $33,500 for Year 1, or $42,500 once for source. Rights, acceptance and payment require a separate signed agreement.", '',
      'Before agreement: Confirm the PRL legal contracting provider, both authorized signers, final scope, acceptance procedure and verified payment instructions. Portfolio Risk Labs is used here as a trading name; legal entity formation is not asserted.', '',
      'Provider legal name / authorized signer: ____________________',
      'Buyer authorized signer / agreement date: ____________________', '',
      'This unsigned proposal does not create a contract, license, invoice or payment obligation. Filling, printing or downloading it does not accept terms or reserve capacity.', '',
      'Portfolio Risk Labs',
      'hello@portfoliorisklabs.com', ''
    ].join('\n');
  }
  byId('download-pilot').addEventListener('click', () => {
    const blob = new Blob([draftText()], {type: 'text/plain;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = 'PRL_Pilot_Proposal_UNSIGNED.txt';
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    byId('pilot-status').textContent = 'Unsigned draft downloaded locally. No order, payment or message was submitted.';
  });
  function preparePrint() {
    byId('printed-acceptance').textContent = value('acceptance-case') || '[Agree the acceptance case in writing]';
  }
  window.addEventListener('beforeprint', preparePrint);
  byId('print-pilot').addEventListener('click', () => { preparePrint(); window.print(); });
  byId('reset-pilot').addEventListener('click', () => {
    for (const id of fields) byId(id).value = id === 'pilot-component' ? 'risk' : '';
    byId('pilot-status').textContent = 'Entries cleared. Nothing was submitted.';
  });
})();
