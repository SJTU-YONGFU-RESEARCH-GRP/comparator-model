* Behavioral comparator (ngspice) — mirrors veriloga/configurable_comparator.va
Bv_diff v_diff 0 V={
+  (PORT_STYLE==0)
+    ? (V(vip)-V(vin)-OFFSET_V-THRESHOLD_OFFSET_V)
+    : (V(vip)-VREF_V-OFFSET_V-THRESHOLD_OFFSET_V)
+ }
Bv_diff_eff v_diff_eff 0 V={
+  V(v_diff) - ((V(v_out_logic)>0.5) ? 1 : -1)*HYSTERESIS_V/2
+ }
Bv_out_logic v_out_logic 0 V={
+  (MODE==0)
+    ? ((V(v_diff_eff)>0) ? 1 : 0)
+    : ((V(v_diff_eff)>0) ? 1 : 0)
+ }
Rout v_out_logic v_out_mid R_OUT_OHM
Cload v_out_mid 0 C_LOAD_F
Bv_out v_out 0 V={ (V(v_out_mid)>0.5*(VOH_V+VOL_V)) ? VOH_V : VOL_V }
Vclk clk 0 PULSE(0 1 0 100p 100p {0.5/FS} {1/FS})
