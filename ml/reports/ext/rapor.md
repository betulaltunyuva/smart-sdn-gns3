# Aşama 10.4 - yeni özelliklerle yeniden değerlendirme

Aynı fold'lar (StratifiedGroupKFold, fold tohumu 6), aynı yöntem; her hücre 5 model tohumunun ortalaması ± std. LOGO = Leave-One-Group-Out (23 deney). `ext_confounded` yalnızca tanı amaçlıdır (oturum artefaktı sayaç içerir) ve model adayı değildir.

| Özellik seti | Model | Bal.Acc (3-fold) | Macro F1 | FAILURE recall | FAILURE precision | LOGO Bal.Acc | LOGO Macro F1 | LOGO FAILURE recall | LOAD→CONG | CONG→LOAD |
|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| base | RandomForest | 0.601 ± 0.008 | 0.557 ± 0.005 | 0.810 ± 0.029 | 0.802 ± 0.017 | 0.545 ± 0.016 | 0.548 ± 0.017 | 0.639 ± 0.000 | 31 | 39 |
| base | ExtraTrees | 0.672 ± 0.006 | 0.624 ± 0.005 | 0.764 ± 0.023 | 0.810 ± 0.013 | 0.558 ± 0.001 | 0.569 ± 0.002 | 0.556 ± 0.000 | 37 | 29 |
| temporal | RandomForest | 0.717 ± 0.010 | 0.673 ± 0.018 | 0.759 ± 0.000 | 0.694 ± 0.035 | 0.628 ± 0.004 | 0.623 ± 0.006 | 0.611 ± 0.000 | 31 | 20 |
| temporal | ExtraTrees | 0.713 ± 0.006 | 0.677 ± 0.008 | 0.900 ± 0.000 | 0.851 ± 0.018 | 0.597 ± 0.017 | 0.601 ± 0.013 | 0.744 ± 0.069 | 31 | 34 |
| ext | RandomForest | 0.865 ± 0.010 | 0.827 ± 0.011 | 0.867 ± 0.011 | 0.818 ± 0.002 | 0.867 ± 0.009 | 0.870 ± 0.007 | 0.722 ± 0.035 | 0 | 18 |
| ext | ExtraTrees | 0.837 ± 0.003 | 0.795 ± 0.004 | 0.929 ± 0.013 | 0.781 ± 0.016 | 0.796 ± 0.011 | 0.796 ± 0.013 | 0.761 ± 0.014 | 11 | 18 |
| ext_temporal | RandomForest | 0.885 ± 0.004 | 0.860 ± 0.007 | 0.767 ± 0.011 | 0.725 ± 0.009 | 0.817 ± 0.018 | 0.821 ± 0.017 | 0.633 ± 0.011 | 1 | 9 |
| ext_temporal | ExtraTrees | 0.795 ± 0.011 | 0.766 ± 0.009 | 0.922 ± 0.000 | 0.864 ± 0.017 | 0.764 ± 0.006 | 0.767 ± 0.008 | 0.772 ± 0.011 | 14 | 27 |
| ext_confounded | RandomForest | 0.946 ± 0.005 | 0.908 ± 0.005 | 0.996 ± 0.009 | 0.886 ± 0.011 | 0.878 ± 0.014 | 0.875 ± 0.013 | 0.844 ± 0.014 | 2 | 7 |
| ext_confounded | ExtraTrees | 0.874 ± 0.003 | 0.824 ± 0.003 | 1.000 ± 0.000 | 0.914 ± 0.011 | 0.783 ± 0.010 | 0.786 ± 0.010 | 0.889 ± 0.025 | 11 | 14 |

## Özellik listeleri

