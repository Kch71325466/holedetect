(() => {
  "use strict";

  const root = document.getElementById("dailyStatsView");
  if (!root) return;

  const byId = (id) => document.getElementById(id);

  // Toolbar controls
  const dateSubtitle = byId("dailyDateSubtitle");
  const prevDayBtn = byId("dailyPrevDayBtn");
  const nextDayBtn = byId("dailyNextDayBtn");
  const dateInput = byId("dailyDateInput");
  const todayBtn = byId("dailyTodayBtn");
  const quickDatesEl = byId("dailyQuickDates");
  const syncPill = byId("dailySyncPill");
  const syncText = byId("dailySyncText");
  const refreshBtn = byId("dailyRefreshBtn");
  const exportBtn = byId("dailyExportBtn");
  const popoutBtn = byId("dailyPopoutBtn");
  const backConsoleBtn = byId("dailyBackConsoleBtn");
  const fullscreenBtn = byId("dailyFullscreenBtn");

  // Empty state controls
  const emptyCard = byId("dailyEmptyCard");
  const emptyTitle = byId("dailyEmptyTitle");
  const emptyDesc = byId("dailyEmptyDesc");
  const emptyJumpLatestBtn = byId("dailyEmptyJumpLatestBtn");
  const emptyGoInspectionBtn = byId("dailyEmptyGoInspectionBtn");

  // Hero scoreboard controls
  const heroBand = byId("dailyHeroBand");
  const gaugeCard = byId("dailyGaugeCard");
  const gaugeArc = byId("dailyGaugeArc");
  const gaugeValue = byId("dailyGaugeValue");
  const heroTitle = byId("dailyHeroTitle");
  const heroSub = byId("dailyHeroSub");
  const deltaRow = byId("dailyDeltaRow");
  const streakBox = byId("dailyStreakBox");

  const kpiTotal = byId("dailyKpiTotal");
  const kpiTotalNote = byId("dailyKpiTotalNote");
  const kpiPass = byId("dailyKpiPass");
  const kpiPassNote = byId("dailyKpiPassNote");
  const kpiNonPass = byId("dailyKpiNonPass");
  const kpiNonPassNote = byId("dailyKpiNonPassNote");
  const kpiSpeed = byId("dailyKpiSpeed");
  const kpiSpeedNote = byId("dailyKpiSpeedNote");

  const compBar = byId("dailyCompBar");
  const compLegend = byId("dailyCompLegend");
  const heroFootLeft = byId("dailyHeroFootLeft");
  const heroFootRight = byId("dailyHeroFootRight");

  // Analytics & breakdown controls
  const analyticsBand = byId("dailyAnalyticsBand");
  const hourlyScopeBtns = root.querySelectorAll("[data-hourly-scope]");
  const hourlyMeta = byId("dailyHourlyMeta");
  const hourlyChartStage = byId("dailyHourlyChartStage");
  const hourlyTooltip = byId("dailyHourlyTooltip");
  const issuesMeta = byId("dailyIssuesMeta");
  const issuesBody = byId("dailyIssuesBody");

  const breakdownBand = byId("dailyBreakdownBand");
  const templatesCard = byId("dailyTemplatesCard");
  const templatesMeta = byId("dailyTemplatesMeta");
  const templatesBody = byId("dailyTemplatesBody");
  const trendMeta = byId("dailyTrendMeta");
  const trendBars = byId("dailyTrendBars");

  const ledgerCard = byId("dailyLedgerCard");
  const ledgerFilterBtns = root.querySelectorAll("[data-ledger-filter]");
  const ledgerBody = byId("dailyLedgerBody");

  const STATUS_META = {
    pass: { label: "通过", pill: "pass", color: "#5be8a3" },
    fail: { label: "不通过", pill: "fail", color: "#ff6b78" },
    mismatch: { label: "未匹配", pill: "mismatch", color: "#9b92ff" },
    review: { label: "待复核", pill: "review", color: "#efc36c" },
    error: { label: "失败", pill: "error", color: "#d46d79" },
  };
  const CATEGORY_LABELS = {
    hole: "孔洞缺陷",
    surface: "表面异常",
    mismatch: "混料/模板",
    review: "人工复核",
    error: "系统异常",
  };
  const DEFECT_LABELS = {
    missing: "漏孔",
    extra: "多孔",
    shifted: "孔位偏移",
    size: "面积异常",
    shape: "形状异常",
    slug_retained: "孔片未脱落",
    white_paint: "白漆字",
    cut_mark: "切割痕迹",
  };

  const params = new URLSearchParams(window.location.search);
  const isStandalone = params.get("standalone") === "1";
  let selectedDate = /^\d{4}-\d{2}-\d{2}$/.test(params.get("date") || "") ? params.get("date") : "";
  let statsData = null;
  let hourlyScope = "active"; // "active" | "all"
  let ledgerFilter = "anomalies"; // "anomalies" | "all"
  let fetchController = null;
  let loading = false;
  let lastRefreshStamp = "";

  const GAUGE_RADIUS = 78;
  const GAUGE_CIRCUMFERENCE = 2 * Math.PI * GAUGE_RADIUS;
  const GAUGE_ARC_RATIO = 0.75; // 270 degree open instrument arc
  const GAUGE_ARC_LENGTH = GAUGE_CIRCUMFERENCE * GAUGE_ARC_RATIO;
  const AUTO_REFRESH_MS = 5000;

  if (isStandalone) {
    document.querySelector(".app-shell")?.classList.add("standalone-daily");
    if (popoutBtn) popoutBtn.hidden = true;
    if (backConsoleBtn) backConsoleBtn.hidden = false;
    if (emptyGoInspectionBtn) emptyGoInspectionBtn.hidden = true;
    document.title = "每日良品率统计看板 · 方圆钢管视觉检测";
  }

  function notifyToast(title, message, type = "success") {
    window.consoleBus?.showToast?.(title, message, type);
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function shiftDate(dateStr, deltaDays) {
    const parts = String(dateStr || "").split("-").map(Number);
    if (parts.length !== 3 || parts.some(Number.isNaN)) return "";
    const dt = new Date(parts[0], parts[1] - 1, parts[2] + deltaDays);
    const pad = (v) => String(v).padStart(2, "0");
    return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`;
  }

  function formatWeekday(dateStr) {
    const parts = String(dateStr || "").split("-").map(Number);
    if (parts.length !== 3 || parts.some(Number.isNaN)) return "";
    const names = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
    return names[new Date(parts[0], parts[1] - 1, parts[2]).getDay()] || "";
  }

  function shortTime(iso) {
    if (!iso) return "—";
    const s = String(iso).replace("T", " ").replace(/\.\d+$/, "");
    return s.length >= 19 ? s.slice(11, 19) : s;
  }

  function shortHm(iso) {
    if (!iso) return "—";
    const s = String(iso).replace("T", " ");
    return s.length >= 16 ? s.slice(11, 16) : s;
  }

  function yieldTier(rate) {
    if (rate == null) return "none";
    if (rate >= 95) return "high";
    if (rate >= 85) return "good";
    if (rate >= 70) return "warn";
    return "low";
  }

  function yieldColor(rate) {
    const tier = yieldTier(rate);
    if (tier === "high") return "#68e3c2";
    if (tier === "good") return "#64bde0";
    if (tier === "warn") return "#efc36c";
    if (tier === "low") return "#ff6b78";
    return "#58727b";
  }

  function formatDefectSummary(item) {
    const counts = item.defect_counts || {};
    const parts = Object.entries(counts)
      .filter(([, v]) => Number(v) > 0)
      .map(([k, v]) => `${DEFECT_LABELS[k] || k}×${v}`);
    if (parts.length) return parts.join("、");
    if (item.hole_count != null) return `${item.hole_count} 孔`;
    return "—";
  }

  // ---------- Rendering ----------

  function renderToolbar(data) {
    const curDate = data.date;
    const today = data.today;
    const isToday = Boolean(data.is_today);
    if (dateInput) {
      dateInput.value = curDate;
      dateInput.max = today;
    }
    if (dateSubtitle) {
      const wd = formatWeekday(curDate);
      dateSubtitle.textContent = `${curDate} ${wd}${isToday ? " · 今日" : ""}`;
    }
    if (todayBtn) {
      todayBtn.classList.toggle("active", isToday);
    }
    if (nextDayBtn) {
      nextDayBtn.disabled = curDate >= today;
    }
    if (exportBtn) {
      exportBtn.disabled = !data.summary?.total;
    }
    if (syncPill && syncText) {
      syncPill.dataset.live = String(isToday);
      syncText.textContent = isToday
        ? (lastRefreshStamp ? `实时统计 · 更新于 ${lastRefreshStamp}` : "实时统计中")
        : `历史日报 · ${curDate}`;
    }

    if (quickDatesEl) {
      const dates = (data.available_dates || []).slice(0, 3);
      quickDatesEl.replaceChildren();
      for (const item of dates) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "daily-quick-chip" + (item.date === curDate ? " active" : "");
        btn.title = `${item.date}：共 ${item.total} 根，良品率 ${item.yield_rate != null ? item.yield_rate.toFixed(1) + "%" : "—"}`;
        btn.innerHTML = `<span>${escapeHtml(item.date.slice(5))}</span><em>${item.total}根</em>`;
        btn.addEventListener("click", () => selectDate(item.date));
        quickDatesEl.appendChild(btn);
      }
    }
  }

  function renderEmptyState(data) {
    const total = data.summary?.total || 0;
    const hasData = total > 0;
    if (emptyCard) emptyCard.hidden = hasData;
    if (heroBand) heroBand.hidden = !hasData;
    if (analyticsBand) analyticsBand.hidden = !hasData;
    if (templatesCard) templatesCard.hidden = !hasData;
    if (ledgerCard) ledgerCard.hidden = !hasData;

    const hasAvailableDates = Array.isArray(data.available_dates) && data.available_dates.length > 0;
    if (breakdownBand) {
      breakdownBand.hidden = !hasData && !hasAvailableDates;
      breakdownBand.style.gridTemplateColumns = (!hasData && hasAvailableDates) ? "1fr" : "";
    }

    if (hasData) return;

    const latest = hasAvailableDates ? data.available_dates[0] : null;
    if (emptyTitle) {
      emptyTitle.textContent = data.is_today
        ? `今日（${data.date}）尚未产生检测记录`
        : `${data.date} 当日无检测记录`;
    }
    if (emptyDesc) {
      emptyDesc.textContent = data.is_today
        ? "开启「04 流水线检测」并开始过管后，每根钢管的判定结果都会自动实时汇总到本界面。"
        : "该日期未检索到已归档的钢管检测结果，可切换至其他有生产记录的日期查看。";
    }
    if (emptyJumpLatestBtn) {
      if (latest && latest.date !== data.date) {
        emptyJumpLatestBtn.hidden = false;
        emptyJumpLatestBtn.textContent = `查看最近生产日（${latest.date} · ${latest.total} 根）`;
        emptyJumpLatestBtn.dataset.targetDate = latest.date;
      } else {
        emptyJumpLatestBtn.hidden = true;
      }
    }
  }

  function renderHero(data) {
    const s = data.summary;
    if (!s || !s.total) return;

    const rate = s.yield_rate;
    const pct = rate == null ? 0 : Math.max(0, Math.min(100, rate));
    const tier = yieldTier(rate);
    const color = yieldColor(rate);

    if (gaugeCard) gaugeCard.dataset.tier = tier;
    if (gaugeArc) {
      gaugeArc.setAttribute("stroke-dasharray", `${GAUGE_ARC_LENGTH.toFixed(2)} ${GAUGE_CIRCUMFERENCE.toFixed(2)}`);
      const offset = GAUGE_ARC_LENGTH * (1 - pct / 100);
      gaugeArc.setAttribute("stroke-dashoffset", offset.toFixed(2));
      gaugeArc.style.stroke = color;
    }
    if (gaugeValue) {
      gaugeValue.innerHTML = rate == null
        ? "--"
        : `${rate.toFixed(1)}<span class="daily-gauge-unit">%</span>`;
      gaugeValue.style.color = color;
    }

    if (heroTitle) {
      heroTitle.textContent = data.is_today ? "今日总体良品率" : `${data.date} 总体良品率`;
    }
    if (heroSub) {
      const hasUndecided = (s.counts.review + s.counts.error) > 0;
      if (hasUndecided && s.decided_yield_rate != null) {
        heroSub.textContent = `通过 ${s.counts.pass} / 共 ${s.total} 根 · 不含待复核与失败为 ${s.decided_yield_rate.toFixed(1)}%（${s.counts.pass}/${s.decided_total}）`;
      } else {
        heroSub.textContent = `通过 ${s.counts.pass} 根，异常 ${s.non_pass} 根（共 ${s.total} 根钢管）`;
      }
    }

    if (deltaRow) {
      deltaRow.replaceChildren();
      const prev = data.previous_day;
      if (prev && prev.yield_delta != null) {
        const pill = document.createElement("span");
        pill.className = "daily-delta-pill";
        const sign = prev.yield_delta > 0 ? "+" : "";
        pill.dataset.dir = prev.yield_delta > 0 ? "up" : prev.yield_delta < 0 ? "down" : "flat";
        pill.textContent = `较 ${prev.date.slice(5)} ${sign}${prev.yield_delta.toFixed(1)}%`;
        deltaRow.appendChild(pill);
      } else {
        const pill = document.createElement("span");
        pill.className = "daily-delta-pill";
        pill.textContent = "当日独立批次统计";
        deltaRow.appendChild(pill);
      }
      if (s.active_hours > 0) {
        const spanPill = document.createElement("span");
        spanPill.className = "daily-delta-pill";
        spanPill.textContent = `作业 ${shortHm(s.first_at)} – ${shortHm(s.last_at)}`;
        deltaRow.appendChild(spanPill);
      }
    }

    if (streakBox) {
      const cur = s.current_streak;
      const statusLabel = cur ? (STATUS_META[cur.status]?.label || cur.status) : "";
      const cls = cur
        ? (cur.status === "pass" ? "streak-ok" : cur.status === "mismatch" ? "streak-mismatch" : cur.status === "review" ? "streak-review" : "streak-fail")
        : "";
      streakBox.innerHTML = `
        <div>最长连续通过 <strong>${s.longest_pass_streak} 根</strong></div>
        ${cur ? `<div>最新状态：<strong class="${cls}">连续 ${cur.count} 根${escapeHtml(statusLabel)}</strong></div>` : ""}
      `;
    }

    // Top 4 KPI cells
    const defectRate = s.total ? ((s.non_pass / s.total) * 100).toFixed(1) : "0.0";
    if (kpiTotal) kpiTotal.textContent = String(s.total);
    if (kpiTotalNote) {
      kpiTotalNote.textContent = s.throughput_per_hour != null
        ? `均速 ${s.throughput_per_hour} 根/小时`
        : `${s.active_hours} 个活跃时段`;
    }
    if (kpiPass) kpiPass.textContent = String(s.counts.pass);
    if (kpiPassNote) kpiPassNote.textContent = `占比 ${rate != null ? rate.toFixed(1) : "0.0"}%`;
    if (kpiNonPass) kpiNonPass.textContent = String(s.non_pass);
    if (kpiNonPassNote) kpiNonPassNote.textContent = `异常率 ${defectRate}%`;
    if (kpiSpeed) kpiSpeed.textContent = s.avg_inspection_ms != null ? String(Math.round(s.avg_inspection_ms)) : "—";
    if (kpiSpeedNote) {
      kpiSpeedNote.textContent = s.avg_inference_ms != null
        ? `模型推理均耗 ${Math.round(s.avg_inference_ms)} ms`
        : "检测单管平均耗时";
    }

    // Segmented composition bar & legend
    const order = ["pass", "fail", "mismatch", "review", "error"];
    if (compBar) {
      compBar.replaceChildren();
      for (const key of order) {
        const cnt = s.counts[key] || 0;
        if (!cnt) continue;
        const seg = document.createElement("div");
        seg.className = `daily-comp-seg ${key}`;
        const share = (cnt / s.total) * 100;
        seg.style.width = `${Math.max(1.5, share)}%`;
        seg.title = `${STATUS_META[key].label}：${cnt} 根 (${share.toFixed(1)}%)`;
        compBar.appendChild(seg);
      }
    }
    if (compLegend) {
      compLegend.innerHTML = order.map((key) => {
        const cnt = s.counts[key] || 0;
        const pctNum = key === "pass" && s.yield_rate != null
          ? s.yield_rate
          : (s.total ? Math.floor((cnt / s.total) * 1000 + 0.5) / 10 : 0);
        const share = pctNum.toFixed(1);
        return `
          <div class="daily-comp-item">
            <span class="daily-comp-name"><span class="daily-comp-dot ${key}"></span>${STATUS_META[key].label}</span>
            <span class="daily-comp-vals"><strong>${cnt}</strong><span>${share}%</span></span>
          </div>`;
      }).join("");
    }

    if (heroFootLeft) {
      heroFootLeft.innerHTML = `
        <span>累计检测孔洞 <strong>${s.total_holes_inspected}</strong> 处</span>
        <span>检出孔洞/表面缺陷 <strong>${s.total_defects_found}</strong> 处</span>
        <span>涉及模板 <strong>${(data.templates || []).length}</strong> 种</span>
      `;
    }
    if (heroFootRight) {
      heroFootRight.innerHTML = s.avg_after_last_frame_ms != null
        ? `<span>出图至判定均耗 <strong>${Math.round(s.avg_after_last_frame_ms)} ms</strong></span>`
        : `<span>数据源：<strong>${escapeHtml(data.output_dir || "captures")}</strong></span>`;
    }
  }

  function renderHourlyChart(data) {
    if (!hourlyChartStage) return;
    const allHours = Array.isArray(data.hourly) ? data.hourly : [];
    const activeIndices = allHours.filter((h) => h.total > 0).map((h) => h.hour);
    let visible = allHours;
    if (hourlyScope === "active" && activeIndices.length) {
      let start = Math.max(0, activeIndices[0] - 1);
      let end = Math.min(23, activeIndices[activeIndices.length - 1] + 1);
      if (end - start + 1 < 6) {
        const pad = 6 - (end - start + 1);
        start = Math.max(0, start - Math.floor(pad / 2));
        end = Math.min(23, start + 5);
        start = Math.max(0, end - 5);
      }
      visible = allHours.slice(start, end + 1);
    }

    if (hourlyMeta) {
      const peak = allHours.reduce((best, h) => (h.total > (best?.total || 0) ? h : best), null);
      hourlyMeta.textContent = peak && peak.total > 0
        ? `峰值时段 ${peak.label}（${peak.total} 根 · 良品率 ${peak.yield_rate != null ? peak.yield_rate.toFixed(1) + "%" : "—"}）`
        : "按小时汇总";
    }

    const measuredW = Math.round(hourlyChartStage.clientWidth || 0);
    const W = Math.max(480, measuredW || 760);
    const H = 248;
    const padL = 36;
    const padR = 42;
    const padT = 22;
    const padB = 32;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxCount = Math.max(4, ...visible.map((h) => h.total));
    const yStep = Math.max(1, Math.ceil(maxCount / 4));
    const yMax = yStep * 4;
    const colW = plotW / Math.max(1, visible.length);
    const barW = Math.min(36, Math.max(10, colW * 0.48));

    const yCount = (v) => padT + plotH - (v / yMax) * plotH;
    const yRate = (r) => padT + plotH - (r / 100) * plotH;

    let gridLines = "";
    for (let i = 0; i <= 4; i += 1) {
      const val = yStep * i;
      const y = yCount(val);
      const pct = i * 25;
      gridLines += `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="${i === 0 ? "rgba(128,170,184,0.22)" : "rgba(128,170,184,0.1)"}" stroke-width="1" ${i === 0 ? "" : 'stroke-dasharray="3 4"'} />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#6f8b94" font-size="11" font-family="var(--mono)">${val}</text>
        <text x="${W - padR + 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="start" fill="#5e8794" font-size="11" font-family="var(--mono)">${pct}%</text>
      `;
    }

    let barsSvg = "";
    const linePoints = [];
    const hitTargets = [];

    visible.forEach((h, idx) => {
      const cx = padL + colW * idx + colW / 2;
      const x = cx - barW / 2;
      let cursor = 0;
      const segments = [
        ["pass", h.pass, "#58e0b5"],
        ["fail", h.fail, "#ff6b78"],
        ["mismatch", h.mismatch, "#9b92ff"],
        ["review", h.review, "#efc36c"],
        ["error", h.error, "#d46d79"],
      ];
      for (const [, val, fill] of segments) {
        if (!val) continue;
        const top = yCount(cursor + val);
        const bottom = yCount(cursor);
        const segH = Math.max(2, bottom - top);
        barsSvg += `<rect x="${x.toFixed(1)}" y="${top.toFixed(1)}" width="${barW.toFixed(1)}" height="${segH.toFixed(1)}" rx="2.5" fill="${fill}" fill-opacity="0.9" stroke="none" />`;
        cursor += val;
      }
      if (h.total > 0) {
        const topY = yCount(h.total);
        barsSvg += `<text x="${cx.toFixed(1)}" y="${Math.max(13, topY - 6).toFixed(1)}" text-anchor="middle" fill="#cfe4ea" font-size="11" font-weight="600" font-family="var(--mono)">${h.total}</text>`;
      }
      if (h.yield_rate != null) {
        linePoints.push({ x: cx, y: yRate(h.yield_rate), h });
      }
      const showLabel = visible.length <= 14 || idx % 2 === 0;
      if (showLabel) {
        barsSvg += `<text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="${h.total ? "#b4cdd5" : "#566e77"}" font-size="11" font-family="var(--mono)">${String(h.hour).padStart(2, "0")}:00</text>`;
      }
      hitTargets.push({ idx, cx, x0: padL + colW * idx, w: colW, h });
    });

    let lineSvg = "";
    if (linePoints.length >= 2) {
      const d = linePoints.map((pt, i) => `${i === 0 ? "M" : "L"} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(" ");
      lineSvg += `<path d="${d}" fill="none" stroke="#79e5ff" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />`;
    }
    for (const pt of linePoints) {
      lineSvg += `<circle cx="${pt.x.toFixed(1)}" cy="${pt.y.toFixed(1)}" r="4.2" fill="#071318" stroke="#79e5ff" stroke-width="2" />`;
    }

    const hitsSvg = hitTargets.map((t) =>
      `<rect class="daily-hour-hit" data-hour-idx="${t.idx}" x="${t.x0.toFixed(1)}" y="${padT}" width="${t.w.toFixed(1)}" height="${plotH}" fill="transparent" stroke="none" />`
    ).join("");

    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "daily-chart-svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = `${gridLines}${hitsSvg}<g pointer-events="none">${barsSvg}${lineSvg}</g>`;

    // Preserve tooltip node inside stage
    hourlyChartStage.querySelector("svg")?.remove();
    hourlyChartStage.prepend(svg);
    if (hourlyTooltip) hourlyTooltip.hidden = true;

    svg.querySelectorAll(".daily-hour-hit").forEach((rect) => {
      rect.addEventListener("mouseenter", () => {
        const t = hitTargets[Number(rect.dataset.hourIdx)];
        if (!t || !hourlyTooltip) return;
        const h = t.h;
        const rateText = h.yield_rate != null ? `${h.yield_rate.toFixed(1)}%` : "无数据";
        hourlyTooltip.innerHTML = `
          <strong>${String(h.hour).padStart(2, "0")}:00 – ${String(h.hour).padStart(2, "0")}:59</strong>
          <div class="tt-row"><span>检测总数</span><span>${h.total} 根</span></div>
          <div class="tt-row"><span>通过良品</span><span style="color:#7cf0bd">${h.pass} 根</span></div>
          <div class="tt-row"><span>不通过/未匹配</span><span style="color:#ff9aa3">${h.fail + h.mismatch} 根</span></div>
          <div class="tt-row"><span>待复核/失败</span><span style="color:#f4d38a">${h.review + h.error} 根</span></div>
          <div class="tt-row"><span>时段良品率</span><span style="color:#79e5ff">${rateText}</span></div>
        `;
        const stageRect = hourlyChartStage.getBoundingClientRect();
        const leftPx = (t.cx / W) * stageRect.width;
        const clampedLeft = Math.max(96, Math.min(stageRect.width - 96, leftPx));
        hourlyTooltip.style.left = `${clampedLeft}px`;
        hourlyTooltip.style.top = `${Math.max(70, (yCount(h.total) / H) * stageRect.height)}px`;
        hourlyTooltip.hidden = false;
      });
      rect.addEventListener("mouseleave", () => {
        if (hourlyTooltip) hourlyTooltip.hidden = true;
      });
    });
  }

  function renderIssues(data) {
    if (!issuesBody) return;
    const issues = Array.isArray(data.issues) ? data.issues : [];
    const nonPass = data.summary?.non_pass || 0;
    if (issuesMeta) {
      issuesMeta.textContent = nonPass ? `共 ${nonPass} 根异常` : "零异常";
    }
    if (!issues.length) {
      issuesBody.innerHTML = `
        <div class="daily-zero-defect">
          <strong>当日零异常</strong>
          <p>所有检测钢管均符合模板与表面质量标准。</p>
        </div>`;
      return;
    }
    const maxPipes = Math.max(1, ...issues.map((it) => it.pipe_count));
    issuesBody.innerHTML = `<div class="daily-issue-list">${issues.slice(0, 8).map((item) => {
      const widthPct = Math.max(6, (item.pipe_count / maxPipes) * 100);
      const cat = item.category || "hole";
      const countExtra = item.count !== item.pipe_count ? ` (${item.count} 处)` : "";
      return `
        <div class="daily-issue-row">
          <div class="daily-issue-head">
            <span class="daily-issue-title">
              ${escapeHtml(item.label)}
              <span class="daily-issue-tag ${cat}">${CATEGORY_LABELS[cat] || "异常"}</span>
            </span>
            <span class="daily-issue-nums"><strong>${item.pipe_count}</strong> 根${escapeHtml(countExtra)} · ${item.share_pct.toFixed(0)}%</span>
          </div>
          <div class="daily-issue-bar-track">
            <div class="daily-issue-bar-fill ${cat}" style="width:${widthPct.toFixed(1)}%"></div>
          </div>
        </div>`;
    }).join("")}</div>`;
  }

  function renderTemplates(data) {
    if (!templatesBody) return;
    const rows = Array.isArray(data.templates) ? data.templates : [];
    if (templatesMeta) {
      templatesMeta.textContent = `${rows.length} 个模板`;
    }
    if (!rows.length) {
      templatesBody.innerHTML = `<div class="daily-placeholder-note">当日暂无模板检测数据</div>`;
      return;
    }
    templatesBody.innerHTML = `
      <div class="daily-table-wrap">
        <table class="daily-table">
          <thead>
            <tr>
              <th>检测模板</th>
              <th class="num">总数</th>
              <th class="num">通过</th>
              <th class="num">异常</th>
              <th>良品率</th>
              <th>主要异常</th>
              <th class="num">均耗</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map((row) => {
              const rate = row.yield_rate != null ? row.yield_rate : 0;
              const col = yieldColor(row.yield_rate);
              return `
                <tr>
                  <td><strong>${escapeHtml(row.template_name)}</strong></td>
                  <td class="num">${row.total}</td>
                  <td class="num" style="color:#7cf0bd">${row.pass}</td>
                  <td class="num" style="color:${row.non_pass ? "#ff9aa3" : "#6f8a93"}">${row.non_pass}</td>
                  <td>
                    <div class="daily-tpl-rate">
                      <div class="daily-tpl-bar"><span style="width:${rate.toFixed(1)}%;background:${col}"></span></div>
                      <strong style="color:${col}">${row.yield_rate != null ? row.yield_rate.toFixed(1) + "%" : "—"}</strong>
                    </div>
                  </td>
                  <td style="color:#8da6ae">${escapeHtml(row.top_issue || "无异常")}</td>
                  <td class="num">${row.avg_inspection_ms != null ? Math.round(row.avg_inspection_ms) + "ms" : "—"}</td>
                </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>`;
  }

  function renderRecentTrend(data) {
    if (!trendBars) return;
    const allDays = Array.isArray(data.available_dates) ? data.available_dates : [];
    const recent = allDays.slice(0, 10).reverse();
    if (trendMeta) {
      trendMeta.textContent = recent.length ? `最近 ${recent.length} 个生产日（点击切换）` : "暂无历史生产日";
    }
    trendBars.replaceChildren();
    if (!recent.length) {
      trendBars.innerHTML = `<div class="daily-placeholder-note">暂无历史生产记录</div>`;
      return;
    }
    const maxDayTotal = Math.max(1, ...recent.map((d) => d.total));
    for (const day of recent) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "daily-trend-col" + (day.date === data.date ? " active" : "");
      btn.title = `${day.date}：共 ${day.total} 根，通过 ${day.pass} 根，良品率 ${day.yield_rate != null ? day.yield_rate.toFixed(1) + "%" : "—"}`;
      const totalHeight = Math.max(12, Math.round((day.total / maxDayTotal) * 112));
      const passH = day.total ? Math.round((day.pass / day.total) * totalHeight) : 0;
      const badH = Math.max(day.non_pass ? 4 : 0, totalHeight - passH);
      const rateColor = yieldColor(day.yield_rate);
      btn.innerHTML = `
        <span class="daily-trend-rate" style="color:${rateColor}">${day.yield_rate != null ? day.yield_rate.toFixed(0) + "%" : "—"}</span>
        <div class="daily-trend-track">
          ${day.non_pass ? `<div class="daily-trend-seg-bad" style="height:${badH}px"></div>` : ""}
          ${day.pass ? `<div class="daily-trend-seg-pass" style="height:${passH}px"></div>` : ""}
        </div>
        <span class="daily-trend-date">${escapeHtml(day.date.slice(5))}</span>
        <span class="daily-trend-count">${day.total} 根</span>
      `;
      btn.addEventListener("click", () => selectDate(day.date));
      trendBars.appendChild(btn);
    }
  }

  function renderLedger(data) {
    if (!ledgerBody) return;
    const anomalies = Array.isArray(data.recent_anomalies) ? data.recent_anomalies : [];
    const records = Array.isArray(data.recent_records) ? data.recent_records : [];

    for (const btn of ledgerFilterBtns) {
      const kind = btn.dataset.ledgerFilter;
      const active = kind === ledgerFilter;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
      if (kind === "anomalies") btn.textContent = `仅看异常 (${data.summary?.non_pass || 0})`;
      if (kind === "all") btn.textContent = `全部记录 (${data.summary?.total || 0})`;
    }

    const list = ledgerFilter === "anomalies" ? anomalies : records;
    if (!list.length) {
      ledgerBody.innerHTML = `<div class="daily-placeholder-note">${
        ledgerFilter === "anomalies"
          ? "当日没有异常钢管记录，全部检测通过。"
          : "当日暂无检测明细记录。"
      }</div>`;
      return;
    }

    ledgerBody.innerHTML = `
      <div class="daily-ledger-table-wrap">
        <table class="daily-table daily-ledger-table">
          <thead>
            <tr>
              <th>时间</th>
              <th>批次号</th>
              <th>判定结果</th>
              <th>模板</th>
              <th>孔洞 / 缺陷</th>
              <th>原因说明</th>
              <th class="num">耗时</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            ${list.map((item) => {
              const meta = STATUS_META[item.status] || { label: item.status, pill: "error" };
              return `
                <tr data-folder="${escapeHtml(item.folder_name)}">
                  <td style="font-family:var(--mono);color:#9eb7bf">${escapeHtml(shortTime(item.captured_at || item.inspected_at))}</td>
                  <td style="font-family:var(--mono);color:var(--text-strong)">${escapeHtml(item.pipe_id || item.folder_name)}</td>
                  <td><span class="history-status-pill ${meta.pill}">${meta.label}</span></td>
                  <td>${escapeHtml(item.template_name || "—")}</td>
                  <td style="color:#a7c0c8">${escapeHtml(formatDefectSummary(item))}</td>
                  <td class="daily-ledger-reason" title="${escapeHtml(item.reason || "")}">${escapeHtml(item.reason || (item.status === "pass" ? "符合模板公差要求" : "—"))}</td>
                  <td class="num">${item.inspection_ms != null ? Math.round(item.inspection_ms) + "ms" : "—"}</td>
                  <td style="text-align:right"><button type="button" class="daily-open-link" data-open-folder="${escapeHtml(item.folder_name)}">查看展开图</button></td>
                </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>`;

    ledgerBody.querySelectorAll("tbody tr[data-folder]").forEach((row) => {
      row.addEventListener("click", () => {
        const folder = row.dataset.folder;
        if (!folder) return;
        openRecordInInspection(folder);
      });
    });
  }

  function openRecordInInspection(folderName) {
    if (isStandalone) {
      window.open(`./?view=inspection&history=${encodeURIComponent(folderName)}`, "_blank", "noopener");
      return;
    }
    window.consoleBus?.setView?.("inspection");
    window.dispatchEvent(new CustomEvent("inspection:open-history", { detail: { folderName } }));
  }

  function renderAll(data) {
    renderToolbar(data);
    renderEmptyState(data);
    renderRecentTrend(data);
    if (data.summary?.total) {
      renderHero(data);
      renderHourlyChart(data);
      renderIssues(data);
      renderTemplates(data);
      renderLedger(data);
    }
  }

  // ---------- Data Loading ----------

  async function loadDailyStats({ silent = false } = {}) {
    fetchController?.abort();
    const controller = new AbortController();
    fetchController = controller;
    loading = true;
    if (!silent && refreshBtn) refreshBtn.classList.add("spinning");

    const query = selectedDate ? `?date=${encodeURIComponent(selectedDate)}` : "";
    try {
      const response = await fetch(`/api/inspection/daily-stats${query}`, { signal: controller.signal });
      let data = {};
      try { data = await response.json(); } catch { data = {}; }
      if (!response.ok || data.ok === false) {
        throw new Error(data.error || `统计数据读取失败 (${response.status})`);
      }
      if (fetchController !== controller) return;
      statsData = data;
      selectedDate = data.date;
      const now = new Date();
      const pad = (v) => String(v).padStart(2, "0");
      lastRefreshStamp = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
      renderAll(data);
    } catch (err) {
      if (err.name === "AbortError" || fetchController !== controller) return;
      if (!silent) notifyToast("读取每日统计失败", err.message, "error");
    } finally {
      if (fetchController === controller) {
        loading = false;
        if (refreshBtn) refreshBtn.classList.remove("spinning");
      }
    }
  }

  function selectDate(nextDate) {
    if (!nextDate) return;
    selectedDate = nextDate;
    void loadDailyStats({ silent: false });
  }

  // ---------- Event Binding ----------

  if (prevDayBtn) {
    prevDayBtn.addEventListener("click", () => {
      const cur = selectedDate || statsData?.date;
      if (cur) selectDate(shiftDate(cur, -1));
    });
  }
  if (nextDayBtn) {
    nextDayBtn.addEventListener("click", () => {
      const cur = selectedDate || statsData?.date;
      const today = statsData?.today || "";
      if (!cur) return;
      const next = shiftDate(cur, 1);
      if (!today || next <= today) selectDate(next);
    });
  }
  if (dateInput) {
    dateInput.addEventListener("change", () => {
      if (dateInput.value) selectDate(dateInput.value);
    });
  }
  if (todayBtn) {
    todayBtn.addEventListener("click", () => {
      selectedDate = statsData?.today || "";
      void loadDailyStats({ silent: false });
    });
  }
  if (refreshBtn) {
    refreshBtn.addEventListener("click", () => void loadDailyStats({ silent: false }));
  }
  if (exportBtn) {
    exportBtn.addEventListener("click", () => {
      const d = selectedDate || statsData?.date;
      if (!d) return;
      window.location.href = `/api/inspection/daily-stats/export?date=${encodeURIComponent(d)}`;
      notifyToast("正在导出日报 CSV", `文件：daily-inspection-${d}.csv`, "success");
    });
  }
  if (popoutBtn) {
    popoutBtn.addEventListener("click", () => {
      const d = selectedDate || statsData?.date || "";
      const url = `./?view=daily&standalone=1${d ? `&date=${encodeURIComponent(d)}` : ""}`;
      window.open(url, "steelDailyBoard", "noopener");
    });
  }
  if (backConsoleBtn) {
    backConsoleBtn.addEventListener("click", () => {
      window.location.href = "./?view=inspection";
    });
  }
  if (fullscreenBtn) {
    fullscreenBtn.addEventListener("click", () => {
      if (document.fullscreenElement) {
        void document.exitFullscreen?.();
      } else {
        void document.documentElement.requestFullscreen?.();
      }
    });
    document.addEventListener("fullscreenchange", () => {
      fullscreenBtn.querySelector("span").textContent = document.fullscreenElement ? "退出全屏" : "全屏看板";
    });
  }
  if (emptyJumpLatestBtn) {
    emptyJumpLatestBtn.addEventListener("click", () => {
      const target = emptyJumpLatestBtn.dataset.targetDate;
      if (target) selectDate(target);
    });
  }
  if (emptyGoInspectionBtn) {
    emptyGoInspectionBtn.addEventListener("click", () => {
      window.consoleBus?.setView?.("inspection");
    });
  }

  for (const btn of hourlyScopeBtns) {
    btn.addEventListener("click", () => {
      hourlyScope = btn.dataset.hourlyScope || "active";
      for (const b of hourlyScopeBtns) {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      }
      if (statsData?.summary?.total) renderHourlyChart(statsData);
    });
  }

  for (const btn of ledgerFilterBtns) {
    btn.addEventListener("click", () => {
      ledgerFilter = btn.dataset.ledgerFilter || "anomalies";
      if (statsData) renderLedger(statsData);
    });
  }

  // Live refresh hooks
  if (hourlyChartStage && typeof ResizeObserver !== "undefined") {
    let chartResizeRaf = 0;
    const chartRo = new ResizeObserver(() => {
      if (root.hidden || !statsData?.summary?.total) return;
      if (chartResizeRaf) cancelAnimationFrame(chartResizeRaf);
      chartResizeRaf = requestAnimationFrame(() => {
        chartResizeRaf = 0;
        renderHourlyChart(statsData);
      });
    });
    chartRo.observe(hourlyChartStage);
  }

  window.addEventListener("console:viewchange", (event) => {
    if (event.detail?.view === "daily") {
      void loadDailyStats({ silent: Boolean(statsData) });
    }
  });
  window.addEventListener("inspection:history-updated", () => {
    if (!root.hidden && (!statsData || statsData.is_today)) {
      void loadDailyStats({ silent: true });
    }
  });
  window.addEventListener("console:state", (event) => {
    const outPath = event.detail?.output_path;
    if (outPath && statsData && statsData.output_dir && outPath !== statsData.output_dir && !root.hidden) {
      void loadDailyStats({ silent: true });
    }
  });

  window.setInterval(() => {
    if (!root.hidden && !document.hidden && !loading && (!statsData || statsData.is_today)) {
      void loadDailyStats({ silent: true });
    }
  }, AUTO_REFRESH_MS);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !root.hidden) {
      void loadDailyStats({ silent: true });
    }
  });

  if (!root.hidden) {
    void loadDailyStats({ silent: false });
  }
})();
