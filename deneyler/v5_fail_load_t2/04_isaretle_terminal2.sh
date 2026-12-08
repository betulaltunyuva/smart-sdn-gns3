#!/usr/bin/env bash
# TERMİNAL-2: Suspend/Resume işaretleri. Kimlik oturum dosyasından OTOMATİK okunur (değişken tanımlamanız gerekmez).
# ENTER'a bastığınız ANDA damgalanır; hiçbir zaman sonradan üretilmez. GNS3'e DOKUNMAZ (Suspend/Resume'i siz yaparsınız).
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
$PY terminal2
