/** Bounded local subprocess transport. Request fields never select a command. */
import {execFile} from 'node:child_process';

const ALLOWED_MODULES = new Set(['prl_risk_component.v4', 'prl_treasury_concentration']);
export function localPython(moduleName, input) {
  if (!ALLOWED_MODULES.has(moduleName)) throw new Error('Unlisted local module');
  const executable = process.env.PRL_PYTHON;
  if (!executable) throw new Error('Set PRL_PYTHON to the installed-wheel virtualenv Python');
  if (Buffer.byteLength(input, 'utf8') > 4 * 1024 * 1024) throw new Error('Input exceeds 4MiB');
  return new Promise((resolve, reject) => {
    const child = execFile(executable, ['-I', '-m', moduleName], {
      encoding: 'utf8', timeout: 5000, maxBuffer: 8 * 1024 * 1024,
      windowsHide: true, shell: false,
    }, (error, stdout, stderr) => {
      if (error) return reject(new Error(`Local component failed: ${error.code ?? 'transport'}`));
      if (stderr !== '') return reject(new Error('Local component wrote unexpected stderr'));
      resolve(stdout);
    });
    child.stdin.on('error', reject);
    child.stdin.end(input, 'utf8');
  });
}