- **base**: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count`
- **temporal**: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count, sum_rx_mbps_delta, sum_rx_mbps_roll_mean3, sum_rx_mbps_roll_std3, sum_tx_mbps_delta, sum_tx_mbps_roll_mean3, sum_tx_mbps_roll_std3, max_port_throughput_mbps_delta, max_port_throughput_mbps_roll_mean3, max_port_throughput_mbps_roll_std3, sum_rx_drop_ratio`
- **ext**: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count, sum_pps, max_pps, sum_rx_pps, sum_tx_pps, mean_pkt_bytes`
- **ext_temporal**: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count, sum_rx_mbps_delta, sum_rx_mbps_roll_mean3, sum_rx_mbps_roll_std3, sum_tx_mbps_delta, sum_tx_mbps_roll_mean3, sum_tx_mbps_roll_std3, max_port_throughput_mbps_delta, max_port_throughput_mbps_roll_mean3, max_port_throughput_mbps_roll_std3, sum_rx_drop_ratio, sum_pps, max_pps, sum_rx_pps, sum_tx_pps, mean_pkt_bytes, sum_pps_delta, sum_pps_roll_mean3, sum_pps_roll_std3`
- **ext_confounded**: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count, sum_rx_mbps_delta, sum_rx_mbps_roll_mean3, sum_rx_mbps_roll_std3, sum_tx_mbps_delta, sum_tx_mbps_roll_mean3, sum_tx_mbps_roll_std3, max_port_throughput_mbps_delta, max_port_throughput_mbps_roll_mean3, max_port_throughput_mbps_roll_std3, sum_rx_drop_ratio, sum_pps, max_pps, sum_rx_pps, sum_tx_pps, mean_pkt_bytes, sum_pps_delta, sum_pps_roll_mean3, sum_pps_roll_std3, idle_tx_dropped_delta_sum`

## Deney bazında doğru oran (3 katlı, model tohumları ortalaması)

### RandomForest / temporal

| Sınıf | Deney | Doğru oran |
|:--|:--|--:|
| CONGESTION | congestion_t3 | 1.00 |
| CONGESTION | stage9_congestion_t1 | 0.50 |
| CONGESTION | v3_cong_manual_20261201_t1 | 0.68 |
| CONGESTION | v3_cong_manual_20261201_t2 | 0.92 |
| CONGESTION | v3_cong_manual_20261201_t3 | 0.00 |
| CONGESTION | v3_cong_manual_20261201_t4 | 0.96 |
| FAILURE | failure_t3_retry1 | 1.00 |
| FAILURE | stage9_failure_t1 | 1.00 |
| FAILURE | v3_fail_manual_20261201_t1 | 1.00 |
| FAILURE | v3_fail_manual_20261201_t2 | 0.40 |
| FAILURE | v3_fail_manual_20261201_t3 | 0.17 |
| FAILURE | v3_fail_manual_20261201_t4 | 0.91 |
| LOAD | s98_load_t3_retry2 | 0.00 |
| LOAD | s98_load_t4 | 1.00 |
| LOAD | s98_load_t5 | 0.22 |
| LOAD | stage9_load_t2 | 0.00 |
| LOAD | v3_load_t1 | 0.26 |
| LOAD | v3_load_t3 | 1.00 |
| NORMAL | normal_t2 | 0.96 |
| NORMAL | normal_t3 | 0.93 |
| NORMAL | stage9_normal_t1 | 1.00 |
| NORMAL | v3_normal_t1 | 0.98 |
| NORMAL | v3_normal_t2 | 0.90 |

### RandomForest / ext

| Sınıf | Deney | Doğru oran |
|:--|:--|--:|
| CONGESTION | congestion_t3 | 1.00 |
| CONGESTION | stage9_congestion_t1 | 0.71 |
| CONGESTION | v3_cong_manual_20261201_t1 | 1.00 |
| CONGESTION | v3_cong_manual_20261201_t2 | 1.00 |
| CONGESTION | v3_cong_manual_20261201_t3 | 0.02 |
| CONGESTION | v3_cong_manual_20261201_t4 | 0.20 |
| FAILURE | failure_t3_retry1 | 1.00 |
| FAILURE | stage9_failure_t1 | 1.00 |
| FAILURE | v3_fail_manual_20261201_t1 | 1.00 |
| FAILURE | v3_fail_manual_20261201_t2 | 0.60 |
| FAILURE | v3_fail_manual_20261201_t3 | 0.73 |
| FAILURE | v3_fail_manual_20261201_t4 | 0.91 |
| LOAD | s98_load_t3_retry2 | 1.00 |
| LOAD | s98_load_t4 | 1.00 |
| LOAD | s98_load_t5 | 1.00 |
| LOAD | stage9_load_t2 | 0.76 |
| LOAD | v3_load_t1 | 1.00 |
| LOAD | v3_load_t3 | 1.00 |
| NORMAL | normal_t2 | 0.57 |
| NORMAL | normal_t3 | 0.41 |
| NORMAL | stage9_normal_t1 | 1.00 |
| NORMAL | v3_normal_t1 | 1.00 |
| NORMAL | v3_normal_t2 | 0.97 |

### RandomForest / ext_temporal

| Sınıf | Deney | Doğru oran |
|:--|:--|--:|
| CONGESTION | congestion_t3 | 1.00 |
| CONGESTION | stage9_congestion_t1 | 0.71 |
| CONGESTION | v3_cong_manual_20261201_t1 | 1.00 |
| CONGESTION | v3_cong_manual_20261201_t2 | 1.00 |
| CONGESTION | v3_cong_manual_20261201_t3 | 0.10 |
| CONGESTION | v3_cong_manual_20261201_t4 | 1.00 |
| FAILURE | failure_t3_retry1 | 1.00 |
| FAILURE | stage9_failure_t1 | 1.00 |
| FAILURE | v3_fail_manual_20261201_t1 | 1.00 |
| FAILURE | v3_fail_manual_20261201_t2 | 0.40 |
| FAILURE | v3_fail_manual_20261201_t3 | 0.23 |
| FAILURE | v3_fail_manual_20261201_t4 | 0.91 |
| LOAD | s98_load_t3_retry2 | 1.00 |
| LOAD | s98_load_t4 | 1.00 |
| LOAD | s98_load_t5 | 1.00 |
| LOAD | stage9_load_t2 | 0.62 |
| LOAD | v3_load_t1 | 1.00 |
| LOAD | v3_load_t3 | 1.00 |
| NORMAL | normal_t2 | 0.85 |
| NORMAL | normal_t3 | 0.90 |
| NORMAL | stage9_normal_t1 | 1.00 |
| NORMAL | v3_normal_t1 | 0.99 |
| NORMAL | v3_normal_t2 | 0.93 |

