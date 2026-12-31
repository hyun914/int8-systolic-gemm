# 도착점(FF 입력 핀, 출력 포트)마다 가장 늦은 경로 하나를 csv로 뽑는다
set pf /OpenROAD-flow-scripts/flow/platforms/sky130hd
read_liberty $pf/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
read_db $::env(ODB)
read_sdc $::env(SDC)
source $pf/setRC.tcl
estimate_parasitics -placement
set f [open $::env(OUT) w]
puts $f "slack,start,end"
foreach p [find_timing_paths -path_delay max -endpoint_path_count 1 -group_path_count 200000] {
  puts $f "[get_property $p slack],[get_property [get_property $p startpoint] full_name],[get_property [get_property $p endpoint] full_name]"
}
close $f
puts "clock pins: [llength [all_registers -clock_pins]]"
report_worst_slack -max
report_tns
report_design_area
report_checks -path_delay max -format full_clock_expanded
exit
