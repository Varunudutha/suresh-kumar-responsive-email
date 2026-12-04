"""Reproduce browser rendering and local path checks with Python Playwright.
Default: in-memory preview (original markup and CSS; image URLs replaced with
pixel-identical data URLs). Direct file navigation may be tested with --direct.
"""
from pathlib import Path
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import json,csv,os,base64,re,sys
root=Path(__file__).resolve().parents[1]
original=(root/'newsletter.html').read_text()
links=dict((r['CTA'],r['Destination']) for r in csv.DictReader((root/'LINK_REGISTER.csv').open()))
expected=['Cash flow clarity','Simplify daily operations','Plan the next quarter']
markup=BeautifulSoup(original,'html.parser')
image_paths={i['src']:root/i['src'] for i in markup.select('img')}
assert all(p.is_file() for p in image_paths.values())
preview=original
for src,path in image_paths.items():
    preview=preview.replace(f'src="{src}"',f'src="data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}"')
direct='--direct' in sys.argv
results=[]
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
    for w in [320,375,480,600,800,1440]:
        page=browser.new_page(viewport={'width':w,'height':900},device_scale_factor=1)
        errors=[]; page.on('pageerror',lambda err:errors.append(str(err)))
        if direct: page.goto((root/'newsletter.html').as_uri(),wait_until='load')
        else: page.set_content(preview,wait_until='load')
        data=page.evaluate('''() => {const box=e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom}};return {viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth,container:box(document.querySelector('.email-container')),images:[...document.images].map(i=>({alt:i.alt,loaded:i.complete&&i.naturalWidth>0,box:box(i)})),rows:[...document.querySelectorAll('.editorial-row')].map(e=>({image:box(e.querySelector('.stack-image')),copy:box(e.querySelector('.stack-copy')),heading:e.querySelector('h2').textContent})),heading:box(document.querySelector('h1')),footer:box(document.querySelector('.footer-cell')),links:[...document.querySelectorAll('a')].map(a=>({label:a.textContent.trim(),href:a.getAttribute('href'),box:box(a)}))}}''')
        checks={}
        for a in data['links']:
            path=links.get(a['label']); dest=root/a['href']; exists=dest.is_file()
            checks[a['label']]={'target':a['href'],'exists':exists,'matches_register':path==a['href'],'has_heading':exists and bool(BeautifulSoup(dest.read_text(),'html.parser').find('h1'))}
            if exists:
                target=browser.new_page(viewport={'width':w,'height':900})
                if direct: target.goto(dest.as_uri(),wait_until='load')
                else: target.set_content(dest.read_text(),wait_until='load')
                checks[a['label']]['destination_rendered']=target.locator('h1').is_visible(); target.close()
        if direct:
            for label,path in links.items():
                page.get_by_role('link',name=label,exact=True).click(); page.wait_for_load_state('load'); checks[label]['click_ok']=page.url==(root/path).as_uri() and page.locator('h1').is_visible(); page.go_back(wait_until='load')
        stacking=all((r['copy']['y']>=r['image']['bottom']-1) if w<=600 else (r['copy']['x']>=r['image']['right']-1 and abs(r['copy']['y']-r['image']['y'])<2) for r in data['rows'])
        inside=all(i['box']['x']>=-1 and i['box']['right']<=w+1 for i in data['images']) and all(a['box']['right']<=w+1 for a in data['links'])
        ok=data['scrollWidth']<=w and data['container']['w']<=600.1 and len(data['images'])==5 and all(i['loaded'] and i['alt'] for i in data['images']) and len(checks)==4 and all(v['exists'] and v['matches_register'] and v['has_heading'] and v['destination_rendered'] and (not direct or v['click_ok']) for v in checks.values()) and stacking and inside and [r['heading'] for r in data['rows']]==expected and not errors
        filename=f'evidence/chromium_{w}px.png'; page.screenshot(path=str(root/filename),full_page=True,animations='disabled')
        results.append(dict(width=w,version=browser.version,device='Linux desktop; emulated viewport; DPR 1',utc=datetime.now(timezone.utc).isoformat(),mode='direct file' if direct else 'in-memory preview',status='PASS' if ok else 'FAIL',evidence=filename,stacking=stacking,inside=inside,link_checks=checks,errors=errors,**data)); page.close()
    browser.close()
(root/'qa'/'browser_results.json').write_text(json.dumps(results,indent=2))
for r in results: print(r['width'],r['status'],'scroll',r['scrollWidth'],'container',r['container'],'heading',r['heading'],'footer',r['footer'])
