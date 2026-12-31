"""4x4, 1바이트 구성을 20 ns 클럭으로 배선까지 실행하고 slow, typical, fast corner에서 setup과 hold를 확인한다.
신호 전환 시간(slew)과 부하 용량(cap)이 라이브러리 한계를 넘는 핀도 함께 센다.

    python scripts/run_route.py            합성부터 배선까지 실행한 뒤 세 corner 확인
    python scripts/run_route.py --check    이미 있는 배선 결과로 세 corner만 다시 확인
    python scripts/run_route.py --violations    --check와 같고, 위반한 경로를 모두 출력

합성은 typical 라이브러리로 하고, floorplan부터 배선까지는 세 corner를 함께 보며 setup과 hold를 고친다.
배선과 추출은 OpenROAD-flow-scripts(openroad/orfs), slow와 fast 라이브러리는 hpretl/iic-osic-tools 이미지에서 가져온다.
셀은 corner마다 다른 라이브러리를 쓰고, 배선의 저항과 용량은 세 corner에 같은 값(한 조건)을 쓴다.
산출물은 build/route에 남는다.
"""
import argparse
import csv
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "route"
PERIOD_NS = 20.0
MARGIN_PCT = 10  # slew와 용량을 라이브러리 한계보다 이만큼 더 줄여 둔다 (배선 후 길어지는 배선 대비)
NAME = "gemm_core_4x4_w1"

ORFS = "openroad/orfs:latest"
PDK = "hpretl/iic-osic-tools:latest"
OPENROAD = "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad"
CORNERS = [("slow", "ss_100C_1v60"), ("typical", "tt_025C_1v80"), ("fast", "ff_n40C_1v95")]
STAGES = ["synth", "floorplan", "place", "cts", "route", "finish"]


