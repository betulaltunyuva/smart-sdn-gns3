# Aşama 10 - model değerlendirme (temporal özellikleri)

Özellikler: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count, sum_rx_mbps_delta, sum_rx_mbps_roll_mean3, sum_rx_mbps_roll_std3, sum_tx_mbps_delta, sum_tx_mbps_roll_mean3, sum_tx_mbps_roll_std3, max_port_throughput_mbps_delta, max_port_throughput_mbps_roll_mean3, max_port_throughput_mbps_roll_std3, sum_rx_drop_ratio`  
Fold tohumu: 6 (42 geçerli mi: False); model tohumu 42  
Sürümler: {'python': '3.10.12', 'sklearn': '1.7.2', 'numpy': '2.2.6', 'pandas': '2.3.3'}

## 3 katlı StratifiedGroupKFold (ortalama ± std, katmanlar arası)

| Model | Accuracy | Balanced Acc | Macro F1 | FAILURE recall |
|:--|--:|--:|--:|--:|
| Dummy(most_frequent) | 0.638 ± 0.010 | 0.250 ± 0.000 | 0.195 ± 0.002 | 0.000 ± 0.000 |
| LogisticRegression | 0.647 ± 0.028 | 0.558 ± 0.072 | 0.486 ± 0.068 | 0.399 ± 0.260 |
| RandomForest | 0.829 ± 0.012 | 0.730 ± 0.016 | 0.697 ± 0.025 | 0.759 ± 0.107 |
| ExtraTrees | 0.770 ± 0.148 | 0.722 ± 0.116 | 0.687 ± 0.147 | 0.900 ± 0.082 |

## Fold dağılımı

- fold 0: eğitim {'NORMAL': 222, 'CONGESTION': 62, 'LOAD': 42, 'FAILURE': 26}; test {'NORMAL': 58, 'LOAD': 11, 'FAILURE': 10, 'CONGESTION': 10}; test deneyleri ['failure_t3_retry1', 's98_load_t5', 'v3_cong_manual_20261201_t2', 'v3_fail_manual_20261201_t2', 'v3_normal_t2']; grup kesişimi []
- fold 1: eğitim {'NORMAL': 162, 'LOAD': 40, 'CONGESTION': 31, 'FAILURE': 21}; test {'NORMAL': 118, 'CONGESTION': 41, 'FAILURE': 15, 'LOAD': 13}; test deneyleri ['normal_t2', 'normal_t3', 's98_load_t3_retry2', 'stage9_congestion_t1', 'stage9_failure_t1', 'v3_cong_manual_20261201_t3', 'v3_cong_manual_20261201_t4', 'v3_fail_manual_20261201_t1', 'v3_fail_manual_20261201_t3', 'v3_load_t3']; grup kesişimi []
- fold 2: eğitim {'NORMAL': 176, 'CONGESTION': 51, 'FAILURE': 25, 'LOAD': 24}; test {'NORMAL': 104, 'LOAD': 29, 'CONGESTION': 21, 'FAILURE': 11}; test deneyleri ['congestion_t3', 's98_load_t4', 'stage9_load_t2', 'stage9_normal_t1', 'v3_cong_manual_20261201_t1', 'v3_fail_manual_20261201_t4', 'v3_load_t1', 'v3_normal_t1']; grup kesişimi []

## Dummy(most_frequent) - 3 katlı birleştirilmiş tahminler

Accuracy 0.635, Balanced Acc 0.250, Macro F1 0.194

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.635 | 1.000 | 0.777 | 280 |
| LOAD | 0.000 | 0.000 | 0.000 | 53 |
| CONGESTION | 0.000 | 0.000 | 0.000 | 72 |
| FAILURE | 0.000 | 0.000 | 0.000 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 280    0    0    0
  53    0    0    0
  72    0    0    0
  36    0    0    0
```

## Dummy(most_frequent) - Leave-One-Group-Out (yardımcı)

Accuracy 0.635, Balanced Acc 0.250, Macro F1 0.194

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.635 | 1.000 | 0.777 | 280 |
| LOAD | 0.000 | 0.000 | 0.000 | 53 |
| CONGESTION | 0.000 | 0.000 | 0.000 | 72 |
| FAILURE | 0.000 | 0.000 | 0.000 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 280    0    0    0
  53    0    0    0
  72    0    0    0
  36    0    0    0
