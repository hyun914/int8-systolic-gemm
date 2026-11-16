"""Verify the gemm_core bank diagram's data, edge timing and responsive layout.

Requires Python Playwright and its Chromium browser. Uses the static local page.
"""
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


def jump(page, expression):
    page.evaluate("expression => {GemmLab.go(GemmLab.trace.frames.findIndex(f=>eval(expression)));window.scrollTo(0,0);}", expression)


def assert_diagram_matches_frame(page):
    panel = page.locator(".core-bank-panel")
    assert panel.count() == 1
    values = panel.locator(".bank-cell").evaluate_all("els=>els.map(e=>({...e.dataset,write:e.classList.contains('write'),read:e.classList.contains('read')}))")
    frame = page.evaluate("GemmLab.trace.frames[GemmLab.index]")
    config = page.evaluate("GemmLab.trace.config")
    assert len(values) == (config["rows"] + config["cols"]) * config["k"]
    for cell in values:
        side, lane, k = cell["side"], int(cell["lane"]), int(cell["k"])
        value = frame["banks" + side][lane][k]
        assert cell["value"] == ("" if value is None else str(value))
        rsp = frame["rsp"]
        write = rsp["fire"] and rsp["phase_b"] == (side == "B") and rsp["lane"] == lane and rsp["k"] <= k < rsp["k"] + rsp["cnt"]
        lane_signal = frame["lanes" + side][lane]
        read = lane_signal["inRange"] and lane_signal["addr"] == k
        assert cell["write"] == write
        assert cell["read"] == read
    outputs = panel.locator(".bank-output").evaluate_all("els=>els.map(e=>({...e.dataset}))")
    assert len(outputs) == config["rows"] + config["cols"]
    for output in outputs:
        signal = frame["lanes" + output["side"]][int(output["lane"])]
        assert output["valid"] == str(int(signal["valid"]))
        assert output["k"] == ("" if signal["readK"] is None else str(signal["readK"]))
        assert output["value"] == (str(signal["data"]) if signal["valid"] else "")
    assert panel.locator(".bank-cell.write").count() == (frame["rsp"]["cnt"] if frame["rsp"]["fire"] else 0)
    assert panel.locator(".bank-row.unused").count() == config["rows"] + config["cols"] - frame["rowsValid"] - frame["colsValid"]
    assert panel.locator(".bank-row.unused .bank-cell.read").count() == 0


def layout_problems(page):
    return page.evaluate("""() => {
      const issues=[];
      if(document.documentElement.scrollWidth>innerWidth+1)issues.push({type:'document-overflow',width:document.documentElement.scrollWidth,viewport:innerWidth});
      const panel=document.querySelector('.core-bank-panel');
      for(const el of panel.querySelectorAll('.bank-output,.bank-output-heading,.bank-mapping,.bank-activity,.panel-head,.bank-cell')){
        const b=el.getBoundingClientRect();
        if(el.scrollWidth>el.clientWidth+2)issues.push({type:'text-overflow',cls:el.className,text:el.innerText});
        const children=[...el.children].filter(ch=>ch.getBoundingClientRect().width>0);
        for(let i=0;i<children.length;i++)for(let j=i+1;j<children.length;j++){
          const a=children[i].getBoundingClientRect(),c=children[j].getBoundingClientRect();
          if(Math.min(a.right,c.right)-Math.max(a.left,c.left)>1 && Math.min(a.bottom,c.bottom)-Math.max(a.top,c.top)>1)
            issues.push({type:'child-overlap',cls:el.className,text:el.innerText});
        }
      }
      return issues;
    }""")


def main():
    problems, errors, checks = [], [], 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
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
                    for phase, expression in [
                        ("LOAD", "f.state==='LOAD'&&f.rsp.fire"),
                        ("COMPUTE", "f.state==='COMPUTE'&&f.t===1"),
                        ("STORE", "f.state==='STORE'"),
                    ]:
                        jump(page, expression)
                        assert_diagram_matches_frame(page)
                        found = layout_problems(page)
                        if found:
                            problems.append({"case": [width, preset, compact, phase], "issues": found})
                        checks += 1
        # The basic timeline makes read-request and current PE-input timing visible.
        set_view(page, False)
        page.select_option("#preset", "basic")
        page.set_viewport_size({"width": 1440, "height": 1000})
        for compact in [False, True]:
            set_view(page, compact)
            page.evaluate("GemmLab.go(3)")
            assert page.locator('.bank-cell.write[data-side="A"][data-lane="0"][data-k="0"]').get_attribute("data-value") == "1"
            assert page.locator(".bank-cell.write").count() == 1
            if not compact:
                page.locator("#simulation-view").screenshot(path=str(SHOTS / "core-bank-load1440.png"))
            page.evaluate("GemmLab.go(10)")
            assert page.locator('.bank-cell.write[data-side="B"][data-lane="1"][data-k="1"]').get_attribute("data-value") == "8"
            jump(page, "f.state==='COMPUTE'&&f.t===0")
            assert page.locator('.bank-cell.read[data-side="A"][data-lane="0"][data-k="0"]').count() == 1
            assert page.locator('.bank-output[data-valid="1"]').count() == 0
            jump(page, "f.state==='COMPUTE'&&f.t===1")
            for side, value in [("A", "1"), ("B", "5")]:
                assert page.locator(f'.bank-cell.read[data-side="{side}"][data-lane="0"][data-k="1"]').count() == 1
                output = page.locator(f'.bank-output[data-side="{side}"][data-lane="0"]')
                assert output.get_attribute("data-valid") == "1"
                assert output.get_attribute("data-k") == "0"
                assert output.get_attribute("data-value") == value
            name = "compact-core-bank-compute1440.png" if compact else "core-bank-compute1440.png"
            page.locator("#simulation-view").screenshot(path=str(SHOTS / name))
            if compact:
                page.set_viewport_size({"width": 390, "height": 1000})
                page.screenshot(path=str(SHOTS / "core-bank-mobile390.png"), full_page=True)
                page.set_viewport_size({"width": 1440, "height": 1000})
            jump(page, "f.state==='STORE'")
            assert page.locator(".bank-cell.write,.bank-cell.read").count() == 0
            before = page.locator(".bank-cell").evaluate_all("els=>els.map(e=>e.dataset.value)")
            page.evaluate("GemmLab.go(GemmLab.index+1)")
            assert page.locator(".bank-cell").evaluate_all("els=>els.map(e=>e.dataset.value)") == before
        # Wider memory beats must only mark the one valid tail byte.
        set_view(page, False)
        page.select_option("#preset", "partial")
        for compact in [False, True]:
            set_view(page, compact)
            jump(page, "f.rsp.fire&&f.rsp.cnt===1")
            assert page.locator(".bank-cell.write").count() == 1
            jump(page, "f.state==='COMPUTE'&&f.i0>0&&f.j0>0&&f.t===1")
            assert page.locator(".bank-row.unused").count() == 2
            assert page.locator(".bank-row.unused .bank-cell.read").count() == 0
            assert_diagram_matches_frame(page)
        browser.close()
    report = {"responsive_phase_cases": checks, "semantic_checks": "bank contents, current outputs, write/read masks, 1-cycle feed timing, tail bytes, unused lanes, STORE retention", "page_errors": errors, "problems": problems, "screenshots": "tests/screenshots"}
    (SITE / "tests" / "bank-qa-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert not errors
    assert not problems


if __name__ == "__main__":
    main()
