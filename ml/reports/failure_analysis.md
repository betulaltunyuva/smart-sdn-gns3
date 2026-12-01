# FAILURE vs NORMAL analizi

## 1. Deney bazında temel istatistikler (FAILURE ve NORMAL)

| Deney | Sınıf | n | sum_rx ort | sum_rx min–maks | max_port_thr ort | link_down>0 satır |
|:--|:--|--:|--:|:--|--:|--:|
| failure_t3_retry1 | FAILURE | 5 | 0.0063 | 0.0017–0.0078 | 0.0018 | 0 |
| normal_t2 | NORMAL | 48 | 0.0026 | 0.0009–0.0050 | 0.0010 | 0 |
| normal_t3 | NORMAL | 70 | 0.0021 | 0.0010–0.0049 | 0.0008 | 0 |
| stage9_failure_t1 | FAILURE | 5 | 0.0295 | 0.0234–0.0311 | 0.0078 | 5 |
| stage9_normal_t1 | NORMAL | 71 | 0.0036 | 0.0010–0.0050 | 0.0015 | 0 |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 0.0060 | 0.0018–0.0076 | 0.0017 | 0 |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.0041 | 0.0040–0.0043 | 0.0019 | 0 |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.0042 | 0.0040–0.0044 | 0.0019 | 0 |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 0.0069 | 0.0018–0.0079 | 0.0019 | 0 |
| v3_normal_t1 | NORMAL | 33 | 0.0044 | 0.0018–0.0051 | 0.0019 | 0 |
| v3_normal_t2 | NORMAL | 58 | 0.0045 | 0.0014–0.0055 | 0.0019 | 0 |

## 2. Tek özellik AUC (FAILURE=1, birleştirilmiş; 0.5 = ayrım yok)

| Özellik | AUC |
|:--|--:|
| active_port_count | 0.500 |
| sum_rx_mbps | 0.788 |
| sum_tx_mbps | 0.868 |
| max_rx_mbps | 0.756 |
| max_tx_mbps | 0.740 |
| max_port_throughput_mbps | 0.744 |
| link_down_port_count | 0.569 |
| admin_down_port_count | 0.569 |

NORMAL deney ortalamaları (sum_rx): {'normal_t2': 0.0026, 'normal_t3': 0.0021, 'stage9_normal_t1': 0.0036, 'v3_normal_t1': 0.0044, 'v3_normal_t2': 0.0045}
FAILURE deney ortalamaları (sum_rx): {'failure_t3_retry1': 0.0063, 'stage9_failure_t1': 0.0295, 'v3_fail_manual_20261201_t1': 0.006, 'v3_fail_manual_20261201_t2': 0.0041, 'v3_fail_manual_20261201_t3': 0.0042, 'v3_fail_manual_20261201_t4': 0.0069}

## 3. İkili FAILURE/NORMAL, Leave-One-Group-Out (RF, balanced)

| Özellik kümesi | FAILURE deney recall (deney başına) | Ort. recall | NORMAL'den gelen yanlış FAILURE | Doğru FAILURE |
|:--|:--|--:|--:|--:|
| tüm temel özellikler | {'failure_t3_retry1': 0.8, 'stage9_failure_t1': 1.0, 'v3_f_t1': 1.0, 'v3_f_t2': 0.4, 'v3_f_t3': 0.67, 'v3_f_t4': 0.91} | 0.80 | 6 | 29 |
| yalnızca link_down/admin_down | {'failure_t3_retry1': 0.0, 'stage9_failure_t1': 1.0, 'v3_f_t1': 0.0, 'v3_f_t2': 0.0, 'v3_f_t3': 0.0, 'v3_f_t4': 0.0} | 0.17 | 0 | 5 |
| temel - port durumu özellikleri | {'failure_t3_retry1': 1.0, 'stage9_failure_t1': 1.0, 'v3_f_t1': 1.0, 'v3_f_t2': 0.4, 'v3_f_t3': 0.67, 'v3_f_t4': 0.91} | 0.83 | 7 | 30 |
| zamansal (nedensel) özellikler dahil | {'failure_t3_retry1': 1.0, 'stage9_failure_t1': 1.0, 'v3_f_t1': 1.0, 'v3_f_t2': 0.6, 'v3_f_t3': 0.17, 'v3_f_t4': 0.91} | 0.78 | 12 | 28 |

## 4. Yorum için doğrulanabilir olgular

- `link_down_port_count>0` olan FAILURE satırı: 5 / 36; hepsi tek deneyde (`stage9_failure_t1`).
- FAILURE satırlarında active_port_count>0: 0; NORMAL: 0.
- Dosya yalnızca ağ düzeyi toplamları içerir; controller olayları (LINK_DOWN, topoloji kenar sayısı) CSV'de yoktur.
