"""Browser interaction and responsive layout checks (existing Playwright install)."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[1]
SHOTS = SITE / 'tests' / 'screenshots'
SHOTS.mkdir(exist_ok=True)


def main():
    problems, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000}, accept_downloads=True)
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto((SITE / 'dist' / 'index.html').as_uri())
        page.wait_for_function('window.GemmLab && GemmLab.trace')
        checks = 0
        for width in [1440, 1024, 390, 320]:
            page.set_viewport_size({'width': width, 'height': 1000})
            for preset in ['basic', 'array4', 'partial', 'stall', 'signed']:
                page.select_option('#preset', preset)
                for mode in ['core', 'edge', 'load']:
                    page.locator(f'[data-mode="{mode}"]').click()
                    page.evaluate("""() => {
                        let ix=GemmLab.trace.frames.findIndex(f=>GemmLab.mode==='load'?f.rsp.fire:f.pes.some(p=>p.mac));
                        GemmLab.go(Math.max(0,ix));window.scrollTo(0,0);
                    }""")
                    assert page.evaluate('GemmLab.mode') == mode
                    assert page.locator('#simulation-view').inner_text().strip()
                    assert page.locator('#lessons details').count() >= 3
                    overflow = page.evaluate("""() => ({vw:innerWidth, width:document.documentElement.scrollWidth,
                        offenders:[...document.querySelectorAll('body *')].filter(e=>{
                          let b=e.getBoundingClientRect(); if(b.width===0||b.right<=innerWidth+1)return false;
                          let par=e.parentElement;while(par&&par!==document.body){let st=getComputedStyle(par);if(['auto','scroll','hidden'].includes(st.overflowX))return false;par=par.parentElement;}return true;
                        }).slice(0,12).map(e=>({tag:e.tagName,cls:e.className,text:e.innerText?.slice(0,60),right:e.getBoundingClientRect().right}))})""")
                    if overflow['width'] > width + 1:
                        problems.append({'case': [width, preset, mode], 'overflow': overflow})
                    # Text in key adjacent flex/status labels must stay inside its card.
                    clipping = page.evaluate("""() => [...document.querySelectorAll('.status-item,.pe-head,.seq-values>div,.panel-head,.flow-step')].filter(e=>{
                        const box=e.getBoundingClientRect();return [...e.children].some(ch=>{const b=ch.getBoundingClientRect();return b.right>box.right+2||b.left<box.left-2;});
                    }).map(e=>({cls:e.className,text:e.innerText.slice(0,100)}))""")
                    if clipping:
                        problems.append({'case':[width,preset,mode], 'card_clipping':clipping})
                    if preset == 'basic' and mode in ['core', 'edge'] and width in [1440,390]:
                        page.screenshot(path=str(SHOTS / f'{mode}-{width}.png'), full_page=True)
                    checks += 1
                    page.locator('#focus-toggle').click()
                    assert page.locator('body').evaluate("e=>e.classList.contains('compact-view')")
                    assert page.locator('#focus-toggle').inner_text() == '설명까지 보기'
                    assert not page.locator('.lesson-section').is_visible()
                    assert not page.locator('.config-panel').is_visible()
                    assert page.locator('.compact-grid').is_visible()
                    compact_overflow = page.evaluate('({width:document.documentElement.scrollWidth, viewport:innerWidth})')
                    if compact_overflow['width'] > width+1:
                        problems.append({'case':[width,preset,mode,'compact'],'overflow':compact_overflow})
                    compact_clipping=page.evaluate("""() => [...document.querySelectorAll('.status-item,.pe-head,.seq-values>div,.panel-head')].filter(e=>{
                      const box=e.getBoundingClientRect();if(!box.width)return false;return [...e.children].some(ch=>{const b=ch.getBoundingClientRect();return b.right>box.right+2||b.left<box.left-2;});
                    }).map(e=>({cls:e.className,text:e.innerText.slice(0,100)}))""")
                    if compact_clipping:problems.append({'case':[width,preset,mode,'compact'],'clipping':compact_clipping})
                    compact_text=page.locator('#simulation-view').inner_text()
                    if '??' in compact_text or '\ufffd' in compact_text:
                        problems.append({'case':[width,preset,mode,'compact'],'encoding':'Replacement or ?? in UI text'})
                    if preset=='basic' and width==1440 and mode in ['core','edge']:
                        page.screenshot(path=str(SHOTS/f'compact-{mode}-{width}.png'),full_page=True)
                    page.locator('#focus-toggle').click()
                    assert page.locator('.lesson-section').is_visible()
                    assert page.locator('.config-panel').is_visible()
                    assert page.locator('#focus-toggle').inner_text() == '한눈에 보기'
                    checks+=1
        page.set_viewport_size({'width':1440,'height':1000})
        page.select_option('#preset','basic')
        page.locator('[data-mode="core"]').click()
        page.locator('#reset').click()
        assert page.evaluate('GemmLab.index') == 0
        page.locator('#next').click(); assert page.evaluate('GemmLab.index') == 1
        page.locator('#prev').click(); assert page.evaluate('GemmLab.index') == 0
        page.locator('#scrubber').fill('10');assert page.evaluate('GemmLab.index') == 10
        page.locator('#end').click();assert page.evaluate('GemmLab.index===GemmLab.trace.frames.length-1')
        page.locator('#play').click();page.wait_for_timeout(600);page.locator('#play').click()
        assert page.evaluate('GemmLab.index') > 0
        page.locator('[data-state="COMPUTE"]').click();assert page.evaluate('GemmLab.trace.frames[GemmLab.index].state') == 'COMPUTE'
        page.locator('#timeline button').first.click();assert page.evaluate('GemmLab.index') == 0
        page.locator('#cycle-table tbody tr').nth(2).click();assert page.evaluate('GemmLab.index') == 2
        page.locator('#help-toggle').click();assert page.locator('#help-box').is_visible()
        page.locator('#config-toggle').click();assert page.locator('#config-body').is_visible()
        page.locator('#input-a').fill('bad json');page.locator('#config-form button[type="submit"]').click();assert 'JSON' in page.locator('#config-error').inner_text()
        page.locator('#input-a').fill('[[128,2],[3,4]]');page.locator('#config-form button[type="submit"]').click();assert 'INT8' in page.locator('#config-error').inner_text()
        page.locator('#input-a').fill('[[1,-2],[3,4]]');page.locator('#input-b').fill('[[5,6],[7,8]]');page.locator('#config-form button[type="submit"]').click()
        assert page.evaluate('GemmLab.trace.result[0][0]') == -9
        page.select_option('#source-select','PE.v');assert 'product_ext' in page.locator('#source-code').inner_text()
        page.locator('#lessons details').nth(1).locator('summary').click();assert page.locator('#lessons details').nth(1).get_attribute('open') is not None
        for kind in ['json','csv']:
            with page.expect_download() as download:
                page.locator('#download-'+kind).click()
            d=download.value
            assert d.suggested_filename.endswith('.'+kind)
            text=Path(d.path()).read_text(encoding='utf-8-sig')
            if kind=='json':assert json.loads(text)['stats']['correct']
            else:assert 'cycle' in text and 'wr_data' in text
        # INT8 extrema exercise six-digit accumulators, beyond the tiny presets.
        page.set_viewport_size({'width':390,'height':1000})
        page.evaluate("""() => {GemmLab.setMode('core');GemmLab.load({rows:4,cols:4,m:4,n:4,k:16,width:8,latency:1,stall:0,
          A:Array.from({length:4},()=>Array(16).fill(127)),B:Array.from({length:16},()=>Array(4).fill(127))});
          GemmLab.go(GemmLab.trace.frames.findLastIndex(f=>f.state==='COMPUTE'));} """)
        clipping=page.locator('.pe-acc,.pe-operands').evaluate_all("els=>els.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>({cls:e.className,text:e.innerText,width:e.clientWidth,scrollWidth:e.scrollWidth}))")
        if clipping:problems.append({'case':'INT8 max, K16, 390px','text_clipping':clipping})
        page.locator('#focus-toggle').click()
        clipping=page.locator('.pe-acc,.pe-operands').evaluate_all("els=>els.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>({cls:e.className,text:e.innerText,width:e.clientWidth,scrollWidth:e.scrollWidth}))")
        if clipping:problems.append({'case':'INT8 max, K16, 390px compact','text_clipping':clipping})
        page.goto((SITE/'dist'/'guide.html').as_uri())
        assert 'edge_feeder' in page.locator('body').inner_text()
        if page.evaluate('document.documentElement.scrollWidth>innerWidth+1'):
            problems.append({'case':'guide390','overflow':True})
        browser.close()
    report={'responsive_cases':checks,'page_errors':errors,'problems':problems,'screenshots':'tests/screenshots'}
    (SITE/'tests'/'browser-qa-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    assert not errors
    assert not problems


if __name__=='__main__':main()
