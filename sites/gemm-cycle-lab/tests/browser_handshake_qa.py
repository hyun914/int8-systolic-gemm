"""Verify visible request, response and store payloads in both core views."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


SITE = Path(__file__).resolve().parents[1]
SHOTS = SITE / "tests" / "screenshots"
SHOTS.mkdir(exist_ok=True)


def set_view(page, compact):
    current = page.locator("body").evaluate("e=>e.classList.contains('compact-view')")
    if current != compact:
        page.locator("#focus-toggle").click()


def jump(page, condition):
    index = page.evaluate("condition=>GemmLab.trace.frames.findIndex(f=>eval(condition))", condition)
    assert index >= 0, condition
    page.evaluate("i=>{GemmLab.go(i);window.scrollTo(0,0)}", index)


def assert_payloads(page):
    frame = page.evaluate("GemmLab.trace.frames[GemmLab.index]")
    table = page.locator(".memory-transfers .handshake-table")
    assert table.count() == 1
    for channel, field in [("req", "req"), ("rsp", "rsp"), ("store", "store")]:
        row = table.locator(f'[data-channel="{channel}"]')
        signal = frame[field]
        assert row.get_attribute("data-valid") == str(int(signal["valid"]))
        assert row.get_attribute("data-fire") == str(int(signal["fire"]))
        if channel == "req":
            if signal["valid"]:
                assert row.locator(".transfer-address").inner_text() == "@" + str(signal["addr"])
            else:
                assert row.locator(".transfer-address").count() == 0
                assert row.locator(".transfer-idle").inner_text()
        elif channel == "rsp":
            if signal["valid"]:
                payload = row.locator(".transfer-byte").evaluate_all("els=>els.map(e=>({...e.dataset,masked:e.classList.contains('masked'),text:e.innerText}))")
                assert len(payload) == len(signal["data"])
                for byte, value in enumerate(signal["data"]):
                    assert payload[byte]["byte"] == str(byte)
                    assert payload[byte]["value"] == str(value)
                    assert payload[byte]["text"] == str(value)
                    assert payload[byte]["masked"] == (byte >= signal["cnt"])
                target = row.locator(".transfer-destination").inner_text()
                assert ("B" if signal["phase_b"] else "A") + "[" + str(signal["lane"]) + "]" in target
                assert "k" + str(signal["k"]) in target
            else:
                assert row.locator(".transfer-byte").count() == 0
                assert row.locator(".transfer-idle").inner_text()
        else:
            if signal["valid"]:
                assert row.locator(".transfer-address").inner_text() == "@" + str(signal["addr"])
                assert str(signal["data"]) in row.locator(".transfer-store-data").inner_text()
            else:
                assert row.locator(".transfer-store-data").count() == 0
                assert row.locator(".transfer-idle").inner_text()
    if frame["state"] == "COMPUTE":
        note = page.locator(".transfer-state-note").inner_text()
        assert "COMPUTE" in note and "bank" in note and "PE" in note


def layout_problems(page):
    return page.evaluate("""() => {
      const issues=[], root=document.querySelector('.memory-transfers');
      if(document.documentElement.scrollWidth>innerWidth+1)issues.push({type:'document-overflow'});
      for(const el of [root,...root.querySelectorAll('table,th,td,.transfer-data,.transfer-address,.transfer-store-data,.transfer-destination,.transfer-wait')]){
        const b=el.getBoundingClientRect();
        if(el.scrollWidth>el.clientWidth+2)issues.push({type:'payload-overflow',cls:el.className,tag:el.tagName,text:el.innerText,client:el.clientWidth,scroll:el.scrollWidth});
        if(el.tagName==='TD'||el.tagName==='TH'){
          const tbl=root.querySelector('table').getBoundingClientRect();
          if(b.right>tbl.right+1||b.left<tbl.left-1)issues.push({type:'cell-outside-table',text:el.innerText});
        }
      }
      for(const row of root.querySelectorAll('tr')){
        const cells=[...row.children].map(e=>e.getBoundingClientRect());
        for(let i=1;i<cells.length;i++)if(cells[i].left<cells[i-1].right-1)issues.push({type:'cell-overlap'});
      }
      return issues;
    }""")


def assert_zero_and_wide(page):
    for case in ["zero", "wide"]:
        set_view(page, False)
        config = {"rows":1,"cols":1,"m":1,"n":1,"k":1,"width":1,"latency":1,"stall":0,"A":[[0]],"B":[[0]]} if case == "zero" else {
            "rows":2,"cols":2,"m":2,"n":2,"k":9,"width":8,"latency":2,"stall":0,
            "A":[[0,-128,127,0,1,-1,2,-2,3],[3,-2,2,-1,1,0,127,-128,0]],
            "B":[[i-4,4-i] for i in range(9)]}
        page.evaluate("c=>GemmLab.load(c)", config)
        for width in [1440,320]:
            page.set_viewport_size({"width":width,"height":1000})
            for compact in [False,True]:
                set_view(page,compact)
                jump(page,"f.rsp.valid&&!f.rsp.phase_b")
                assert_payloads(page)
                assert not layout_problems(page)
                if case == "zero":
                    assert page.locator(".transfer-byte").inner_text() == "0"
                    jump(page,"f.store.valid")
                    assert "0" in page.locator(".transfer-store-data").inner_text()
                else:
                    assert page.locator(".transfer-byte").count() == 8
                    jump(page,"f.rsp.valid&&f.rsp.cnt===1")
                    assert_payloads(page)
                    assert page.locator(".transfer-byte.masked").count() == 7
                    assert not layout_problems(page)


def main():
    problems, errors, checks = [], [], 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((SITE / "dist" / "index.html").as_uri())
        page.wait_for_function("window.GemmLab && GemmLab.trace")
        for width in [1440, 1024, 390, 320]:
            page.set_viewport_size({"width": width, "height": 1000})
            for preset in ["basic", "array4", "partial", "stall", "signed"]:
                set_view(page, False)
                page.select_option("#preset", preset)
                page.locator('[data-mode="core"]').click()
                for compact in [False, True]:
                    set_view(page, compact)
                    for phase, condition in [("LOAD", "f.state==='LOAD'&&f.rsp.fire"), ("COMPUTE", "f.state==='COMPUTE'"), ("STORE", "f.state==='STORE'")]:
                        jump(page, condition)
                        assert_payloads(page)
                        issues = layout_problems(page)
                        if issues:
                            problems.append({"case": [width, preset, compact, phase], "issues": issues})
                        checks += 1
        page.set_viewport_size({"width": 1440, "height": 1000})
        set_view(page, False)
        page.select_option("#preset", "basic")
        page.locator('[data-mode="core"]').click()
        for compact in [False, True]:
            set_view(page, compact)
            page.evaluate("GemmLab.go(2)")
            assert page.locator('[data-channel="req"] .transfer-address').inner_text() == "@100"
            page.evaluate("GemmLab.go(3)")
            assert page.locator('[data-channel="req"] .transfer-address').inner_text() == "@101"
            assert page.locator('[data-channel="rsp"] .transfer-byte').inner_text() == "1"
            assert "A[0][k0]" in page.locator(".transfer-destination").inner_text()
            suffix = "compact" if compact else "normal"
            page.locator(".memory-transfers").screenshot(path=str(SHOTS / f"handshake-load-{suffix}-1440.png"))
            page.evaluate("GemmLab.go(17)")
            assert page.locator('[data-channel="store"] .transfer-address').inner_text() == "@16384"
            assert "19" in page.locator(".transfer-store-data").inner_text()
            page.locator(".memory-transfers").screenshot(path=str(SHOTS / f"handshake-store-{suffix}-1440.png"))
        # Backpressure must preserve visible payload even when fire=0.
        set_view(page, False)
        page.evaluate("GemmLab.load({rows:2,cols:2,m:2,n:2,k:3,width:1,latency:3,stall:70})")
        for compact in [False, True]:
            set_view(page, compact)
            for channel in ["req", "store"]:
                jump(page, "f." + channel + ".valid&&!f." + channel + ".ready")
                assert_payloads(page)
                assert page.locator(f'[data-channel="{channel}"] .transfer-wait').count() == 1
                assert page.locator(f'[data-channel="{channel}"]').get_attribute("data-fire") == "0"
        # Signed values and numerical zero are payload, not a missing-value marker.
        for matrix_a, matrix_b, expected in [([[0]], [[-128]], 0), ([[-128]], [[127]], -16256)]:
            set_view(page, False)
            page.evaluate("c=>GemmLab.load(c)", {"rows":1,"cols":1,"m":1,"n":1,"k":1,"width":1,"latency":1,"stall":0,"A":matrix_a,"B":matrix_b})
            for compact in [False, True]:
                set_view(page, compact)
                jump(page, "f.rsp.valid&&f.rsp.phase_b")
                assert_payloads(page)
                assert page.locator(".transfer-byte").inner_text() == str(matrix_b[0][0])
                jump(page, "f.store.valid")
                assert_payloads(page)
                assert str(expected) in page.locator(".transfer-store-data").inner_text()
        # Show all bytes returned by a wide beat; only cnt bytes are meaningful.
        set_view(page, False)
        page.select_option("#preset", "partial")
        for compact in [False, True]:
            set_view(page, compact)
            jump(page, "f.rsp.valid&&f.rsp.cnt===1")
            assert_payloads(page)
            assert page.locator(".transfer-byte").count() == 4
            assert page.locator(".transfer-byte:not(.masked)").count() == 1
            assert page.locator(".transfer-byte.masked").count() == 3
            page.set_viewport_size({"width": 390, "height": 1000})
            assert not layout_problems(page)
            page.locator(".memory-transfers").screenshot(path=str(SHOTS / f"handshake-tail-{'compact' if compact else 'normal'}-390.png"))
            page.set_viewport_size({"width": 1440, "height": 1000})
        assert_zero_and_wide(page)
        browser.close()
    report={"responsive_phase_cases":checks,"semantic_checks":"request addresses, response bytes and destinations, stored INT32 data, backpressure, signed/zero payloads, masked tail bytes, COMPUTE inactivity","page_errors":errors,"problems":problems,"screenshots":"tests/screenshots"}
    (SITE / "tests" / "handshake-qa-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    assert not errors
    assert not problems


if __name__ == "__main__":
    main()
