"""Freeze page-preserving PDFs and assemble traceable reading materials."""
import csv
import hashlib
import io
import json
import os
import re
import shutil
from pathlib import Path

LIMIT = 6 * 1024 * 1024
COLUMNS = ('quantity', 'value', 'unit', 'sample', 'conditions', 'uncertainty', 'source')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def prepare(source, folder, expected):
    import pymupdf
    frozen = folder / 'source.pdf'
    shutil.copyfile(source, frozen)
    if digest(frozen) != expected:
        raise ValueError('原件与手选登记指纹不同')
    with pymupdf.open(frozen) as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc):
            raise ValueError('PDF 无法读取或需要密码')
        pages = len(doc)
        if pages <= 30 and frozen.stat().st_size <= LIMIT:
            return [dict(first=1, last=pages, file=frozen.name, sha256=expected)]
        toc = sorted({page - 1 for level, _, page in doc.get_toc() if level <= 2 and 1 < page <= pages})
        parts = []
        first = 0
        while first < pages:
            end = min(first + 18, pages)
            if end < pages:
                end = max((p for p in toc if first + 10 <= p <= end), default=end)
            while True:
                with pymupdf.open() as part:
                    part.insert_pdf(doc, from_page=first, to_page=end-1)
                    content = part.tobytes(garbage=4, deflate=True)
                if len(content) <= LIMIT:
                    break
                if end == first + 1:
                    raise ValueError(f'原文第 {end} 页单页超过 6 MiB，需要人工拆分')
                end = first + (end - first) // 2
            name = f'pages-{first+1}-{end}.pdf'
            (folder / name).write_bytes(content)
            parts.append(dict(first=first+1, last=end, file=name, sha256=hashlib.sha256(content).hexdigest()))
            first = end
        return parts


def prompt(parts, step, folder):
    base = Path(__file__).with_name('prompt.md').read_text()
    if step == len(parts):
        summaries = [dict(document=part.get('supplement','主文'),pages=[part['first'], part['last']], overview=r['overview'], handoff=r['handoff'])
                     for part, r in zip(parts, receipts(folder, step))]
        return base + '\n这是独立的全文综合轮。只返回 {"overview":["…"]}。按问题、关键结果、适用条件和冲突组织；合并重复，以原文页码指回分段。材料：\n' + json.dumps(summaries, ensure_ascii=False)
    part = parts[step]
    position = '全文' if len(parts)==1 else ('首段，建立研究问题与符号' if step==0 else
                 '末段，核对前文遗留问题' if step==len(parts)-1 else '中段，承接上段的证据与待解问题')
    if part.get('supplement'):
        position = ('这是同篇文章的补充材料 '+part['supplement']+'。以下页码属于补件，分开引用主文及 S 图表/式号。'
                    '解释补充证据怎样支持或限定正文结论。')
    prev = read_result(folder, step-1)['handoff'] if step else ''
    receipt = folder/'supplements.json'
    if receipt.is_file():
        records = json.loads(receipt.read_text())
        names = [f['name'] for f in records.get('files',[]) if f.get('status')=='已保存']
        base += '\n附件获取状态：'+records['status']+'。'+records.get('evidence','')
        base += '\n本篇已归档的附件：'+('、'.join(names) if names else '未取得独立附件')+'。仅根据本轮附上的文档报告数值。'
    return (base + f"\n{position}。第 {step+1}/{len(parts)} 段，附件第 1 页对应原文 PDF 第 {part['first']} 页，本段至原文第 {part['last']} 页。"
            + '\n前段交接（仅供定位，结论须有本段证据）：' + prev)


def read_result(folder, i):
    return json.loads((folder / f'result-{i+1}.json').read_text())


def receipts(folder, count):
    return [read_result(folder, i) for i in range(count)]


