# Aşama 10 - model değerlendirme (base özellikleri)

Özellikler: `active_port_count, sum_rx_mbps, sum_tx_mbps, max_rx_mbps, max_tx_mbps, max_port_throughput_mbps, link_down_port_count, admin_down_port_count`  
Fold tohumu: 6 (42 geçerli mi: False); model tohumu 42  
Sürümler: {'python': '3.10.12', 'sklearn': '1.7.2', 'numpy': '2.2.6', 'pandas': '2.3.3'}

## 3 katlı StratifiedGroupKFold (ortalama ± std, katmanlar arası)

| Model | Accuracy | Balanced Acc | Macro F1 | FAILURE recall |
|:--|--:|--:|--:|--:|
| Dummy(most_frequent) | 0.638 ± 0.010 | 0.250 ± 0.000 | 0.195 ± 0.002 | 0.000 ± 0.000 |
| LogisticRegression | 0.825 ± 0.045 | 0.628 ± 0.093 | 0.608 ± 0.090 | 0.111 ± 0.157 |
| RandomForest | 0.670 ± 0.157 | 0.602 ± 0.024 | 0.557 ± 0.047 | 0.825 ± 0.090 |
| ExtraTrees | 0.810 ± 0.020 | 0.675 ± 0.034 | 0.628 ± 0.040 | 0.778 ± 0.166 |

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

Accuracy 0.812, Balanced Acc 0.587, Macro F1 0.593

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.886 | 1.000 | 0.940 | 280 |
| LOAD | 0.549 | 0.736 | 0.629 | 53 |
| CONGESTION | 0.756 | 0.472 | 0.581 | 72 |
| FAILURE | 0.556 | 0.139 | 0.222 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 280    0    0    0
   3   39   11    0
   2   32   34    4
  31    0    0    5
```

## LogisticRegression - Leave-One-Group-Out (yardımcı)

Accuracy 0.798, Balanced Acc 0.558, Macro F1 0.571

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.878 | 1.000 | 0.935 | 280 |
| LOAD | 0.508 | 0.623 | 0.559 | 53 |
| CONGESTION | 0.667 | 0.472 | 0.553 | 72 |
| FAILURE | 0.833 | 0.139 | 0.238 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 280    0    0    0
   2   33   17    1
   6   32   34    0
  31    0    0    5
```

### LogisticRegression - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 0.00 | {'LOAD': 11} |
| failure_t3_retry1 | FAILURE | 5 | 0.00 | {'NORMAL': 5} |
| normal_t2 | NORMAL | 48 | 1.00 | {'NORMAL': 48} |
| normal_t3 | NORMAL | 70 | 1.00 | {'NORMAL': 70} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'CONGESTION': 3} |
| s98_load_t4 | LOAD | 3 | 1.00 | {'LOAD': 3} |
| s98_load_t5 | LOAD | 11 | 1.00 | {'LOAD': 11} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.19 | {'LOAD': 11, 'CONGESTION': 4, 'FAILURE': 4, 'NORMAL': 2} |
| stage9_failure_t1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'CONGESTION': 7, 'NORMAL': 3} |
| stage9_normal_t1 | NORMAL | 71 | 1.00 | {'NORMAL': 71} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 0.00 | {'NORMAL': 4} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.00 | {'NORMAL': 5} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.00 | {'NORMAL': 6} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 0.00 | {'NORMAL': 11} |
| v3_load_t1 | LOAD | 16 | 0.94 | {'LOAD': 15, 'CONGESTION': 1} |
| v3_load_t3 | LOAD | 10 | 1.00 | {'LOAD': 10} |
| v3_normal_t1 | NORMAL | 33 | 1.00 | {'NORMAL': 33} |
| v3_normal_t2 | NORMAL | 58 | 1.00 | {'NORMAL': 58} |

## RandomForest - 3 katlı birleştirilmiş tahminler

Accuracy 0.639, Balanced Acc 0.577, Macro F1 0.568

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.958 | 0.736 | 0.832 | 280 |
| LOAD | 0.152 | 0.377 | 0.216 | 53 |
| CONGESTION | 0.456 | 0.361 | 0.403 | 72 |
| FAILURE | 0.811 | 0.833 | 0.822 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 206   72    0    2
   2   20   31    0
   1   40   26    5
   6    0    0   30
```

## RandomForest - Leave-One-Group-Out (yardımcı)

Accuracy 0.753, Balanced Acc 0.537, Macro F1 0.539

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.965 | 0.979 | 0.972 | 280 |
| LOAD | 0.184 | 0.170 | 0.176 | 53 |
| CONGESTION | 0.356 | 0.361 | 0.359 | 72 |
| FAILURE | 0.657 | 0.639 | 0.648 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 274    0    0    6
   2    9   42    0
   0   40   26    6
   8    0    5   23
```