```

### Dummy(most_frequent) - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 0.00 | {'NORMAL': 11} |
| failure_t3_retry1 | FAILURE | 5 | 0.00 | {'NORMAL': 5} |
| normal_t2 | NORMAL | 48 | 1.00 | {'NORMAL': 48} |
| normal_t3 | NORMAL | 70 | 1.00 | {'NORMAL': 70} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'NORMAL': 3} |
| s98_load_t4 | LOAD | 3 | 0.00 | {'NORMAL': 3} |
| s98_load_t5 | LOAD | 11 | 0.00 | {'NORMAL': 11} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.00 | {'NORMAL': 21} |
| stage9_failure_t1 | FAILURE | 5 | 0.00 | {'NORMAL': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'NORMAL': 10} |
| stage9_normal_t1 | NORMAL | 71 | 1.00 | {'NORMAL': 71} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 0.00 | {'NORMAL': 10} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 0.00 | {'NORMAL': 10} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.00 | {'NORMAL': 10} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 0.00 | {'NORMAL': 10} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 0.00 | {'NORMAL': 4} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.00 | {'NORMAL': 5} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.00 | {'NORMAL': 6} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 0.00 | {'NORMAL': 11} |
| v3_load_t1 | LOAD | 16 | 0.00 | {'NORMAL': 16} |
| v3_load_t3 | LOAD | 10 | 0.00 | {'NORMAL': 10} |
| v3_normal_t1 | NORMAL | 33 | 1.00 | {'NORMAL': 33} |
| v3_normal_t2 | NORMAL | 58 | 1.00 | {'NORMAL': 58} |

## LogisticRegression - 3 katlı birleştirilmiş tahminler

Accuracy 0.644, Balanced Acc 0.553, Macro F1 0.528

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.894 | 0.721 | 0.798 | 280 |
| LOAD | 0.473 | 0.491 | 0.481 | 53 |
| CONGESTION | 0.625 | 0.556 | 0.588 | 72 |
| FAILURE | 0.167 | 0.444 | 0.242 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 202    0    0   78
   1   26   24    2
   3   29   40    0
  20    0    0   16
```

## LogisticRegression - Leave-One-Group-Out (yardımcı)

Accuracy 0.660, Balanced Acc 0.531, Macro F1 0.516

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.892 | 0.768 | 0.825 | 280 |
| LOAD | 0.444 | 0.453 | 0.449 | 53 |
| CONGESTION | 0.600 | 0.542 | 0.569 | 72 |
| FAILURE | 0.160 | 0.361 | 0.222 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 215    0    0   65
   0   24   26    3
   3   30   39    0
  23    0    0   13
```

### LogisticRegression - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 0.00 | {'LOAD': 11} |
| failure_t3_retry1 | FAILURE | 5 | 0.20 | {'NORMAL': 4, 'FAILURE': 1} |
| normal_t2 | NORMAL | 48 | 0.73 | {'NORMAL': 35, 'FAILURE': 13} |
| normal_t3 | NORMAL | 70 | 0.54 | {'NORMAL': 38, 'FAILURE': 32} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'CONGESTION': 3} |
| s98_load_t4 | LOAD | 3 | 1.00 | {'LOAD': 3} |
| s98_load_t5 | LOAD | 11 | 0.00 | {'CONGESTION': 11} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.43 | {'CONGESTION': 9, 'LOAD': 9, 'NORMAL': 3} |
| stage9_failure_t1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'CONGESTION': 7, 'FAILURE': 2, 'NORMAL': 1} |
| stage9_normal_t1 | NORMAL | 71 | 0.77 | {'NORMAL': 55, 'FAILURE': 16} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.10 | {'LOAD': 9, 'CONGESTION': 1} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 0.75 | {'FAILURE': 3, 'NORMAL': 1} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.00 | {'NORMAL': 5} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.50 | {'FAILURE': 3, 'NORMAL': 3} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 0.36 | {'NORMAL': 7, 'FAILURE': 4} |
| v3_load_t1 | LOAD | 16 | 0.81 | {'LOAD': 13, 'CONGESTION': 3} |
| v3_load_t3 | LOAD | 10 | 1.00 | {'LOAD': 10} |
| v3_normal_t1 | NORMAL | 33 | 0.82 | {'NORMAL': 27, 'FAILURE': 6} |
| v3_normal_t2 | NORMAL | 58 | 0.81 | {'NORMAL': 47, 'FAILURE': 11} |

## RandomForest - 3 katlı birleştirilmiş tahminler

Accuracy 0.828, Balanced Acc 0.688, Macro F1 0.688

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.961 | 0.968 | 0.964 | 280 |
| LOAD | 0.457 | 0.396 | 0.424 | 53 |
| CONGESTION | 0.605 | 0.639 | 0.622 | 72 |
| FAILURE | 0.730 | 0.750 | 0.740 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 271    4    0    5
   2   21   30    0
   0   21   46    5
   9    0    0   27
```

## RandomForest - Leave-One-Group-Out (yardımcı)

