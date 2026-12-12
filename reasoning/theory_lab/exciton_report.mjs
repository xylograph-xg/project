// Render the project Markdown with offline MathML and the scientific figure embedded.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.resolve(here, '../../../process/fomula/research/exciton-loss-clock');
const katex = require(path.resolve(here, '../vendor/katex/katex.min.js'));
const { marked } = await import(pathToFileURL(require.resolve('marked')).href);
const raw = fs.readFileSync(path.join(out, 'report.md'), 'utf8');
const expressions = [];
function remember(content, displayMode) {
    const math = katex.renderToString(content.trim(), {
        displayMode, output: 'mathml', throwOnError: true, strict: 'warn', trust: false
    });
    expressions.push(displayMode ? '<div class="display">' + math + '</div>' : math);
    return 'TXMATH' + (expressions.length - 1) + 'END';
}
const protectedText = raw.replace(/\$\$([\s\S]*?)\$\$/g, (_, s) => remember(s, true))
    .replace(/\$([^\n$]+)\$/g, (_, s) => remember(s, false));
const sections = [];
let body = marked.parse(protectedText).replace(/<h2>([^<]+)<\/h2>/g, (_, name) => {
    const id = 's' + sections.length;
    sections.push({ id, name });
    return '<h2 id="' + id + '">' + name + '</h2>';
});
body = body.replace(/<p>(TXMATH\d+END)<\/p>/g, '$1').replace(/TXMATH(\d+)END/g, (_, n) => expressions[Number(n)]);
body = body.replace('src="results.png"', 'src="data:image/png;base64,' +
    fs.readFileSync(path.join(out, 'results.png')).toString('base64') + '"');
const nav = sections.map(({id, name}) => '<a href="#' + id + '">' + name + '</a>').join('');
const style = `
:root{color-scheme:light;--ink:#1b2e3a;--muted:#45626e;--rule:#cddadd}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#fff;font:17px/1.8 -apple-system,"PingFang SC","Noto Sans CJK SC",sans-serif}
main{max-width:980px;margin:36px auto;padding:0 48px 72px}h1{font-size:clamp(26px,4vw,40px);line-height:1.3;letter-spacing:-.03em}
h2{font-size:1.45rem;line-height:1.55;border-top:1px solid var(--rule);padding-top:1.2em;margin-top:1.9em}a{color:#175b73;text-underline-offset:.2em}
details{padding:10px 14px;border:1px solid var(--rule);border-radius:5px;margin:15px 0 25px}nav{display:grid;gap:4px;padding:9px}summary{cursor:pointer;color:var(--muted)}
.display{overflow-x:auto;overflow-y:hidden;padding:.65em .1em;margin:.6em 0;background:#f4f7f7}
math{font-family:"STIX Two Math","Cambria Math",math;font-size:1.07em}img{width:100%;height:auto}table{border-collapse:collapse;width:100%;font-size:.91em;line-height:1.6;margin:1.2em 0}
td,th{border-bottom:1px solid var(--rule);padding:.45em .55em;text-align:left;vertical-align:top}th{background:#edf3f3}
small{color:var(--muted)}li+li{margin-top:.4em}@media(max-width:650px){main{padding:0 16px}table{display:block;overflow-x:auto;max-width:100%}}
@media print{main{margin:0;padding:0;max-width:none}body{font-size:10.5pt}details{display:none}h2{break-after:avoid}tr,img,.display{break-inside:avoid}a{color:inherit}}
`;
body = body.replace('</h1>', '</h1><details><summary>报告目录</summary><nav>' + nav + '</nav></details>');
const html = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>有限寿命、无序与激子能量的热平衡下界</title><style>' +
    style + '</style><main>' + body + '</main></html>';
fs.writeFileSync(path.join(out, 'report.html'), html);
console.log(JSON.stringify({sections:sections.length, equations:expressions.length, bytes:Buffer.byteLength(html)}));