### RandomForest - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 1.00 | {'CONGESTION': 11} |
| failure_t3_retry1 | FAILURE | 5 | 0.80 | {'FAILURE': 4, 'NORMAL': 1} |
| normal_t2 | NORMAL | 48 | 0.50 | {'LOAD': 24, 'NORMAL': 24} |
| normal_t3 | NORMAL | 70 | 0.31 | {'LOAD': 48, 'NORMAL': 22} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'CONGESTION': 3} |
| s98_load_t4 | LOAD | 3 | 0.67 | {'LOAD': 2, 'CONGESTION': 1} |
| s98_load_t5 | LOAD | 11 | 0.64 | {'LOAD': 7, 'CONGESTION': 4} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.71 | {'CONGESTION': 15, 'FAILURE': 5, 'NORMAL': 1} |
| stage9_failure_t1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'CONGESTION': 8, 'NORMAL': 2} |
| stage9_normal_t1 | NORMAL | 71 | 1.00 | {'NORMAL': 71} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 1.00 | {'FAILURE': 4} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.60 | {'FAILURE': 3, 'NORMAL': 2} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.67 | {'FAILURE': 4, 'NORMAL': 2} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 0.91 | {'FAILURE': 10, 'NORMAL': 1} |
| v3_load_t1 | LOAD | 16 | 0.06 | {'CONGESTION': 15, 'LOAD': 1} |
| v3_load_t3 | LOAD | 10 | 1.00 | {'LOAD': 10} |
| v3_normal_t1 | NORMAL | 33 | 1.00 | {'NORMAL': 33} |
| v3_normal_t2 | NORMAL | 58 | 0.97 | {'NORMAL': 56, 'FAILURE': 2} |

## ExtraTrees - 3 katlı birleştirilmiş tahminler

Accuracy 0.810, Balanced Acc 0.633, Macro F1 0.639

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.962 | 0.996 | 0.979 | 280 |
| LOAD | 0.310 | 0.245 | 0.274 | 53 |
| CONGESTION | 0.493 | 0.514 | 0.503 | 72 |
| FAILURE | 0.824 | 0.778 | 0.800 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 279    0    0    1
   2   13   38    0
   1   29   37    5
   8    0    0   28
```

## ExtraTrees - Leave-One-Group-Out (yardımcı)

Accuracy 0.778, Balanced Acc 0.557, Macro F1 0.567

| Sınıf | Precision | Recall | F1 | Destek |
|:--|--:|--:|--:|--:|
| NORMAL | 0.952 | 0.989 | 0.970 | 280 |
| LOAD | 0.237 | 0.170 | 0.198 | 53 |
| CONGESTION | 0.440 | 0.514 | 0.474 | 72 |
| FAILURE | 0.714 | 0.556 | 0.625 | 36 |

Karışıklık matrisi (satır=gerçek, sütun=tahmin; NORMAL, LOAD, CONGESTION, FAILURE):

```
 277    0    0    3
   2    9   42    0
   1   29   37    5
  11    0    5   20
```

### ExtraTrees - deney bazında (3 katlı) doğru oran

| Deney | Gerçek | n | Doğru oran | Tahminler |
|:--|:--|--:|--:|:--|
| congestion_t3 | CONGESTION | 11 | 1.00 | {'CONGESTION': 11} |
| failure_t3_retry1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| normal_t2 | NORMAL | 48 | 1.00 | {'NORMAL': 48} |
| normal_t3 | NORMAL | 70 | 1.00 | {'NORMAL': 70} |
| s98_load_t3_retry2 | LOAD | 3 | 0.00 | {'CONGESTION': 3} |
| s98_load_t4 | LOAD | 3 | 0.67 | {'LOAD': 2, 'CONGESTION': 1} |
| s98_load_t5 | LOAD | 11 | 0.00 | {'CONGESTION': 11} |
| stage9_congestion_t1 | CONGESTION | 21 | 0.71 | {'CONGESTION': 15, 'FAILURE': 5, 'NORMAL': 1} |
| stage9_failure_t1 | FAILURE | 5 | 1.00 | {'FAILURE': 5} |
| stage9_load_t2 | LOAD | 10 | 0.00 | {'CONGESTION': 8, 'NORMAL': 2} |
| stage9_normal_t1 | NORMAL | 71 | 1.00 | {'NORMAL': 71} |
| v3_cong_manual_20261201_t1 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_cong_manual_20261201_t2 | CONGESTION | 10 | 1.00 | {'CONGESTION': 10} |
| v3_cong_manual_20261201_t3 | CONGESTION | 10 | 0.10 | {'LOAD': 9, 'CONGESTION': 1} |
| v3_cong_manual_20261201_t4 | CONGESTION | 10 | 0.00 | {'LOAD': 10} |
| v3_fail_manual_20261201_t1 | FAILURE | 4 | 1.00 | {'FAILURE': 4} |
| v3_fail_manual_20261201_t2 | FAILURE | 5 | 0.20 | {'NORMAL': 4, 'FAILURE': 1} |
| v3_fail_manual_20261201_t3 | FAILURE | 6 | 0.33 | {'NORMAL': 4, 'FAILURE': 2} |
| v3_fail_manual_20261201_t4 | FAILURE | 11 | 1.00 | {'FAILURE': 11} |
| v3_load_t1 | LOAD | 16 | 0.06 | {'CONGESTION': 15, 'LOAD': 1} |
| v3_load_t3 | LOAD | 10 | 1.00 | {'LOAD': 10} |
| v3_normal_t1 | NORMAL | 33 | 1.00 | {'NORMAL': 33} |
| v3_normal_t2 | NORMAL | 58 | 0.98 | {'NORMAL': 57, 'FAILURE': 1} |