Accuracy 0.805, Balanced Acc 0.634, Macro F1 0.631

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.961 | 0.964 | 0.963 | 280 |
| LOAD | 0.447 | 0.321 | 0.374 | 53 |
| CONGESTION | 0.541 | 0.639 | 0.586 | 72 |
| FAILURE | 0.595 | 0.611 | 0.603 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 270    1    0    9
   2   17   34    0
   0   20   46    6
   9    0    5   22
```

### RandomForest - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 1.00 | {'CONGESTION': 11} |
| failure_t3_retry1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| normal_t2 | NORMAL | 48 | 0.98 | {'NORMAL': 47, 'LOAD': 1} |
| normal_t3 | NORMAL | 70 | 0.94 | {'NORMAL': 66, 'LOAD': 3, 'FAILURE': 1} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'CONGESTION': 3} |
| s98_load_t4 | LOAD | 3 | 1.00 | {'LOAD': 3} |
| s98_load_t5 | LOAD | 11 | 0.36 | {'CONGESTION': 7, 'LOAD': 4} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.48 | {'CONGESTION': 10, 'LOAD': 6, 'FAILURE': 5} |
| stage9_failure_t1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'CONGESTION': 8, 'NORMAL': 2} |
| stage9_normal_t1 | NORMAL | 71 | 1.00 | {'NORMAL': 71} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 0.70 | {'CONGESTION': 7, 'LOAD': 3} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 0.90 | {'CONGESTION': 9, 'LOAD': 1} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 0.90 | {'CONGESTION': 9, 'LOAD': 1} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 1.00 | {'FAILURE': 4} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.40 | {'NORMAL': 3, 'FAILURE': 2} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.17 | {'NORMAL': 5, 'FAILURE': 1} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 0.91 | {'FAILURE': 10, 'NORMAL': 1} |
| v3_load_t1 | LOAD | 16 | 0.25 | {'CONGESTION': 12, 'LOAD': 4} |
| v3_load_t3 | LOAD | 10 | 1.00 | {'LOAD': 10} |
| v3_normal_t1 | NORMAL | 33 | 1.00 | {'NORMAL': 33} |
| v3_normal_t2 | NORMAL | 58 | 0.93 | {'NORMAL': 54, 'FAILURE': 4} |

## ExtraTrees - 3 katlı birleştirilmiş tahminler

Accuracy 0.730, Balanced Acc 0.643, Macro F1 0.634

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.975 | 0.846 | 0.906 | 280 |
| LOAD | 0.206 | 0.377 | 0.267 | 53 |
| CONGESTION | 0.516 | 0.458 | 0.485 | 72 |
| FAILURE | 0.865 | 0.889 | 0.877 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 237   43    0    0
   2   20   31    0
   0   34   33    5
   4    0    0   32
```

## ExtraTrees - Leave-One-Group-Out (yardımcı)

Accuracy 0.785, Balanced Acc 0.584, Macro F1 0.590

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.972 | 0.993 | 0.982 | 280 |
| LOAD | 0.227 | 0.189 | 0.206 | 53 |
| CONGESTION | 0.418 | 0.458 | 0.437 | 72 |
| FAILURE | 0.781 | 0.694 | 0.735 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 278    0    0    2
   2   10   41    0
   0   34   33    5
   6    0    5   25
```

### ExtraTrees - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 1.00 | {'CONGESTION': 11} |
| failure_t3_retry1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| normal_t2 | NORMAL | 48 | 0.69 | {'NORMAL': 33, 'LOAD': 15} |
| normal_t3 | NORMAL | 70 | 0.60 | {'NORMAL': 42, 'LOAD': 28} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'CONGESTION': 3} |
| s98_load_t4 | LOAD | 3 | 1.00 | {'LOAD': 3} |
| s98_load_t5 | LOAD | 11 | 0.64 | {'LOAD': 7, 'CONGESTION': 4} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.52 | {'CONGESTION': 11, 'LOAD': 5, 'FAILURE': 5} |
| stage9_failure_t1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'CONGESTION': 8, 'NORMAL': 2} |
| stage9_normal_t1 | NORMAL | 71 | 1.00 | {'NORMAL': 71} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.10 | {'LOAD': 9, 'CONGESTION': 1} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 1.00 | {'FAILURE': 4} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.80 | {'FAILURE': 4, 'NORMAL': 1} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.50 | {'FAILURE': 3, 'NORMAL': 3} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 1.00 | {'FAILURE': 11} |
| v3_load_t1 | LOAD | 16 | 0.00 | {'CONGESTION': 16} |
| v3_load_t3 | LOAD | 10 | 1.00 | {'LOAD': 10} |
| v3_normal_t1 | NORMAL | 33 | 1.00 | {'NORMAL': 33} |
| v3_normal_t2 | NORMAL | 58 | 1.00 | {'NORMAL': 58} |