def validate(raw, summary):
    text = raw.strip()
    if text.startswith('> **Local tools unavailable**'):
        prefix_end = text.find('to give the selected ChatGPT Web model access to local tools.')
        if prefix_end >= 0:
            text = text[prefix_end+len('to give the selected ChatGPT Web model access to local tools.'):].strip()
    if text.startswith('```json\n') and text.endswith('```'):
        text = text[8:-3]
    try:
        r = json.loads(text)
    except json.JSONDecodeError:
        # The rendered answer can escape array delimiters and Markdown punctuation.
        rendered = re.sub(r'\\([\[\]_*#`])',r'\1',text)
        # Display-math delimiters can survive the browser as single literal
        # backslashes. Preserve them in string values during JSON decoding.
        rendered = re.sub(r'(?<!\\)\\(?!["\\/bfnrtu])',lambda _: r'\\',rendered)
        try:
            r = json.loads(rendered)
        except json.JSONDecodeError as error:
            # The browser can emit literal quotation marks in Markdown prose.
            # Repair only notes bounded by the adjacent structured data array.
            start = re.search(r'"notes"\s*:\s*"', rendered)
            ends = list(re.finditer(r'"\s*,\s*"data"\s*:\s*\[', rendered))
            if not start or len(ends)!=1 or not start.end() <= error.pos < ends[0].start():
                raise
            end = ends[0].start()
            notes = re.sub(r'(?<!\\)((?:\\\\)*)"', lambda m: m[1]+r'\"', rendered[start.end():end])
            r = json.loads(rendered[:start.end()]+notes+rendered[end:])
        if isinstance(r,dict) and isinstance(r.get('notes'),str) and r'\n\n' in r['notes']:
            r['notes'] = re.sub(r'\\n(?![a-z])','\n',r['notes'])
    if not isinstance(r, dict) or not isinstance(r.get('overview'), list) or not r['overview'] or not all(isinstance(s,str) and s.strip() for s in r['overview']):
        raise ValueError('缺关键结果')
    if not summary:
        if not all(isinstance(r.get(k), str) and r[k].strip() for k in ('notes','handoff')):
            raise ValueError('缺正文或交接')
        if not isinstance(r.get('data'), list) or not all(isinstance(v,dict) and all(isinstance(v.get(k),str) and v[k].strip() for k in COLUMNS) for v in r['data']):
            raise ValueError('数据与条件字段不完整')
    return r


def write(path, content):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(content)
    os.replace(temp, path)


def publish(folder, title, parts):
    from .reading_package import archive, illustrate
    results = receipts(folder, len(parts))
    notes, images = illustrate(folder, parts, results)
    overview = read_result(folder,len(parts))['overview'] if len(parts)>=4 else list(dict.fromkeys(s for r in results for s in r['overview']))
    sections = [f'# {title}', '## 问题与关键结果', '\n'.join('- '+s for s in overview), '[实验数据小包](data-package.zip) · [浏览数据表](data.csv) · [原始 PDF](source.pdf)']
    out = io.StringIO(newline='')
    table = csv.DictWriter(out, fieldnames=(*COLUMNS, 'pdf_segment','document'), extrasaction='ignore')
    table.writeheader()
    for index,(p,r,body) in enumerate(zip(parts,results,notes),1):
        name=p.get('supplement','原文')
        sections.extend([f"<!-- part:{index} -->",f"## {name}第 {p['first']}–{p['last']} 页", f"[查看原图与公式]({p['file']})", body])
        table.writerows(dict(row, document=name,pdf_segment=f"{p['first']}-{p['last']}") for row in r['data'])
    write(folder/'data.csv', out.getvalue())
    write(folder/'report.md','\n\n'.join(sections)+'\n')
    guide = (f'# {title}\n\n共 {sum(len(r["data"]) for r in results)} 条提取记录。'
             '\n\n每行保留指标、数值、单位、样品、条件、不确定度和原出处。'
             'pdf_segment 给出本次附件对应的原文 PDF 起止页。若出处写“附件第 n 页”，'
             '用分段起始页加 n 减一换算。原文页码和期刊印刷页码可能不同。'
             '\n\n未报告或不适用的字段保留原标记。读图估值以记录中的说明为准。'
             f'\n\n来源 PDF 的 SHA-256 为 `{digest(folder/"source.pdf")}`。\n')
    write(folder/'data-guide.md', guide)
    data_assets = [p for p in (folder/'supplements').glob('*') if p.suffix.lower() in ('.xlsx','.zip','.csv','.tsv')]
    archive(folder, 'data-package.zip', [folder/'data.csv', folder/'data-guide.md', *data_assets])
    archive(folder, 'reading-card.zip', [folder/'report.md', folder/'data.csv', folder/'data-package.zip',
                                         folder/'source.pdf', *(folder/p['file'] for p in parts), *images])
