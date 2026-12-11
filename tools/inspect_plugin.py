#!/usr/bin/env python3
"""Generate local, read-only HTML views of this plugin's installed skills."""
from html import escape
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'inspection'
meta = json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))
skills = []
for path in sorted((ROOT / 'skills').glob('*/SKILL.md')):
    text = path.read_text(encoding='utf-8')
    if not text.startswith('---\n'):
        raise ValueError(f'No frontmatter: {path.name}')
    _, header, body = text.split('---', 2)
    fields = dict(line.split(':', 1) for line in header.splitlines() if ':' in line)
    skills.append({'name': fields['name'].strip(), 'description': fields['description'].strip(), 'body': body.strip()})
css = '''*{box-sizing:border-box}html,body{margin:0;min-height:100%;font-family:-apple-system,Helvetica,Arial,sans-serif;background:#f6f7fa;color:#17233a}main{padding:110px 140px}header{padding:28px 40px;background:#303e69;color:white;border-radius:20px;font-size:27px;font-weight:700;letter-spacing:1px}h1{font-size:74px;line-height:1.08;margin:80px 0 20px}.sub{color:#59647c;font-size:34px;margin-bottom:65px}.box{background:white;border:2px solid #dfe3ed;border-radius:28px;padding:55px;box-shadow:0 12px 40px #26385c10}.row{font-size:28px;line-height:1.4;padding:18px 8px;border-bottom:1px solid #e6e9ef;overflow-wrap:anywhere}.row strong{display:block;font-size:31px;color:#30487a}.notice{font-size:29px;font-weight:700;color:#704d2a}footer{color:#59647c;font-size:25px;margin-top:55px}nav a{display:inline-block;margin:0 30px 0 0;color:#30487a}'''
def row(label, value):
    return '<div class="row"><strong>' + escape(str(label)) + '</strong>' + escape(str(value)) + '</div>'
def page(title, subtitle, body):
    return ('<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>' + css + '</style></head><body><main><header>ASSISTENTE LEGALE E PA ITALIANA</header><h1>' + escape(title) + '</h1><div class="sub">' + escape(subtitle) + '</div><section class="box">' + body + '</section><footer>Vista generata dal plugin installato · nessun dato di pratica<nav><a href="overview.html">Panoramica</a><a href="skills.html">Skill</a><a href="workflow.html">Metodo</a></nav></footer></main></body></html>')
OUT.mkdir(parents=True, exist_ok=True)
overview = row('Plugin', meta['name']) + row('Versione', meta['version']) + row('Licenza', meta['license']) + row('Skill rilevate', len(skills)) + '<div class="row notice">Non è consulenza legale.</div>'
(OUT / 'overview.html').write_text(page('Ricerca e pratica', 'Manifest del plugin locale', overview), encoding='utf-8')
listing = ''.join(row(item['name'], item['description']) for item in skills)
(OUT / 'skills.html').write_text(page('Le skill disponibili', 'Descrizioni lette dai file installati', listing), encoding='utf-8')
main_skill = next(item for item in skills if item['name'] == 'ricerca-italia')
body_lines = [line.strip() for line in main_skill['body'].splitlines() if line.strip() and not line.startswith('#')]
workflow = ''.join('<div class="row">' + escape(line) + '</div>' for line in body_lines[:5])
(OUT / 'workflow.html').write_text(page('Metodo di ricerca', 'Estratto della skill installata', workflow), encoding='utf-8')
print(f'Inspection generated: {len(skills)} skills; overview.html, skills.html, workflow.html')
