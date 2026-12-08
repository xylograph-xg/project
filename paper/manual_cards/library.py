"""Publish user-facing reading files alongside the configured manual literature library."""
import base64
import html
import json
import os
import re
from urllib.parse import quote
from pathlib import Path


def library_root():
    config = Path(__file__).resolve().parents[1] / 'infrastructure/config/first_round.json'
    seed = Path(json.loads(config.read_text())['manual_literature']['seed_directory']).expanduser()
    return (config.parent / seed).resolve()


def render(folder, title, markdown=None):
    import mistune
    from latex2mathml.converter import convert

    source = (markdown if markdown is not None else (folder/'report.md').read_text()).replace(r'\[\n', '\\[\n')
    def restore_matrix(match):
        tex = match.group().replace(r'\n', '\n').replace('\\\\', '\\')
        return '\\[\n' + tex + '\n\\]'
    source = re.sub(r'^\\\\frac\{d\}\{dt\}.*?^\\\\tag\{1\}',restore_matrix,source,flags=re.M|re.S)
    formulas = {}

    def formula(match):
        tex = next(value for value in match.groups() if value is not None)
        display = match.start(1) >= 0 or match.start(3) >= 0 or '\n' in tex
        key = f'MANUALCARDFORMULA{len(formulas)}END'
        formulas[key] = convert(tex.strip(), display='block' if display else 'inline')
        return key

    source = re.sub(r'\\\[(.*?)\\\]|\\\((.*?)\\\)|\$\$(.*?)\$\$|(?<!\\)\$([^$\n]+?)\$', formula, source, flags=re.S)
    body = mistune.create_markdown(escape=True, plugins=['table'])(source)
    for key, math in formulas.items():
        body = body.replace(key, math)

    def embed(match):
        image = folder/'assets'/match[1]
        return 'src="data:image/png;base64,' + base64.b64encode(image.read_bytes()).decode() + '"'

    body = re.sub(r'src="assets/([\w.-]+\.png)"', embed, body)
    style = ('body{max-width:52rem;margin:3rem auto;padding:0 1.3rem;font:17px/1.75 system-ui}'
             'img{max-width:100%;height:auto}table{border-collapse:collapse}td,th{padding:.35em;border:1px solid #ccc}')
    return (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>'
            f'<style>{style}</style><main>{body}</main></html>')


def deliver(folder, title, parts, library=None):
    from .edition import publish
    return publish(folder, title, parts, library or library_root())


def edited_markdown(folder,edition,published):
    markdown = edition.get('markdown')
    if markdown is not None and edition.get('edited_parts',published)<published:
        marker=f"<!-- part:{edition['edited_parts']+1} -->"
        latest=(folder/'report.md').read_text()
        if marker in latest: markdown += '\n\n'+latest[latest.index(marker):]
    return markdown


def with_summary(body, summary):
    if not summary:
        return body
    section = '<section aria-label="小结"><h2>小结</h2><p>' + html.escape(summary).replace('\n','<br>') + '</p></section>'
    return re.sub(r'(<main\b[^>]*>|<body\b[^>]*>(?!.*<main\b))', lambda m: m[0] + section,
                  body, count=1, flags=re.I | re.S)


def reading_html(folder, title, parts, original, collection, edition):
    existing = folder/'report.html'
    markdown = edited_markdown(folder,edition,len(parts))
    use_existing = (markdown is None and existing.is_file() and
                    existing.stat().st_mtime_ns >= (folder/'report.md').stat().st_mtime_ns and
                    not any(p.get('supplement') for p in parts))
    body = existing.read_text() if use_existing else render(folder,title,markdown)
    pdf_url = quote(os.path.relpath(original,collection))
    links = {'source.pdf': pdf_url}
    links.update({p['file']:f"{pdf_url}#page={p['first']}" for p in parts if p['file']!='source.pdf'})
    for p in parts:
        if p.get('supplement'):
            full = '补充材料/'+p['supplement']
            if full.lower().endswith('.docx'):
                full += '.pdf'
            links[p['file']] = quote(full)+f"#page={p['first']}"
    for p in parts:
        target = links[p['file']].split('#')[0]
        pattern = r'href="' + re.escape(p['file']) + r'#page=(\d+)"'
        body = re.sub(pattern, lambda m: f'href="{target}#page={p["first"] + int(m[1]) - 1}"', body)
    for name,url in links.items():
        body = body.replace(f'href="{name}"',f'href="{url}"')
    for name,mime in [('data.csv','text/csv;charset=utf-8'),('data-package.zip','application/zip')]:
        content = base64.b64encode((folder/name).read_bytes()).decode()
        body = body.replace(f'href="{name}"',f'download="{name}" href="data:{mime};base64,{content}"')
    return with_summary(body, edition.get('summary',''))
