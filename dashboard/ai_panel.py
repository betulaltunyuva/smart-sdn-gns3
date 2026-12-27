"""
Smart SDN (GNS3) - Dashboard: AI Agent (CatBoost v4, SHADOW) paneli.

Yalnızca gözlem: veriyi ai_reader üzerinden salt okunur alır. Hem Detaylı
Panel (render_detail) hem Sunum Modu (render_compact) için kullanılır.
Not: UNKNOWN yanlış tahmin değildir; güven skoru modelin olasılık çıktısıdır,
doğruluk değildir (canlı doğruluk için etiketli gerçek veri gerekir).
"""
import html
from datetime import datetime

import plotly.graph_objects as go
import streamlit as st

import ai_reader as ar

LABEL_COLOR = {"NORMAL": "#34d399", "LOAD": "#60a5fa",
               "CONGESTION": "#fbbf24", "FAILURE": "#f87171",
               "UNKNOWN": "#64748b"}
LABEL_TEXT = {"NORMAL": "Ağ normal", "LOAD": "Yük artışı",
              "CONGESTION": "Tıkanıklık", "FAILURE": "Arıza (link/port)",
              "UNKNOWN": "Belirsiz (karar verilmedi)"}
MUTED, TEXT, CARD, BORDER = "#8b9bb8", "#e2e8f0", "#111a2e", "#1f2b46"

CSS = """
<style>
.ai-card { background:#111a2e; border:1px solid #1f2b46; border-radius:14px;
           padding:14px 18px; border-left:4px solid var(--c,#64748b); }
.ai-card .t { color:#8b9bb8; font-size:.72rem; font-weight:600;
              letter-spacing:.08em; text-transform:uppercase; }
.ai-big { font-size:2.2rem; font-weight:800; line-height:1.15;
          color:var(--c,#e2e8f0); }
.ai-sub { color:#8b9bb8; font-size:.8rem; }
.ai-grid { display:grid; gap:12px;
           grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); }
.ai-tag { display:inline-block; padding:2px 10px; border-radius:999px;
          font-size:.7rem; font-weight:700; border:1px solid currentColor;
          margin-right:6px; }
.ai-tag.shadow { color:#a78bfa; } .ai-tag.live { color:#34d399; }
.ai-tag.arch { color:#fbbf24; } .ai-tag.none { color:#f87171; }
.ai-banner { border-radius:10px; padding:8px 12px; font-size:.82rem;
             margin:8px 0; border:1px solid rgba(167,139,250,.4);
             background:rgba(167,139,250,.08); color:#cbd5e1; }
.ai-banner.warn { border-color:rgba(251,191,36,.45);
                  background:rgba(251,191,36,.08); }
.ai-banner.err { border-color:rgba(248,113,113,.45);
                 background:rgba(248,113,113,.08); }
.ai-meta { color:#8b9bb8; font-size:.78rem; margin-top:4px; }
.ai-meta b { color:#e2e8f0; font-weight:600; }
.ai-dist { display:flex; gap:6px; flex-wrap:wrap; margin-top:6px; }
.ai-dist span { font-size:.74rem; padding:1px 8px; border-radius:8px;
                background:#0b1120; border:1px solid #1f2b46; }
</style>
"""


def esc(v):
    return html.escape("" if v is None else str(v))


def _section(title):
    st.markdown('<div class="section">%s</div>' % esc(title),
                unsafe_allow_html=True)


def _clock(ts):
    return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M:%S")