def docker(image, cmd):
    full = ["docker", "run", "--rm", "-v", f"{ROOT}:/work", "-w", "/work", "--entrypoint", "bash", image, "-c", cmd]
    try:
        r = subprocess.run(full, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        sys.exit("docker를 찾을 수 없다")
    return r.returncode, r.stdout + r.stderr


def write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


def route():
    sdc = (ROOT / "syn" / "constraint.sdc").read_text(encoding="utf-8")
    sdc, n = re.subn(r"set clk_period [\d.]+", f"set clk_period {PERIOD_NS}", sdc)
    assert n == 1
    write(OUT / "constraint.sdc", sdc)
    make = ("make -C /OpenROAD-flow-scripts/flow DESIGN_CONFIG=/work/syn/config.mk WORK_HOME=/work/build/route/orfs "
            "SDC_FILE=/work/build/route/constraint.sdc ROWS=4 COLS=4 RD_BYTES=1")
    fetch_libs()
    lib = "/work/build/route/lib/sky130_fd_sc_hd__"
    env = f'export CORNERS="{" ".join(label for label, _ in CORNERS)}"; '
    env += "".join(f"export {label.upper()}_LIB_FILES={lib}{name}.lib; " for label, name in CORNERS)
    env += f"export SLEW_MARGIN={MARGIN_PCT} CAP_MARGIN={MARGIN_PCT}; "
    docker(ORFS, f"{make} clean_all")
    for stage in STAGES:
        print(f"{stage:<10}", end="", flush=True)
        t = time.time()
        code, log = docker(ORFS, f"{env}{make} {stage}")
        write(OUT / f"{stage}.log", log)
        print(f"{'완료' if code == 0 else '실패'}  {time.time() - t:.0f}초", flush=True)
        if code != 0:
            sys.exit(log[-3000:])


def fetch_libs():
    lib = OUT / "lib"
    lib.mkdir(exist_ok=True)
    names = [f"sky130_fd_sc_hd__{c}.lib" for _, c in CORNERS]
    if all((lib / n).exists() for n in names):
        return
    cmd = " && ".join(f'cp "$(find -L /foss/pdks/ciel/sky130 -name {n} | head -1)" /work/build/route/lib/' for n in names)
    code, log = docker(PDK, cmd)
    if code != 0:
        sys.exit(f"corner 라이브러리를 가져오지 못했다\n{log[-1000:]}")


def sta(corner):
    label, lib = corner
    res = f"/work/build/route/orfs/results/sky130hd/{NAME}/base"
    write(OUT / f"sta_{label}.tcl", f"""read_liberty /work/build/route/lib/sky130_fd_sc_hd__{lib}.lib
read_db {res}/6_final.odb
read_sdc {res}/6_final.sdc
set_propagated_clock [all_clocks]
read_spef {res}/6_final.spef
proc show {{kind delay paths}} {{
  if {{[llength $paths] == 0}} {{ puts "PATH $kind $delay none - -"; return }}
  set p [lindex $paths 0]
  puts "PATH $kind $delay [get_property $p slack] [get_property [get_property $p startpoint] full_name] [get_property [get_property $p endpoint] full_name]"
}}
set ck [all_registers -clock_pins]
set ins [delete_from_list [all_inputs] [get_ports clk]]
foreach d {{max min}} {{
  show reg2reg $d [find_timing_paths -from $ck -to [all_registers -data_pins] -path_delay $d]
  show reg2out $d [find_timing_paths -from $ck -to [all_outputs] -path_delay $d]
  show in2reg  $d [find_timing_paths -from $ins -to [all_registers -data_pins] -path_delay $d]
  foreach p [find_timing_paths -path_delay $d -slack_max 0 -endpoint_path_count 1 -group_path_count 10000] {{
    if {{[get_property $p slack] < 0}} {{
      puts "VIOL $d [get_property $p slack] [get_property [get_property $p startpoint] full_name] [get_property [get_property $p endpoint] full_name]"
    }}
  }}
}}
puts "LIMITS_BEGIN"
report_check_types -max_slew -max_capacitance -violators
puts "LIMITS_END"
report_clock_latency -clock clk
report_clock_skew
report_checks -path_delay max -format full_clock_expanded
report_checks -path_delay min -format full_clock_expanded
exit
""")
    code, log = docker(ORFS, f"{OPENROAD} -no_splash -exit /work/build/route/sta_{label}.tcl")
    write(OUT / f"sta_{label}.log", log)
    if code != 0:
        sys.exit(f"{label}: 타이밍 계산 실패\n{log[-2000:]}")
    paths = {(k, d): (s, a, b) for k, d, s, a, b in re.findall(r"^PATH (\S+) (\S+) (\S+) (\S+) (\S+)", log, re.M)}
    viol = [(d, float(s), a, b) for d, s, a, b in re.findall(r"^VIOL (\S+) (\S+) (\S+) (\S+)", log, re.M)]
    block = re.search(r"LIMITS_BEGIN(.*?)LIMITS_END", log, re.S).group(1)
    kind = None
    for line in block.splitlines():
        if line.startswith("max "):
            kind = {"slew": "slew", "capacitance": "cap"}[line.split()[1]]
        m = re.match(r"(\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)", line)
        if m:
            viol.append((kind, float(m[4]), m[1], f"limit {m[2]} actual {m[3]}"))
    return paths, viol


def check(show_violations):
    fetch_libs()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(sta, CORNERS))
    labels = [label for label, _ in CORNERS]
    kinds = [("reg2reg", "FF -> FF"), ("reg2out", "FF -> out"), ("in2reg", "in -> FF")]
    checks = [("max", "setup"), ("min", "hold")]

    print(f"\n4x4, 1-byte read, {PERIOD_NS:g} ns, after routing. slack in ns, negative = violation")
    for d, title in checks:
        print(f"\n{title:<12}" + "".join(f"{x:>10}" for x in labels))
        for k, name in kinds:
            cells = [paths[k, d][0] for paths, _ in results]
            print(f"  {name:<10}" + "".join(f"{'-':>10}" if c == "none" else f"{float(c):>+10.2f}" for c in cells))
        print(f"  {'violations':<10}" + "".join(f"{sum(v[0] == d for v in viol):>10}" for _, viol in results))

    print(f"\n{'limits':<12}" + "".join(f"{x:>10}" for x in labels))
    for d, name in [("slew", "max slew"), ("cap", "max cap")]:
        print(f"  {name:<10}" + "".join(f"{sum(v[0] == d for v in viol):>10}" for _, viol in results))

    print("\nworst path")
    for label, (paths, _) in zip(labels, results):
        for d, title in checks:
            s, a, b = min((v for (_, x), v in paths.items() if x == d and v[0] != "none"), key=lambda v: float(v[0]))
            print(f"  {label:<8} {title:<6} {float(s):>+7.2f}  {a} -> {b}")

    reports = list((OUT / "orfs").rglob("5_route_drc.rpt"))
    if reports:
        text = reports[0].read_text(encoding="utf-8", errors="replace")
        print(f"\nDRC violations: {text.count('violation type')}")
    else:
        print("\nDRC violations: no report")

    rows = [(label, title, f"{s:.4f}", a, b) for label, (_, viol) in zip(labels, results)
            for d, title in checks + [("slew", "slew"), ("cap", "cap")] for x, s, a, b in sorted(viol, key=lambda v: v[1]) if x == d]
    with open(OUT / "violations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["corner", "check", "slack", "start or pin", "end or limit"])
        w.writerows(rows)
    limits = sum(r[1] in ("slew", "cap") for r in rows)
    print(f"timing violations: {len(rows) - limits}, slew/cap violations: {limits} (build/route/violations.csv)")
    if show_violations:
        for label, title, s, a, b in rows:
            print(f"  {label:<8} {title:<6} {float(s):>+8.3f}  {a} -> {b}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="배선은 다시 하지 않고 세 corner만 확인")
    ap.add_argument("--violations", action="store_true", help="--check와 같고, 위반한 경로를 모두 출력")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not (args.check or args.violations):
        route()
    elif not list((OUT / "orfs").rglob("6_final.odb")):
        sys.exit("배선 결과가 없다. 먼저 python scripts/run_route.py 를 실행한다")
    check(args.violations)


if __name__ == "__main__":
    main()
