# OVS ↔ DPID eşleştirmesi — ÇÖZÜLDÜ (27 Aralık 2026)

**Sonuç:** Eşleme gerçek ağdan salt okunur olarak doğrulandı: her OVS'nin `datapath_id` ve port numaraları okundu, GNS3 bağlantı listesi Controller'ın LLDP topolojisiyle karşılaştırıldı. Dört bağlantının dördü de port numarasına kadar aynıdır. Aşağıdaki "olası" eşleme doğru çıktı ve kesin olarak kullanılabilir.

| OVS | DPID |
|---|---|
| OpenvSwitch-1 | `0000a6e4b3448f46` |
| OpenvSwitch-2 | `0000ee18eefc3841` |
| OpenvSwitch-3 | `00002ee93494ae4b` |
| OpenvSwitch-4 | `0000c2e223c3c544` |

Kanıt: `deneyler/son_canli_dogrulama_20261227/kanit/ovs_dpid.json`. Aşağısı 8 Aralık tarihli özgün nottur.

---

## 8 Aralık 2026 notu (tarihsel)

**Durum: gerçek ağda doğrulanmadı.** Kayıt altyapısı (`utils/experiment_record.py topology`) düğümleri yalnızca DPID (son 4 hane) ile tanır; `OpenvSwitch-N` adı **operatör `--ovs-map` verirse** yazılır, aksi hâlde `ovs_name: "MISSING"` kalır. Hiçbir ad otomatik uydurulmaz.

## Neden çözülemedi
- Port CSV, olay günlüğü ve telemetri yalnız DPID taşır. `controller_start` çıktıları OVS adlarını **yönetim IP'leri** ile listeler; Controller günlüğü ise "Switch bağlandı: DPID=…" satırlarını **IP/ad olmadan** yazar. İkisini bağlayan kayıt yok.
- Kesin eşleştirme için gerçek ağda her OVS konteynerinde `ovs-vsctl get bridge <br> datapath_id` (veya GNS3'ten konteyner ↔ yönetim IP ↔ `ovs-vsctl get-controller`) okunmalı. Bu, ağa/GNS3'e dokunmayı gerektirdiğinden **yapılmadı**.

## Dosyalardan çıkarılabilen OLASI eşleme (çıkarım; kanıt değil)
| DPID (son 4) | Tam DPID | Çıkarılan ad | Dayanak |
|---|---|---|---|
| `8f46` | `0000a6e4b3448f46` | OpenvSwitch-1 | `deneyler/ASAMA_8_SONUC_RAPORU.md`: OVS-1 ↔ OVS-2 bağlantısı = `a6e4b3448f46:17 ↔ ee18eefc3841:4` |
| `3841` | `0000ee18eefc3841` | OpenvSwitch-2 | aynı kayıt + `v4_div_fail_ovs2_ovs4_t1` = `3841:6 ↔ c544:7` |
| `ae4b` | `00002ee93494ae4b` | OpenvSwitch-3 | `v4_div_fail_ovs3_ovs4_t1` = `c544:6 ↔ ae4b:7` |
| `c544` | `0000c2e223c3c544` | OpenvSwitch-4 | iki `ovs?_ovs4` deneyinin ortak ucu |

Bu çıkarım iki **metin** kaynağına (rapor ve deney adlarına) dayanır; deney adları operatörün sözlü adlandırmasıdır. Yanlış olması hâlinde yalnız **etiketlerin okunabilirliği** etkilenir (modeller DPID/OVS adını özellik olarak kullanmaz); veri etiketleri ve özellikler DPID/port bazlıdır.

## Sonuç ve etkisi
- Model eğitimi ve veri seti **bu eşlemeye bağlı değildir** (DPID adları özellik değildir).
- Dokümanlarda bağlantılar DPID ile (`A=8f46:4↔ae4b:6`, `B=ae4b:7↔c544:6`, `C=3841:4↔8f46:17`, `D=3841:6↔c544:7`) yazılır; OVS adı eşlemesi doğrulanana kadar "olası" olarak kullanılmalıdır.
- Yapılacak: bir sonraki gerçek oturumda yukarıdaki `datapath_id` okuması elle yapılıp `topology --ovs-map 8f46=… 3841=… ae4b=… c544=…` ile kaydedilmeli; sonuç buraya işlenmeli.