def _age(sec):
    if sec is None:
        return "-"
    sec = int(sec)
    if sec < 60:
        return "%d sn" % sec
    if sec < 3600:
        return "%d dk" % (sec // 60)
    if sec < 86400:
        return "%d sa %d dk" % (sec // 3600, sec % 3600 // 60)
    return "%d gün %d sa" % (sec // 86400, sec % 86400 // 3600)


def _pct(v):
    return "-" if v is None else "%%%.1f" % (v * 100)


@st.cache_data(ttl=2, show_spinner=False)
def _load():
    recs, err, bad, mtime = ar.load_predictions()
    return recs, err, bad, mtime


@st.cache_data(ttl=60, show_spinner=False)
def _model():
    return ar.model_info()


def _mode_tag(recs):
    modes = {r["mode"] for r in recs if r["mode"]}
    # Kayıtlar mod belirtmiyorsa SHADOW iddia edilmez ama agent tasarımı
    # gereği yalnızca-tahmin olduğu belirtilir.
    mode = (next(iter(modes)) if len(modes) == 1 else "shadow").upper()
    return '<span class="ai-tag shadow">%s · yalnızca tahmin</span>' % esc(mode)


def _fresh_tag(fresh):
    return {"LIVE": '<span class="ai-tag live">CANLI</span>',
            "ARCHIVE": '<span class="ai-tag arch">ARŞİV · canlı değil</span>',
            "NONE": '<span class="ai-tag none">VERİ YOK</span>'}[fresh]


def _banners(recs, err, bad, fresh, age):
    out = ['<div class="ai-banner"><b>SHADOW modu:</b> AI Agent yalnızca '
           'tahmin üretir ve kaydeder; Routing, Recovery ve Controller '
           'kararlarını <b>etkilemez</b>. Güven skoru modelin olasılık '
           'çıktısıdır, doğruluk değildir.</div>']
    if err:
        out.append('<div class="ai-banner err">%s<br>AI Agent\'ı ayrı süreçte '
                   'başlatın: <code>ai_service/run_ai_agent.py --model-kind '
                   'catboost_v4</code></div>' % esc(err))
    elif not recs:
        out.append('<div class="ai-banner err">Tahmin dosyası boş ya da '
                   'geçerli kayıt içermiyor: henüz tahmin yok.</div>')
    elif fresh == "ARCHIVE":
        out.append('<div class="ai-banner warn"><b>Arşiv verisi:</b> son '
                   'kayıt %s önce (%s). AI Agent şu an tahmin yazmıyor; '
                   'aşağıdakiler <b>canlı tahmin değildir</b>, geçmiş bir '
                   'çalışmanın kayıtlarıdır.</div>'
                   % (esc(_age(age)), esc(_clock(recs[-1]["t"]))))
    if bad:
        out.append('<div class="ai-banner warn">%d geçersiz/okunamayan '
                   'satır atlandı.</div>' % bad)
    return "".join(out)


def _last_card(rec, fresh, age, compact=False):
    if rec is None:
        return ('<div class="ai-card"><div class="t">Son tahmin</div>'
                '<div class="ai-big">Veri yok</div>'
                '<div class="ai-sub">Gösterilecek tahmin kaydı yok.</div>'
                '</div>')
    col = LABEL_COLOR[rec["label"]]
    if rec["kind"] == "low_confidence":
        note = ("Model eğilimi: %s (%s) · eşiğin altında, karar verilmedi"
                % (rec["model_label"] or "-", _pct(rec["confidence"])))
    elif rec["kind"] == "unavailable":
        note = "Yetersiz geçmiş/veri penceresi · model çalıştırılmadı"
    else:
        note = "Güven (olasılık): %s" % _pct(rec["confidence"])
    stale = "" if fresh == "LIVE" else \
        ' <span class="ai-tag arch">ARŞİV</span>'
    return (
        '<div class="ai-card" style="--c:%s"><div class="t">Son tahmin%s'
        '</div><div class="ai-big">%s</div><div class="ai-sub">%s</div>'
        '<div class="ai-meta">%s</div><div class="ai-meta">%s · %s önce'
        '</div></div>' % (col, stale, esc(rec["label"]),
                          esc(LABEL_TEXT[rec["label"]]), esc(note),
                          esc(_clock(rec["t"])), esc(_age(age))))


def _conf_card(rec):
    if rec is None or rec["confidence"] is None:
        val, sub = "—", ("Güven skoru yok (model çalışmadı)"
                         if rec else "Veri yok")
        col = "#64748b"
    else:
        val, col = _pct(rec["confidence"]), LABEL_COLOR.get(
            rec["model_label"] or rec["label"], "#64748b")
        sub = "En yüksek sınıf olasılığı (%s)" % (rec["model_label"] or "-")
    return ('<div class="ai-card" style="--c:%s"><div class="t">Tahmin güven '
            'skoru</div><div class="ai-big">%s</div><div class="ai-sub">%s'
            '</div><div class="ai-meta">Model doğruluğu değildir</div></div>'
            % (col, esc(val), esc(sub)))


def _model_card(info, recs):
    if not info["available"]:
        body = '<div class="ai-sub">Model meta dosyası okunamadı.</div>'
    else:
        body = ('<div class="ai-meta"><b>%s</b> · %s sınıf · %s özellik</div>'
                '<div class="ai-meta">Eğitim: %s satır / %s grup · UNKNOWN '
                'eşiği: <b>%s</b></div>'
                '<div class="ai-meta">Çevrimdışı LOGO doğrulama: BA %s · '
                'macro-F1 %s <i>(canlı doğruluk değil)</i></div>'
                '<div class="ai-meta">Model SHA-256: %s…</div>'
                % ("CatBoost v4", len(info["classes"] or []) or "-",
                   info["n_features"] or "-", info["n_train"] or "-",
                   info["n_groups"] or "-", esc(info["threshold"]),
                   _pct(info["offline_ba"]), _pct(info["offline_f1"]),
                   esc(info["sha"] or "-")))
    return ('<div class="ai-card" style="--c:#a78bfa"><div class="t">Model'
            '</div><div class="ai-big" style="font-size:1.4rem">CatBoost '
            'v4</div>%s<div style="margin-top:6px">%s</div></div>'
            % (body, _mode_tag(recs)))


def _dist_html(summary):
    chips = "".join('<span style="color:%s">%s: <b>%d</b></span>'
                    % (LABEL_COLOR[l], l, summary["counts"][l])
                    for l in ar.LABELS)
    return '<div class="ai-dist">%s</div>' % chips


def timeline_figure(recs, height=300):
    fig = go.Figure()
    order = ar.LABELS
    if recs:
        xs = [datetime.fromtimestamp(r["t"]) for r in recs]
        fig.add_trace(go.Scatter(
            x=xs, y=[r["label"] for r in recs], mode="lines",
            line=dict(color="#334155", width=1, shape="hv"),
            hoverinfo="skip", showlegend=False))
        for lab in order:
            sel = [r for r in recs if r["label"] == lab]
            if not sel:
                continue
            fig.add_trace(go.Scatter(
                x=[datetime.fromtimestamp(r["t"]) for r in sel],
                y=[lab] * len(sel), mode="markers", name=lab,
                marker=dict(color=LABEL_COLOR[lab], size=8,
                            symbol="diamond-open" if lab == "UNKNOWN"
                            else "circle"),
                customdata=[[_pct(r["confidence"]), r["model_label"] or "-",
                             r["kind"]] for r in sel],
                hovertemplate="%{x|%H:%M:%S}<br>" + lab +
                "<br>güven %{customdata[0]} · eğilim %{customdata[1]}"
                "<extra></extra>"))
        conf = [(datetime.fromtimestamp(r["t"]), r["confidence"])
                for r in recs]
        fig.add_trace(go.Scatter(
            x=[c[0] for c in conf], y=[c[1] for c in conf], yaxis="y2",
            mode="lines", name="güven", connectgaps=False,
            line=dict(color="#22d3ee", width=1.2), opacity=.55,
            hovertemplate="güven %{y:.2f}<extra></extra>"))
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT, size=11),
        legend=dict(orientation="h", y=1.12, x=0),
        xaxis=dict(gridcolor=BORDER, showline=False),
        yaxis=dict(categoryorder="array", categoryarray=order[::-1],
                   gridcolor=BORDER, title=None),
        yaxis2=dict(overlaying="y", side="right", range=[0, 1.05],
                    showgrid=False, tickformat=".0%", color="#22d3ee",
                    title=None))
    return fig


def _history_rows(recs, n):
    rows = []
    for r in reversed(recs[-n:]):
        if r["kind"] == "low_confidence":
            note = "Düşük güven (eşik altı)"
        elif r["kind"] == "unavailable":
            note = "Veri yetersiz: %s" % (r["reason"] or "-")
        else:
            note = "Karar verildi"
        rows.append({"Zaman": _clock(r["t"]), "Durum": r["label"],
                     "Model eğilimi": r["model_label"] or "-",
                     "Güven": _pct(r["confidence"]), "Not": note,
                     "Kural onayı (FAILURE)": "evet" if r["rule_failure"]
                     else "hayır"})
    return rows


def _gather():
    recs, err, bad, _ = _load()
    fresh, age = ar.freshness(recs)
    return recs, err, bad, fresh, age


def render_detail():
    """Detaylı Panel bölümü."""
    recs, err, bad, fresh, age = _gather()
    info = _model()
    st.markdown('<div class="section">AI Agent · CatBoost v4 %s%s</div>'
                % (_mode_tag(recs), _fresh_tag(fresh)),
                unsafe_allow_html=True)
    st.markdown(_banners(recs, err, bad, fresh, age), unsafe_allow_html=True)
    last = recs[-1] if recs else None
    st.markdown('<div class="ai-grid">%s%s%s</div>' % (
        _last_card(last, fresh, age), _conf_card(last),
        _model_card(info, recs)), unsafe_allow_html=True)
    if not recs:
        return
    summ = ar.summarize(recs)
    st.markdown('<div class="ai-meta">Son <b>%d</b> pencere (%s – %s) · '
                'karar verilmedi: <b>%d</b> (düşük güven %d, veri yetersiz '
                '%d)</div>%s' % (
                    summ["total"], esc(_clock(recs[0]["t"])),
                    esc(_clock(recs[-1]["t"])),
                    summ["counts"]["UNKNOWN"], summ["low_conf"],
                    summ["unavailable"], _dist_html(summ)),
                unsafe_allow_html=True)
    st.plotly_chart(timeline_figure(recs), width="stretch",
                    key="ai_timeline", config={"displayModeBar": False})
    st.caption("Noktalar pencere başına tahmin edilen durumdur; boş elmas = "
               "UNKNOWN (karar verilmedi, hata değil). Cyan çizgi = güven "
               "skoru (sağ eksen); veri yetersizken çizgi kesilir.%s"
               % ("" if fresh == "LIVE" else " Grafik ARŞİV verisidir."))
    with st.expander("Tahmin geçmişi (son 40 pencere)", expanded=True):
        import pandas as pd
        st.dataframe(pd.DataFrame(_history_rows(recs, 40)),
                     width="stretch", hide_index=True)


def render_compact():
    """Sunum Modu bölümü (sade)."""
    recs, err, bad, fresh, age = _gather()
    st.markdown('<div class="section">AI Agent · CatBoost v4 %s%s</div>'
                % (_mode_tag(recs), _fresh_tag(fresh)),
                unsafe_allow_html=True)
    last = recs[-1] if recs else None
    c1, c2 = st.columns([1, 2], gap="medium")
    with c1:
        st.markdown(_last_card(last, fresh, age) +
                    '<div style="height:8px"></div>' + _conf_card(last),
                    unsafe_allow_html=True)
    with c2:
        st.plotly_chart(timeline_figure(recs[-120:], height=250),
                        width="stretch", key="pm_ai_timeline",
                        config={"displayModeBar": False})
    st.markdown(_banners(recs, err, bad, fresh, age)
                if (err or not recs or fresh != "LIVE" or bad) else
                '<div class="ai-banner"><b>SHADOW modu:</b> yalnızca tahmin; '
                'Routing/Recovery kararlarını etkilemez.</div>',
                unsafe_allow_html=True)
