(() => {
  "use strict";

  const root = document.getElementById("inspectionView");
  if (!root) return;

  const { isAdmin, consoleFetch } = window.consoleBus;
  const byId = (id) => document.getElementById(id);
  const workspace = byId("inspectionWorkspace");
  const inspectionTabDot = byId("inspectionTabDot");

  // History panel controls
  const historyPanel = byId("pipeHistoryPanel");
  const historyCount = byId("pipeHistoryCount");
  const historyRefreshBtn = byId("pipeHistoryRefreshBtn");
  const historyCollapseBtn = byId("pipeHistoryCollapseBtn");
  const historyExpandBtn = byId("pipeHistoryExpandBtn");
  const historyModeBadge = byId("pipeHistoryModeBadge");
  const historyReturnLiveBtn = byId("pipeHistoryReturnLiveBtn");
  const historyPassCount = byId("pipeHistoryPassCount");
  const historyFailCount = byId("pipeHistoryFailCount");
  const historyFilterButtons = root.querySelectorAll("[data-history-status]");
  const historySearchInput = byId("pipeHistorySearch");
  const historyBatchBtn = byId("pipeHistoryBatchBtn");
  const historyBatchBar = byId("pipeHistoryBatchBar");
  const historySelectAll = byId("pipeHistorySelectAll");
  const historySelectedCount = byId("pipeHistorySelectedCount");
  const historyBatchDeleteBtn = byId("pipeHistoryBatchDeleteBtn");
  const historyBatchCancelBtn = byId("pipeHistoryBatchCancelBtn");
  const historyDeleteConfirm = byId("pipeHistoryDeleteConfirm");
  const historyDeleteConfirmText = byId("pipeHistoryDeleteConfirmText");
  const historyConfirmDeleteBtn = byId("pipeHistoryConfirmDeleteBtn");
  const historyCancelDeleteBtn = byId("pipeHistoryCancelDeleteBtn");
  const historyListEl = byId("pipeHistoryList");

  // History review banner controls
  const historyBanner = byId("pipeHistoryBanner");
  const historyBannerTag = byId("pipeHistoryBannerTag");
  const historyBannerText = byId("pipeHistoryBannerText");
  const historyBannerMeta = byId("pipeHistoryBannerMeta");
  const replayBar = byId("pipeHistoryReplayBar");
  const replaySize = byId("pipeHistoryReplaySize");
  const replayBtn = byId("pipeHistoryReplayBtn");
  const replayHint = byId("pipeHistoryReplayHint");
  const replaySwitch = byId("pipeHistoryReplaySwitch");
  const originalBtn = byId("pipeHistoryOriginalBtn");
  const trialBtn = byId("pipeHistoryTrialBtn");
  const applyReplayBtn = byId("pipeHistoryApplyReplayBtn");
  const applyDialog = byId("pipeHistoryApplyDialog");
  const applyConfirm = byId("pipeHistoryApplyConfirm");
  const applyCancel = byId("pipeHistoryApplyCancel");
  const historyLimitsHint = byId("pipeHistoryLimitsHint");
  const historyPrevBtn = byId("pipeHistoryPrevBtn");
  const historyNextBtn = byId("pipeHistoryNextBtn");
  const historyOpenFolderBtn = byId("pipeHistoryOpenFolderBtn");
  const historyEnrollBtn = byId("pipeHistoryEnrollBtn");
  const historyDeleteBtn = byId("pipeHistoryDeleteBtn");
  const historyBackToLiveBtn = byId("pipeHistoryBackToLiveBtn");
  const historyBannerDeleteConfirm = byId("pipeHistoryBannerDeleteConfirm");
  const historyBannerDeleteText = byId("pipeHistoryBannerDeleteText");
  const historyBannerConfirmDeleteBtn = byId("pipeHistoryBannerConfirmDeleteBtn");
  const historyBannerCancelDeleteBtn = byId("pipeHistoryBannerCancelDeleteBtn");

  // Verdict & Settings controls
  const select = byId("pipeTemplateSelect");
  const debugTemplateHint = byId("pipeDebugTemplateHint");
  const viewTemplateBtn = byId("pipeViewTemplate");
  const compareTemplateBtn = byId("pipeCompareTemplate");
  const deleteTemplateBtn = byId("pipeDeleteTemplate");
  const deleteConfirm = byId("pipeDeleteConfirm");
  const deleteConfirmText = byId("pipeDeleteConfirmText");
  const confirmDeleteBtn = byId("pipeConfirmDeleteBtn");
  const cancelDeleteBtn = byId("pipeCancelDeleteBtn");
  const enrollSection = byId("pipeTemplateEnrollSection");
  const enrollStateBadge = byId("pipeEnrollStateBadge");
  const sampleCaptureBtn = byId("pipeSampleCaptureBtn");
  const sampleCaptureBox = byId("pipeSampleCaptureBox");
  const sampleBoxTitle = byId("pipeSampleBoxTitle");
  const sampleBoxDetail = byId("pipeSampleBoxDetail");
  const sampleRetryBtn = byId("pipeSampleRetryBtn");
  const sampleCancelBtn = byId("pipeSampleCancelBtn");
  const enrollSourceTag = byId("pipeEnrollSourceTag");
  const enrollSourceId = byId("pipeEnrollSourceId");
  const enrollSourceNote = byId("pipeEnrollSourceNote");
  const recaptureSampleBtn = byId("pipeRecaptureSample");
  const record = byId("pipeRecordTemplate");
  const trainingBtn = byId("pipeTrainingBtn");
  const backend = byId("pipeInferenceBackend");
  const toggle = byId("pipeInspectionToggle");
  const form = byId("pipeTemplateForm");
  const templateLink = byId("pipeTemplateLink");
  const limits = byId("pipeInspectionLimits");
  const status = byId("pipeInspectionStatus");
  const verdict = byId("pipeVerdict");
  const verdictDetail = byId("pipeVerdictDetail");
  const verdictAction = byId("pipeVerdictAction");
  const verdictActionText = byId("pipeVerdictActionText");
  const verdictActionNote = byId("pipeVerdictActionNote");
  const verdictSourceBadge = byId("pipeVerdictSourceBadge");
  const lineState = byId("pipeLineState");
  const lineHint = byId("pipeLineHint");
  const outputPathEl = byId("pipeOutputPath");
  const storageModeTag = byId("pipeStorageModeTag");
  const chooseOutputBtn = byId("pipeChooseOutputBtn");
  const openOutputBtn = byId("pipeOpenOutputBtn");
  const classifyBox = byId("pipeClassifyBox");
  const classifyToggleBtn = byId("pipeClassifyToggle");
  const classifyToggleText = byId("pipeClassifyToggleText");
  const classifyModeSelect = byId("pipeClassifyMode");
  const classifyByDateInput = byId("pipeClassifyByDate");
  const classifyByTemplateInput = byId("pipeClassifyByTemplate");
  const classifyPreviewEl = byId("pipeClassifyPreview");
  const classifyHintEl = byId("pipeClassifyHint");

  // Voice announcement controls
  const voicePanel = byId("pipeVoicePanel");
  const voiceToggleBtn = byId("pipeVoiceToggle");
  const voiceToggleText = byId("pipeVoiceToggleText");
  const voiceQuickBadge = byId("pipeVoiceQuickBadge");
  const voiceQuickLabel = byId("pipeVoiceQuickLabel");
  const voiceDeviceSelect = byId("pipeVoiceDevice");
  const voiceRefreshBtn = byId("pipeVoiceRefreshBtn");
  const voiceVolumeInput = byId("pipeVoiceVolume");
  const voiceVolumeValue = byId("pipeVoiceVolumeValue");
  const voiceTestPassBtn = byId("pipeVoiceTestPassBtn");
  const voiceTestFailBtn = byId("pipeVoiceTestFailBtn");
  const voiceHint = byId("pipeVoiceHint");

  // Viewer controls
  const viewerTitle = byId("inspectionViewerTitle");
  const imageMeta = byId("pipeImageMeta");
  const viewerStage = byId("pipeViewerStage");
  const currentTabBtn = byId("pipeCurrentTabBtn");
  const modeButtons = root.querySelectorAll("[data-view-mode]");
  const zoomButtons = root.querySelectorAll("[data-zoom]");

  const currentPane = byId("currentPane");
  const currentPaneBar = byId("currentPaneBar");
  const alignedSurface = byId("pipeAlignedSurface");
  const alignCurrent = byId("alignCurrent");
  const alignWrap = byId("alignCurrentWrap");
  const alignmentStatus = byId("compareAlignmentStatus");
  const currentPaneTitle = byId("currentPaneTitle");
  const currentPaneMeta = byId("currentPaneMeta");
  const scroll = byId("pipeImageScroll");
  const image = byId("pipeUnwrappedImage");
  const placeholder = byId("pipeImagePlaceholder");
  const canvas = byId("pipeInspectionOverlay");

  const templatePane = byId("templatePane");
  const templatePaneTitle = byId("templatePaneTitle");
  const templatePaneMeta = byId("templatePaneMeta");
  const templateFlipWrap = byId("templateFlipWrap");
  const templateFollowFlip = byId("templateFollowFlip");
  const templateScroll = byId("templateImageScroll");
  const templateImage = byId("templateImage");
  const templatePlaceholder = byId("templateImagePlaceholder");
  const templateCanvas = byId("templateOverlay");

  const showRefOverlay = byId("showRefOverlay");
  const showCurrentRefOverlay = byId("showCurrentRefOverlay");
  const currentRefToggleWrap = byId("currentRefToggleWrap");
  const compareDrawer = byId("pipeCompareDrawer");
  const compareDrawerTitle = byId("pipeCompareDrawerTitle");
  const compareDrawerSummary = byId("pipeCompareDrawerSummary");
  const compareHead = byId("pipeCompareHead");
  const compareBody = byId("pipeCompareBody");

  const findingNames = {
    ok: "合格",
    review: "疑似异常",
    missing: "漏孔",
    extra: "多孔",
    shifted: "孔位偏移",
    size: "面积异常",
    shape: "形状异常",
    slug_retained: "孔皮未脱落",
    white_paint: "白漆字",
    cut_mark: "切割痕迹",
    scratch: "划痕",
    weld: "焊接",
  };
  const surfaceDefectPalette = {
    slug_retained: { stroke: "#ff9f43", fill: "#ff9f4338", label: "#ffc078", badge: "slug", short: "孔皮" },
    white_paint: { stroke: "#e066ff", fill: "#e066ff28", label: "#f0abfc", badge: "paint", short: "白漆" },
    cut_mark: { stroke: "#ff4d6d", fill: "#ff4d6d30", label: "#ff8fa3", badge: "cut", short: "切痕" },
    scratch: { stroke: "#22d3ee", fill: "#22d3ee2e", label: "#67e8f9", badge: "scratch", short: "划痕" },
    weld: { stroke: "#fbbf24", fill: "#fbbf2430", label: "#fde68a", badge: "weld", short: "焊接" },
  };
  function isWideSurfaceFinding(finding) {
    return Boolean(finding && (finding.kind === "white_paint" || finding.kind === "cut_mark" || finding.kind === "weld"));
  }
  const reviewSuspectNames = {
    extra: "疑似多孔",
    shifted: "疑似偏移",
    size: "疑似面积异常",
    shape: "疑似形状异常",
    ambiguous: "候选冲突",
    ambiguous_ref: "冲突孔位",
    out_of_range: "超出范围",
    unaligned: "已检出",
  };
  function findingLabel(finding) {
    if (!finding) return "";
    if (finding.kind === "review") {
      return reviewSuspectNames[finding.suspect_kind] || findingNames.review;
    }
    return findingNames[finding.kind] || finding.kind;
  }
  function isReferenceOnlyFinding(finding) {
    return Boolean(
      finding && (
        finding.kind === "missing" ||
        (finding.kind === "review" && (
          finding.suspect_kind === "ambiguous_ref" ||
          (finding.suspect_kind === "out_of_range" && !Number.isFinite(finding.area))
        ))
      ),
    );
  }
  const statusLabels = {
    pending: "正在检测",
    template: "已录入样管",
    pass: "通过",
    fail: "不通过",
    error: "不通过",
  };
  const historyPillLabels = {
    pass: "通过",
    fail: "不通过",
  };
  function fallbackActionFor(kind, errText = "") {
    if (kind === "fail") {
      return "隔离该根钢管，在「模板对比」视图中人工核验异常孔位，确认后按不合格品处理。";
    }
    if (kind === "mismatch") {
      return "拦停该根钢管，确认是否混入其他型号或换产未切换模板；如为未录入的新管型，请先停止流水线并「录入当前样管」。";
    }
    if (kind === "review") {
      return "请结合「模板对比」视图与孔洞明细人工复核该根钢管，确认无异常后再放行。";
    }
    if (kind === "error") {
      const text = String(errText || "");
      if (text.includes("连接") || text.includes("离线") || text.toLowerCase().includes("fetch")) {
        return "请检查本地控制台与推理服务进程是否正常运行，恢复连接后点击刷新或重新检测。";
      }
      return "请查看上方报错详情及运行日志，排查相机采集与推理服务状态后重试。";
    }
    return "";
  }
  const backendLabels = {
    cpu: "CPU",
    gpu: "GPU · ONNX",
    tensorrt: "TensorRT",
  };

  const COLLAPSE_STORAGE_KEY = "pipeInspection.historyCollapsed.v1";
  const HISTORY_AUTO_REFRESH_MS = 4000;

  // Pipeline & Live state
  let settings = null;
  let captureMode = "idle";
  let sampleCapture = { active: false, status: "idle", pipe_id: "", error: "" };
  let sampleCaptureBaselinePipeId = "";
  let sampleCaptureBaselineSaveId = "";
  let sampleCaptureSyncInFlight = false;
  let enrollTarget = null;
  let livePipeId = "";
  let liveCapturedAt = "";
  let liveCaptureUrl = "";
  let liveCaptureDims = null;
  let liveRetryImage = false;
  let liveResult = null;
  let liveWatchController = null;
  let latestServerPipeId = "";
  let latestServerCapturedAt = "";
  let dismissedLivePipeId = "";
  let dismissedLiveCapturedAt = "";
  let initialServerStateSynced = false;
  let lastSeenSaveAttempt = "";
  let liveResetToken = 0;
  let lastCheckedAttempt = "";
  let lastCompletedSaveKey = "";
  let lastHistorySyncedKey = "";
  let lastOutputPath = "";
  let classifyStorageState = null;
  let classifyStorageBusy = false;

  // History browser & review state
  let historyMode = false;
  let selectedHistoryId = "";
  let historyRecord = null;
  let replayPending = null;
  let historyLoading = false;
  let historyDetailError = "";
  let historyDetailController = null;
  let historyListController = null;
  let historyRequestIsForeground = false;
  let historyItems = [];
  let historyCounts = { pass: 0, fail: 0 };
  let latestMismatchStreak = 0;
  let latestMismatchFolders = new Set();
  let historyTotal = 0;
  let historyFiltered = 0;
  let historyStatusFilter = "";
  let historySearchQuery = "";
  let historySearchTimer = null;
  let historyListError = "";
  let historyLoadedOnce = false;
  let lastHistorySignature = "";
  let historyBatchMode = false;
  let selectedBatchIds = new Set();
  let pendingDeleteFolders = [];
  let pendingDeleteSource = ""; // "panel" | "banner"
  let historyDeleting = false;
  let historyCollapsed = (() => {
    try { return localStorage.getItem(COLLAPSE_STORAGE_KEY) === "1"; }
    catch { return false; }
  })();

  // Viewer & template state
  let zoom = null;
  let zoomMode = "fit-width"; // "fit" | "fit-width" | "actual" | "custom"
  let busy = false;
  let busyLabel = "";
  let error = "";
  let viewMode = "current"; // "current" | "template" | "compare"
  let templateCache = new Map();
  let templateDetail = null;
  let comparison = null;
  let templateLoadingId = "";
  let templateLoadedId = "";
  let templateImageError = false;
  let selectedCompareKey = "";
  let syncingScroll = false;
  let suppressSyncUntil = 0;
  let imageLoadToken = 0;

  // Voice announcer state
  let voiceState = null;
  let voiceBusy = false;
  let voiceRefreshing = false;
  let voiceTesting = false;

  function activePipeId() {
    return historyMode ? (historyRecord?.pipe_id || selectedHistoryId) : livePipeId;
  }

  function displayedHistory() {
    return historyRecord?.showReplay ? historyRecord.replay : historyRecord;
  }

  function resultSource() {
    return historyRecord?.showReplay ? "调试" : historyMode ? "历史" : "本次";
  }

  function activeResult() {
    return historyMode ? (displayedHistory()?.result || null) : liveResult;
  }

  function activeDims() {
    const res = activeResult();
    if (historyMode) {
      if (res?.width && res?.height) return { width: res.width, height: res.height };
      if (!image.hidden && image.naturalWidth && image.naturalHeight) {
        return { width: image.naturalWidth, height: image.naturalHeight };
      }
      return null;
    }
    if (liveCaptureDims?.width && liveCaptureDims?.height) return liveCaptureDims;
    if (res?.width && res?.height) return { width: res.width, height: res.height };
    return null;
  }

  function formatTimestamp(iso, compact = false) {
    if (!iso) return "—";
    const cleaned = String(iso).replace("T", " ").replace(/\.\d+$/, "");
    if (compact && cleaned.length >= 19) return cleaned.slice(5, 19);
    return cleaned;
  }

  function notifyToast(title, message, type = "success") {
    if (window.consoleBus?.showToast) {
      window.consoleBus.showToast(title, message, type);
    }
  }

  async function readJson(path, options) {
    const response = await consoleFetch(path, options);
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok || data.ok === false) throw new Error(data.error || "检测服务暂不可用");
    return data;
  }

  function api(path = "", body, signal) {
    const options = { signal };
    if (body !== undefined) {
      Object.assign(options, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }
    return readJson("/api/inspection" + path, options);
  }

  function templateSummary(id = settings?.active_template) {
    return settings?.templates?.find((t) => t.id === id);
  }

  function templateExists(templateId) {
    return Boolean(templateId && templateSummary(templateId));
  }

  function missingCompareTemplateName() {
    const res = activeResult();
    if (viewMode === "compare" && res?.template_id && !templateExists(res.template_id)) {
      return res.template_name || res.template_id;
    }
    return "";
  }

  function currentTemplateId() {
    if (!settings) return "";
    const res = activeResult();
    if (viewMode === "compare" && res?.template_id) {
      return templateExists(res.template_id) ? res.template_id : "";
    }
    if (settings.active_template) return settings.active_template;
    if (res?.template_id && templateExists(res.template_id)) return res.template_id;
    return "";
  }

  function canOpenTemplateMode() {
    const template = templateSummary(settings?.active_template || activeResult()?.template_id);
    return Boolean(template && !template.builtin);
  }

  function canOpenCompareMode() {
    // Deleted samples still have a findings table. The debug template never has a reference.
    const id = activeResult()?.template_id || settings?.active_template;
    return Boolean(id && !templateSummary(id)?.builtin);
  }

  function hasReferenceContours() {
    const res = activeResult();
    const pid = activePipeId();
    return Boolean(res?.pipe_id === pid &&
      (res.findings || []).some((f) => f.reference_contours?.length || f.kind === "missing"));
  }

  // reference_center is already projected onto the published sample, including
  // its cut and any wall correction. Use one inverse rigid motion for the whole
  // view so actual hole deviations and unmatched defects remain visible.
  function comparisonPose(res, template) {
    if (!res || !template || res.template_id !== template.id || res.pipe_id !== activePipeId() ||
        !res.alignment || typeof res.alignment.flipped !== "boolean" ||
        res.status === "pending" || res.status === "mismatch" || res.failure_kind === "mismatch" ||
        ["template_mismatch", "wrong_template", "ambiguous_pose"].includes(res.reason_code)) return null;
    const flipped = res.alignment.flipped;
    const holes = new Map(template.holes.map(h => [h.index, h]));
    const paired = new Set();
    const xs = [], ys = [];
    const valid = p => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]);
    for (const f of res.findings || []) {
      const h = holes.get(f.template_index);
      if (!h || paired.has(h.index) || !valid(h.center) || !valid(f.center) ||
          isReferenceOnlyFinding(f) || surfaceDefectPalette[f.kind] || f.kind === "extra" ||
          ["unaligned", "ambiguous", "extra", "out_of_range"].includes(f.suspect_kind)) continue;
      const point = valid(f.reference_center) ? f.reference_center : f.center;
      const x = point[0] / res.width, y = point[1] / res.height;
      const dx = h.center[0] / template.width - (flipped ? 1 - x : x);
      // Unwrap all offsets around the first pair before taking their median.
      xs.push(dx - Math.round(dx - (xs[0] || 0)));
      ys.push(h.center[1] / template.height - (flipped ? 1 - y : y));
      paired.add(h.index);
    }
    if (!paired.size) return null;
    function median(values) {
      values.sort((a, b) => a - b);
      const mid = Math.floor(values.length / 2);
      return (values[mid] + values[Math.floor((values.length - 1) / 2)]) / 2;
    }
    const dx = median(xs);
    return { flipped, dx: dx - Math.round(dx), dy: median(ys), count: paired.size };
  }

  function refreshComparison() {
    const res = activeResult();
    const ready = viewMode === "compare" && !image.hidden && !templateImage.hidden &&
      res?.width === image.naturalWidth && res?.height === image.naturalHeight &&
      templateDetail?.id === templateLoadedId && templateDetail?.id === currentTemplateId() &&
      templateDetail?.width === templateImage.naturalWidth && templateDetail?.height === templateImage.naturalHeight;
    const pose = ready ? comparisonPose(res, templateDetail) : null;
    const enabled = pose && alignCurrent.checked;
    alignWrap.hidden = !pose;
    templateFlipWrap.hidden = !pose?.flipped || Boolean(enabled);
    alignmentStatus.hidden = !ready || !res?.status || res.status === "pending";
    alignmentStatus.dataset.aligned = String(Boolean(enabled));
    alignmentStatus.textContent = !pose ? "未匹配 · 原图" : !enabled ? "原图" :
      `${pose.count < templateDetail.holes.length ? "部分匹配 · " : ""}已对齐 ${pose.count}/${templateDetail.holes.length}`;
    if (enabled && comparison?.result === res && comparison.template === templateDetail &&
        comparison.src === image.src) return;
    if (!enabled && !comparison) return;
    comparison = enabled ? { ...pose, result: res, template: templateDetail, src: image.src } : null;
    image.parentElement.classList.toggle("compare-aligned", Boolean(comparison));
    alignedSurface.hidden = !comparison;
    if (comparison) {
      const { width, height } = res;
      alignedSurface.width = width;
      alignedSurface.height = height;
      const ctx = alignedSurface.getContext("2d");
      const dx = Math.round(comparison.dx * width);
      comparison.dx = dx / width;
      // Circumference wraps. Axial movement is handled by layout margins so
      // neither end is clipped and nothing from the tail appears at the head.
      ctx.translate(dx, 0);
      if (comparison.flipped) {
        ctx.translate(width, height);
        ctx.scale(-1, -1);
      }
      ctx.drawImage(image, 0, 0);
      if (dx) ctx.drawImage(image, (comparison.flipped ? 1 : -1) * Math.sign(dx) * width, 0);
    } else {
      alignedSurface.width = alignedSurface.height = 0;
    }
    sizeImages();
    drawOverlay();
    drawTemplateOverlay();
  }

  function comparePoint([x, y], wrap = true) {
    const { width, height } = comparison.result;
    const u = (comparison.flipped ? width - x : x) + comparison.dx * width;
    return [wrap ? (u % width + width) % width : u, comparison.flipped ? height - y : y];
  }

  function compareFinding(finding) {
    if (!comparison) return finding;
    const wrap = !isWideSurfaceFinding(finding);
    const map = polygons => polygons?.map(poly => poly.map(point => comparePoint(point, wrap)));
    return { ...finding, center: comparePoint(finding.center), contours: map(finding.contours),
      reference_center: finding.reference_center && comparePoint(finding.reference_center),
      reference_contours: map(finding.reference_contours) };
  }

  function isTemplateFlipped() {
    const res = activeResult();
    return viewMode === "compare" && !templateFlipWrap.hidden && Boolean(res?.alignment?.flipped) && templateFollowFlip.checked;
  }

  function applyHistoryCollapsed() {
    workspace.classList.toggle("history-collapsed", historyCollapsed);
    historyExpandBtn.hidden = !historyCollapsed;
    try { localStorage.setItem(COLLAPSE_STORAGE_KEY, historyCollapsed ? "1" : "0"); }
    catch { /* ignore storage errors */ }
    requestAnimationFrame(() => {
      sizeImages();
      drawOverlay();
      drawTemplateOverlay();
    });
  }

  function updateLineState() {
    if (!settings) return;
    let text = "流水线已停止";
    let warn = false;
    let sample = false;
    if (sampleCapture?.active) {
      text = "模板采图中 · 等待触发";
      sample = true;
    } else if (settings.enabled) {
      if (captureMode === "acquisition") {
        text = "运行中 · 等待触发";
      } else {
        text = "运行中 · 采集未启";
        warn = true;
      }
    } else if (captureMode === "acquisition") {
      text = "已停止 · 外部采集中";
    }
    lineState.textContent = text;
    lineState.dataset.enabled = String(settings.enabled);
    lineState.dataset.sample = String(sample);
    lineState.dataset.warn = String(warn);
    if (inspectionTabDot) inspectionTabDot.hidden = !settings.enabled && !sample;
  }

  function canEnrollCurrentLive() {
    return Boolean(!historyMode && livePipeId && !livePipeId.startsWith("incomplete_") && !image.hidden);
  }

  function canEnrollCurrentHistory() {
    return Boolean(
      historyMode &&
      historyRecord &&
      !historyRecord.showReplay &&
      !historyLoading &&
      !historyDetailError &&
      historyRecord.has_image &&
      historyRecord.complete !== false,
    );
  }

  function historyEnrollDisabledReason() {
    if (historyRecord?.showReplay) return "调试结果不归档，请切回原记录后录入模板";
    if (settings?.enabled) return "请先停止流水线检测后再录入模板";
    if (sampleCapture?.active) return "正在等待采集样管，请先完成或取消采集";
    if (historyLoading) return "正在读取历史检测记录";
    if (historyDetailError) return "历史检测记录读取失败，无法录入为模板";
    if (!historyRecord?.has_image) return "该历史记录未保存展开图，无法录入为模板";
    if (historyRecord?.complete === false) return "该历史记录四路采集不完整，不能录入为模板";
    return "请选择包含完整展开图的历史记录";
  }

  function isEnrollTargetValid() {
    if (!enrollTarget) return false;
    if (enrollTarget.source === "history") {
      return canEnrollCurrentHistory() && selectedHistoryId === enrollTarget.folderName;
    }
    return canEnrollCurrentLive() && livePipeId === enrollTarget.pipeId;
  }

  function renderSampleCapturePanel() {
    if (!enrollSection) return;
    const active = Boolean(sampleCapture?.active);
    const statusKind = sampleCapture?.status || "idle";
    const capturedReady = !active && statusKind === "captured" &&
      !historyMode && Boolean(livePipeId) && livePipeId === sampleCapture?.pipe_id;

    if (active) {
      if (enrollSection.dataset.state !== "waiting") enrollSection.open = true;
      enrollSection.dataset.state = "waiting";
      enrollStateBadge.textContent = "等待样管过线";
      enrollStateBadge.dataset.tone = "waiting";
      enrollStateBadge.hidden = false;
      sampleCaptureBox.hidden = false;
      sampleCaptureBox.dataset.tone = "waiting";
      sampleBoxTitle.textContent = sampleCapture.calibrating ? "圆管标定采集中…" : "等待合格样管过线…";
      sampleBoxDetail.textContent = sampleCapture.calibrating
        ? "达到指定组数会自动停采。取消采集会保留本轮已采集的数据。"
        : "四台相机已进入光电触发等待，请送入一根合格样管；生成展开图后将自动停采并显示供确认。";
      sampleRetryBtn.hidden = true;
      sampleCancelBtn.textContent = "取消采集";
    } else if (statusKind === "failed") {
      if (enrollSection.dataset.state !== "failed") enrollSection.open = true;
      enrollSection.dataset.state = "failed";
      enrollStateBadge.textContent = "采集未完成";
      enrollStateBadge.dataset.tone = "error";
      enrollStateBadge.hidden = false;
      sampleCaptureBox.hidden = false;
      sampleCaptureBox.dataset.tone = "error";
      sampleBoxTitle.textContent = "样管采集未完成";
      sampleBoxDetail.textContent = sampleCapture.error || "样管未完整生成展开图，请检查相机或光电触发后重新采集。";
      sampleRetryBtn.hidden = false;
      sampleCancelBtn.textContent = "关闭";
    } else if (capturedReady) {
      enrollSection.dataset.state = "captured";
      enrollStateBadge.textContent = "待命名录入";
      enrollStateBadge.dataset.tone = "ready";
      enrollStateBadge.hidden = false;
      sampleCaptureBox.hidden = true;
    } else {
      enrollSection.dataset.state = "idle";
      enrollStateBadge.hidden = true;
      sampleCaptureBox.hidden = true;
    }
  }

  function applySampleCaptureState(nextSample) {
    if (!nextSample || typeof nextSample !== "object") return;
    sampleCapture = {
      active: Boolean(nextSample.active),
      calibrating: Boolean(nextSample.calibrating),
      status: String(nextSample.status || (nextSample.active ? "waiting" : "idle")),
      pipe_id: String(nextSample.pipe_id || ""),
      error: String(nextSample.error || ""),
    };
    renderSampleCapturePanel();
  }

  function closeEnrollForm() {
    enrollTarget = null;
    form.hidden = true;
    form.reset();
    if (enrollSourceNote) {
      enrollSourceNote.textContent = "";
      enrollSourceNote.hidden = true;
    }
    if (recaptureSampleBtn) recaptureSampleBtn.hidden = true;
    updateControls();
  }

  function openEnrollForm(target) {
    if (!target) return;
    enrollSection.open = true;
    deleteConfirm.hidden = true;
    enrollTarget = target;
    if (target.source === "history") {
      enrollSourceTag.dataset.source = "history";
      enrollSourceTag.textContent = "历史记录";
      enrollSourceId.textContent = target.pipeId;
      enrollSourceId.title = target.pipeId;
      enrollSourceNote.textContent = "请确认样管合格。联动标定时可用旧批次的四路原图重新展开，不修改原记录。";
      enrollSourceNote.hidden = false;
      recaptureSampleBtn.hidden = true;
    } else if (target.captured) {
      enrollSourceTag.dataset.source = "captured";
      enrollSourceTag.textContent = "已采新样管";
      enrollSourceId.textContent = target.pipeId;
      enrollSourceId.title = target.pipeId;
      enrollSourceNote.textContent = "已停止采集。请确认样管合格、展开完整，再选择标定联动方式。";
      enrollSourceNote.hidden = false;
      recaptureSampleBtn.hidden = false;
    } else {
      enrollSourceTag.dataset.source = "live";
      enrollSourceTag.textContent = "当前样管";
      enrollSourceId.textContent = target.pipeId;
      enrollSourceId.title = target.pipeId;
      enrollSourceNote.textContent = "";
      enrollSourceNote.hidden = true;
      recaptureSampleBtn.hidden = false;
    }
    form.hidden = false;
    updateControls();
    const nameInput = form.elements.namedItem("name");
    if (nameInput && !nameInput.disabled) {
      nameInput.focus();
      nameInput.select();
    }
  }

  function readTolerances() {
    return Object.fromEntries(Array.from(new FormData(limits), ([key, value]) =>
      [key, Number(value) / (key === "shape_iou" ? 100 : 1)]));
  }

  function updateReplaySizes(spec) {
    if (!spec) return;
    const key = `${spec.width}x${spec.height}`;
    if (replaySize.dataset.current === key) return;
    const selected = replaySize.value;
    replaySize.dataset.current = key;
    replaySize.replaceChildren(new Option(`当前 ${spec.width} × ${spec.height}`, ""));
    for (const { label, width, height } of spec.presets || []) {
      const value = `${width}x${height}`;
      if (value !== key) replaySize.add(new Option(`${label} ${width} × ${height}`, value));
    }
    if (Array.from(replaySize.options).some((o) => o.value === selected)) replaySize.value = selected;
    updateReplayControls();
  }

  function updateReplayControls() {
    replayBar.hidden = !isAdmin() || !historyRecord;
    if (replayBar.hidden) return;
    const { replay, showReplay, replay_blocked: unavailable } = historyRecord;
    const template = templateSummary();
    const blocked = unavailable || settings?.error || (
      (settings?.enabled || sampleCapture?.active || captureMode === "acquisition") ? "请先停止流水线和采集" :
      settings?.recording ? "请先完成模板录入" : !template ? "请先选择检测模板" : ""
    );
    replaySize.disabled = replayBtn.disabled = Boolean(blocked || busy || historyDeleting);
    replayBtn.textContent = replayPending === historyRecord ? "正在展开并检测…" : "重新展开并检测";
    replaySwitch.hidden = !replay;
    let hint = template?.builtin ? "使用默认调试模板，不覆盖原记录" : "使用右侧模板和公差，无需保存公差，不覆盖原记录";
    let changed = false;
    if (replay) {
      const { result, unwrap_ms, tolerances } = replay;
      const label = (name, res) => {
        const count = res.hole_count != null ? ` ${res.hole_count} 孔` : "";
        return `${name} · ${statusLabels[res.status] || "未知"}${count}`;
      };
      originalBtn.textContent = label("原记录", historyRecord.result);
      trialBtn.textContent = label("调试结果", result);
      originalBtn.title = historyRecord.result.reason || "";
      trialBtn.title = result.reason || "";
      originalBtn.setAttribute("aria-pressed", String(!showReplay));
      trialBtn.setAttribute("aria-pressed", String(Boolean(showReplay)));
      const size = replaySize.value || replaySize.dataset.current;
      changed = result.template_id !== template?.id || (size && size !== `${result.width}x${result.height}`) ||
        (!template?.builtin && Object.entries(readTolerances()).some(([key, value]) => value !== tolerances[key]));
      hint = changed ? "参数已改动，请重新展开并检测" : `展开 ${Math.round(unwrap_ms)} ms · 仅本次预览`;
    }
    const incomplete = showReplay && (replay.result.failure_kind === "error" || replay.result.hole_count == null);
    const warning = blocked || historyRecord.replayError || (incomplete ? `未完成检测，不能覆盖：${replay.result.reason}` : "");
    applyReplayBtn.hidden = !showReplay;
    applyReplayBtn.disabled = !showReplay || busy || historyDeleting || image.hidden || viewMode === "template" ||
      Boolean(warning || changed || !replay?.replay_id);
    replayHint.dataset.warn = String(!replayPending && Boolean(warning || changed));
    replayHint.textContent = replayPending
      ? (replayPending === historyRecord ? `正在用「${template?.name}」处理四路原图…` : "正在调试其他批次…")
      : warning || hint;
  }

  function showHistoryTrial(show) {
    if (!historyRecord?.replay) return;
    historyRecord.showReplay = show;
    closeEnrollForm();
    if (pendingDeleteSource === "banner") closeHistoryDeleteConfirm();
    if (viewMode === "template" || (viewMode === "compare" && !canOpenCompareMode())) setViewMode("current");
    renderCurrentSurface({ preservePosition: true });
  }

  async function replayHistory() {
    const source = historyRecord;
    if (!isAdmin() || !source || replayBtn.disabled || replayPending) return;
    if (!limits.checkValidity()) {
      limits.closest("details").open = true;
      limits.reportValidity();
      return;
    }
    const [width, height] = replaySize.value.split("x").map(Number);
    const request = {
      folder_name: source.folder_name, captured_at: source.captured_at,
      unwrap_size: replaySize.value ? { width, height } : undefined,
      tolerances: templateSummary()?.builtin ? undefined : readTolerances(),
    };
    replayPending = source;
    source.replayError = "";
    busy = true;
    updateControls();
    try {
      const data = await api("/history/replay", request);
      // Navigation or a change of output directory invalidates even a same-named batch.
      if (!isAdmin() || historyRecord !== source) return;
      source.replay = data.replay;
      showHistoryTrial(true);
    } catch (err) {
      if (historyRecord === source) {
        source.replayError = `调试失败：${err.message}`;
        notifyToast("重新展开并检测失败", err.message, "error");
      }
    } finally {
      replayPending = null;
      busy = false;
      updateControls();
    }
  }

  function promptApplyReplay() {
    if (applyReplayBtn.disabled || !historyRecord?.showReplay) return;
    const { replay, result, pipe_id } = historyRecord;
    const describe = (field, res) => {
      const parts = [statusLabels[res.status], res.template_name && `模板「${res.template_name}」`,
        res.hole_count != null && `${res.hole_count} 孔`, res.width && res.height && `${res.width} × ${res.height}`];
      field.textContent = parts.filter(Boolean).join(" · ");
      field.dataset.status = res.status;
    };
    byId("pipeHistoryApplyBatch").textContent = pipe_id;
    describe(byId("pipeHistoryApplyOld"), result);
    describe(byId("pipeHistoryApplyNew"), replay.result);
    applyDialog.dataset.replayId = replay.replay_id;
    applyDialog.showModal();
  }

  async function applyHistoryReplay() {
    const source = historyRecord;
    if (busy) return;
    if (!source?.showReplay || source.replay.replay_id !== applyDialog.dataset.replayId || applyReplayBtn.disabled) {
      applyDialog.close();
      notifyToast("未覆盖原判定", "当前记录或调试参数已变化，请重新核对。", "warn");
      return;
    }
    busy = applyConfirm.disabled = applyCancel.disabled = true;
    applyConfirm.textContent = "正在覆盖…";
    applyDialog.oncancel = (event) => event.preventDefault();
    updateControls();
    try {
      const { record } = await api("/history/replay/apply", {
        folder_name: source.folder_name, replay_id: source.replay.replay_id, confirmed: true,
      });
      if (historyRecord === source) {
        historyRecord = record;
        selectedHistoryId = record.folder_name;
        renderCurrentSurface({ preservePosition: true });
      }
      void refreshHistory({ silent: true, forceRender: true });
      window.dispatchEvent(new CustomEvent("inspection:history-updated", { detail: { pipe_id: record.pipe_id } }));
      void window.consoleBus?.pollStateNow?.();
      notifyToast("已覆盖原判定", `${record.pipe_id} · ${statusLabels[record.result.status]}，原记录已备份至批次目录。`);
    } catch (err) {
      notifyToast("覆盖原判定失败", err.message, "error");
    } finally {
      busy = applyConfirm.disabled = applyCancel.disabled = false;
      applyConfirm.textContent = "确认覆盖";
      applyDialog.oncancel = null;
      applyDialog.close();
      updateControls();
    }
  }

  function updateHistoryBanner() {
    historyModeBadge.dataset.mode = historyMode ? "history" : "live";
    historyModeBadge.textContent = historyRecord?.showReplay ? "参数调试" : historyMode ? "历史回看" : "实时跟踪";
    historyReturnLiveBtn.hidden = !historyMode;
    historyReturnLiveBtn.textContent = "返回实时检测";

    historyBanner.hidden = !historyMode;
    verdictSourceBadge.hidden = !historyMode;
    historyLimitsHint.hidden = !historyMode || Boolean(templateSummary()?.builtin);
    if (!historyMode) return;

    updateReplayControls();
    historyBannerTag.textContent = historyModeBadge.textContent;
    verdictSourceBadge.textContent = historyRecord?.showReplay ? "调试结果" : "历史记录";
    const pid = activePipeId();
    const res = activeResult();
    const summaryItem = historyItems.find((item) => item.folder_name === selectedHistoryId);
    historyBannerText.textContent = pid || selectedHistoryId;

    const metaParts = [];
    const captured = historyRecord?.captured_at || summaryItem?.captured_at;
    if (captured) metaParts.push(formatTimestamp(captured));
    const catDir = historyRecord?.category_dir || summaryItem?.category_dir;
    if (historyRecord?.showReplay) metaParts.push("仅预览，不计入统计");
    else {
      if (res?.replay_override) metaParts.push("已用调试结果覆盖");
      if (isAdmin() && catDir) metaParts.push(`归类「${catDir}」`);
    }
    const tname = res?.template_name || summaryItem?.template_name;
    if (tname) metaParts.push(`模板「${tname}」`);
    const bname = res?.backend || summaryItem?.backend;
    if (isAdmin() && bname) metaParts.push(backendLabels[bname] || bname);
    historyBannerMeta.textContent = metaParts.join(" · ");

    const idx = historyItems.findIndex((item) => item.folder_name === selectedHistoryId);
    historyPrevBtn.disabled = idx <= 0;
    historyNextBtn.disabled = idx < 0 || idx >= historyItems.length - 1;
    historyOpenFolderBtn.disabled = !selectedHistoryId || historyDeleting;
    historyDeleteBtn.disabled = !selectedHistoryId || historyDeleting || Boolean(historyRecord?.showReplay) || Boolean(replayPending);
    historyBackToLiveBtn.textContent = "返回实时检测";
  }

  function updateTrainingButton() {
    const ready = viewMode !== "template" && !image.hidden && !historyDeleting &&
      (historyMode ? canEnrollCurrentHistory() : activeResult()?.status !== "pending");
    window.consoleBus.updateTrainingButton(trainingBtn,
      historyMode ? historyRecord?.folder_name : livePipeId,
      historyMode ? historyRecord?.captured_at : liveCapturedAt, ready,
      historyMode ? historyRecord?.training_label : "");
    if (historyRecord?.showReplay) trainingBtn.title = "请切回原记录后保存训练样本";
  }

  function updateControls() {
    updateTrainingButton();
    const sampleWaiting = Boolean(sampleCapture?.active);
    const locked = !settings || settings.enabled || busy || settings?.recording || sampleWaiting;
    byId("roundOpen").disabled = !isAdmin() || (locked && !sampleCapture?.calibrating);
    byId("roundOpen").title = settings?.enabled ? "请先停止流水线检测" : "单独标定、连续采集或同步录入圆管模板";
    const hasTemplate = Boolean(settings?.active_template);
    const isDebug = Boolean(templateSummary()?.builtin);
    const hasCurrentImage = !image.hidden;
    const hasTemplateImg = !templateImage.hidden;
    const canEnrollLive = canEnrollCurrentLive();
    const canEnrollHistory = canEnrollCurrentHistory();
    const canZoom = (viewMode === "current" && hasCurrentImage) ||
      (viewMode === "template" && hasTemplateImg) ||
      (viewMode === "compare" && (hasCurrentImage || hasTemplateImg));
    const res = activeResult();

    select.disabled = locked || (!isAdmin() && !settings.templates.some(t => !t.builtin));
    backend.disabled = locked || !isAdmin();
    viewTemplateBtn.disabled = !canOpenTemplateMode() || busy;
    compareTemplateBtn.disabled = !canOpenCompareMode() || busy;
    compareTemplateBtn.textContent = historyRecord?.showReplay ? "对比调试图" : `对比${resultSource()}`;
    debugTemplateHint.hidden = !isDebug;
    deleteTemplateBtn.disabled = confirmDeleteBtn.disabled = locked || !hasTemplate || isDebug;
    deleteTemplateBtn.title = isDebug ? "内置调试模板不可删除" : "";
    cancelDeleteBtn.disabled = busy;
    if (deleteTemplateBtn.disabled) deleteConfirm.hidden = true;
    if ((settings?.enabled || sampleWaiting) && !form.hidden) {
      enrollTarget = null;
      form.hidden = true;
      form.reset();
    }

    for (const control of limits.elements) control.disabled = locked || isDebug || !settings.tolerances || !hasTemplate;
    const formTargetReady = isEnrollTargetValid();
    if (!form.hidden && enrollTarget && !formTargetReady && !busy) {
      // Keep the form disabled until image finishes loading if target matches current pipe,
      // otherwise hide stale targets when navigating away.
      const stillSamePipe = enrollTarget.source === "history"
        ? (historyMode && selectedHistoryId === enrollTarget.folderName)
        : (!historyMode && livePipeId === enrollTarget.pipeId);
      if (!stillSamePipe) {
        enrollTarget = null;
        form.hidden = true;
      }
    }
    for (const control of form.elements) {
      if (control === recaptureSampleBtn) {
        control.disabled = locked;
      } else if (control.id === "pipeCancelTemplate") {
        control.disabled = busy;
      } else {
        control.disabled = locked || !formTargetReady;
      }
    }
    for (const button of zoomButtons) button.disabled = !canZoom;
    if (currentTabBtn) currentTabBtn.textContent = historyRecord?.showReplay ? "调试结果" : `${resultSource()}检测`;

    for (const button of modeButtons) {
      const mode = button.dataset.viewMode;
      if (mode === "template") button.disabled = !canOpenTemplateMode();
      else if (mode === "compare") button.disabled = !canOpenCompareMode();
      else button.disabled = false;
      button.classList.toggle("active", mode === viewMode);
      button.setAttribute("aria-selected", String(mode === viewMode));
    }

    if (sampleCaptureBtn) {
      sampleCaptureBtn.disabled = locked;
      sampleCaptureBtn.textContent = sampleWaiting ? "等待样管中…" : "采集新样管";
      sampleCaptureBtn.classList.toggle(
        "emphasize",
        Boolean(settings && !settings.templates.some((t) => !t.builtin) && !sampleWaiting && !settings.enabled),
      );
      sampleCaptureBtn.title = settings?.enabled
        ? "请先停止流水线检测后再采集样管"
        : "直接连接相机并等待光电触发采集一根合格样管，采完自动停采";
    }
    if (sampleRetryBtn) sampleRetryBtn.disabled = locked;
    if (sampleCancelBtn) sampleCancelBtn.disabled = busy;

    record.textContent = historyMode ? "录入该历史管" : "录入当前样管";
    record.disabled = locked || (historyMode ? !canEnrollHistory : !canEnrollLive);
    if (settings?.enabled) {
      record.title = "请先停止流水线检测后再录入模板";
    } else if (sampleWaiting) {
      record.title = "正在等待采集样管，请先完成或取消采集";
    } else if (historyMode) {
      record.title = canEnrollHistory ? "将该历史记录直接录入为检测模板" : historyEnrollDisabledReason();
    } else {
      record.title = canEnrollLive
        ? "将当前显示的展开图录入为检测模板"
        : "当前无可用展开图，请先点击「采集新样管」或在左侧选择历史记录";
    }

    if (historyEnrollBtn) {
      historyEnrollBtn.disabled = locked || !canEnrollHistory || historyDeleting;
      historyEnrollBtn.title = historyEnrollBtn.disabled
        ? historyEnrollDisabledReason()
        : "将该历史记录直接录入为检测模板";
    }

    const needsProductionTemplate = !isAdmin() && (!hasTemplate || isDebug);
    // Even an administrator's debug run must remain stoppable after the console locks.
    toggle.disabled = settings?.enabled ? busy : locked || !hasTemplate || needsProductionTemplate;
    if (sampleWaiting) {
      lineHint.textContent = "请送入一根合格样管，或在「模板录入」中取消采集。";
    } else if (settings?.enabled) {
      lineHint.textContent = isDebug ? "正在使用调试模板，请勿投入生产。" : "更换模板前，请先停止流水线检测。";
    } else if (settings && needsProductionTemplate) {
      lineHint.textContent = select.options.length > 1 ? "请先选择本批钢管的生产模板。" : "暂无生产模板，请展开「模板录入」添加样管。";
    } else {
      lineHint.textContent = "开启后自动连接相机，等待钢管通过。";
    }
    toggle.textContent = settings?.enabled ? "停止流水线检测" : "开启流水线检测";
    toggle.setAttribute("aria-pressed", String(Boolean(settings?.enabled)));

    currentRefToggleWrap.hidden = viewMode !== "current" || !hasReferenceContours();
    refreshComparison();
    renderSampleCapturePanel();
    updateLineState();
    updateHistoryBanner();
  }

  function updateViewerHeader() {
    const pid = activePipeId();
    const res = activeResult();
    const dims = activeDims();
    const tmplId = currentTemplateId();
    const tmplSummary = templateSummary(tmplId);
    const missingTmpl = missingCompareTemplateName();

    if (viewMode === "template") {
      viewerTitle.textContent = "模板展开图";
      if (templateDetail) {
        imageMeta.textContent = `模板「${templateDetail.name}」· ${templateDetail.pipe_id} · ${templateDetail.width} × ${templateDetail.height} · ${templateDetail.hole_count} 孔`;
      } else if (tmplSummary) {
        imageMeta.textContent = `模板「${tmplSummary.name}」· ${tmplSummary.pipe_id} · ${tmplSummary.hole_count} 孔`;
      } else {
        imageMeta.textContent = "未选择模板";
      }
    } else if (viewMode === "compare") {
      viewerTitle.textContent = `模板与${resultSource()}分割对比`;
      let tmplLabel = "未选择模板";
      if (templateDetail) tmplLabel = `模板「${templateDetail.name}」(${templateDetail.hole_count} 孔)`;
      else if (tmplSummary) tmplLabel = `模板「${tmplSummary.name}」(${tmplSummary.hole_count} 孔)`;
      else if (missingTmpl) tmplLabel = `原模板「${missingTmpl}」(已删除)`;
      const prefix = resultSource();
      const curLabel = pid ? `${prefix} ${pid}${res?.hole_count != null ? ` (${res.hole_count} 孔)` : ""}` : "暂无展开图";
      imageMeta.textContent = `${tmplLabel}  ⇄  ${curLabel}`;
    } else {
      viewerTitle.textContent = historyRecord?.showReplay ? "调试展开图" : historyMode ? "历史检测展开图" : "钢管展开图";
      const parts = [];
      if (pid) parts.push(pid);
      if (isAdmin() && dims) parts.push(`${dims.width} × ${dims.height}`);
      if (activeResult()?.round_calibration_label) parts.push(activeResult().round_calibration_label);
      if (historyMode && historyRecord?.captured_at) parts.push(formatTimestamp(historyRecord.captured_at));
      // History already carries its ID and time in the review banner.
      imageMeta.textContent = historyMode && !isAdmin() ? "" : parts.join(" · ");
    }

    if (templateDetail) {
      templatePaneTitle.textContent = `模板「${templateDetail.name}」`;
      templatePaneMeta.textContent = `${templateDetail.pipe_id} · ${templateDetail.hole_count} 孔`;
    } else if (tmplSummary) {
      templatePaneTitle.textContent = `模板「${tmplSummary.name}」`;
      templatePaneMeta.textContent = `${tmplSummary.pipe_id} · ${tmplSummary.hole_count} 孔`;
    } else if (missingTmpl) {
      templatePaneTitle.textContent = `原模板「${missingTmpl}」`;
      templatePaneMeta.textContent = "模板已删除";
    } else {
      templatePaneTitle.textContent = "模板分割";
      templatePaneMeta.textContent = "";
    }

    templatePaneTitle.title = templatePaneTitle.textContent;
    templatePaneMeta.title = templatePaneMeta.textContent;

    currentPaneTitle.textContent = `${resultSource()}分割`;
    const verdictTag = res?.pipe_id === pid && statusLabels[res.status] ? ` · ${statusLabels[res.status]}` : "";
    currentPaneMeta.textContent = pid ? `${pid}${verdictTag}` : "等待采图";
    currentPaneMeta.title = currentPaneMeta.textContent;
  }

  function showSettings(next, mode, nextSampleCapture) {
    settings = next;
    if (typeof mode === "string" && mode) captureMode = mode;
    if (nextSampleCapture !== undefined) applySampleCaptureState(nextSampleCapture);
    const previousLink = templateLink.value;
    while (templateLink.options.length > 2) templateLink.remove(2);
    for (const profile of settings.round_profiles || []) {
      templateLink.add(new Option(`关联已有标定：${profile.name}`, profile.id));
    }
    if ([...templateLink.options].some(o => o.value === previousLink)) templateLink.value = previousLink;
    select.replaceChildren(new Option("请选择模板", ""));
    select.options[0].disabled = !isAdmin();
    for (const template of settings.templates) {
      if (!isAdmin() && template.builtin) continue;
      const plan = settings.round_profiles?.find(p => p.id === template.round_profile_id);
      const linked = plan ? ` · ${plan.name}` : template.has_round_calibration ? " · 圆管标定" : "";
      const label = template.builtin ? `${template.name} · 全部非法` : `${template.name} · ${template.hole_count} 孔${linked}`;
      select.add(new Option(label, template.id));
    }
    select.value = !isAdmin() && templateSummary()?.builtin ? "" : settings.active_template;
    backend.value = settings.backend;
    // This package starts one verified inference backend per session.
    for (const option of backend.options) option.disabled = option.value !== settings.backend;
    for (const [key, value] of Object.entries(settings.tolerances || {})) {
      const input = limits.elements.namedItem(key);
      if (input) input.value = key === "shape_iou" ? Math.round(value * 1000) / 10 : value;
    }
    if (settings.classified_storage) {
      classifyStorageState = settings.classified_storage;
      renderClassifyStorageSettings();
      window.dispatchEvent(new CustomEvent("inspection:storage-updated", { detail: classifyStorageState }));
    }
    if ((viewMode === "template" && !canOpenTemplateMode()) || (viewMode === "compare" && !canOpenCompareMode())) {
      setViewMode("current");
    } else {
      updateViewerHeader();
      updateControls();
      if (viewMode !== "current") void ensureTemplateLoaded();
    }
  }

  function showStatus() {
    const pid = activePipeId();
    const res = activeResult();
    const activeErr = historyMode ? historyDetailError : (error || settings?.error);
    const kind = activeErr ? "error" : res?.status || "";
    const diagnostic = activeErr ? "error" : res?.failure_kind || kind;
    status.dataset.status = kind;

    let title = activeErr ? (historyMode ? "历史记录读取失败" : "操作失败") : statusLabels[kind];
    let detail = activeErr || "";

    if (historyMode && historyLoading) {
      status.dataset.status = "";
      title = "正在读取历史记录";
      detail = selectedHistoryId;
    } else if (!detail && res) {
      const counts = new Map();
      for (const finding of res.findings || []) {
        const label = findingLabel(finding);
        counts.set(label, (counts.get(label) || 0) + 1);
      }
      const found = Array.from(counts, ([label, count]) => `${label} ${count}`).join(" · ");
      const timing = Number.isFinite(res.after_last_frame_ms)
        ? `末帧至判定 ${Math.round(res.after_last_frame_ms)} ms`
        : (Number.isFinite(res.inspection_ms) ? `检测耗时 ${Math.round(res.inspection_ms)} ms` : "");
      const pose = res.alignment;
      const transform = Number.isFinite(pose?.rotation_deg) && Number.isFinite(pose?.axial_pct)
        ? `${pose.flipped ? "掉头" : "同向"}，转角 ${pose.rotation_deg.toFixed(1)}°，轴移 ${pose.axial_pct.toFixed(2)}%`
        : "";
      const timeTag = historyMode && historyRecord?.captured_at ? formatTimestamp(historyRecord.captured_at) : "";
      const tmplTag = res.template_name ? `模板 ${res.template_name}` : "";
      const offImage = res.pipe_id && res.pipe_id !== pid ? res.pipe_id : "";
      detail = [timeTag, offImage, tmplTag, found, res.reason, ...(isAdmin() ? [transform, timing] : [])].filter(Boolean).join(" · ");
    }

    if (!title && busy) title = busyLabel || "正在更新检测设置";
    if (!title && !historyMode && !activeErr) {
      if (sampleCapture?.active) {
        status.dataset.status = "sample-waiting";
        title = "等待采集模板样管";
        detail = "相机已就绪，请送入一根合格样管；生成展开图后将自动停采并显示供确认。";
      } else if (sampleCapture?.status === "failed") {
        status.dataset.status = "error";
        title = "样管采集未完成";
        detail = sampleCapture.error || "样管未完整生成展开图，请点击右侧「重新采集」。";
      } else if (sampleCapture?.status === "captured" && sampleCapture.pipe_id && livePipeId !== sampleCapture.pipe_id) {
        status.dataset.status = "sample-waiting";
        title = "正在生成样管展开图";
        detail = "样管采图已完成并已自动停采，正在发布展开图供确认…";
      } else if (sampleCapture?.status === "captured" && livePipeId && livePipeId === sampleCapture.pipe_id) {
        status.dataset.status = "sample-ready";
        title = "样管已采集，待命名录入";
        detail = "已自动停止采集，请确认展开图无误后在右侧输入模板名；不满意可点击「重新采集」。";
      }
    }
    if (!title && settings) {
      title = settings.enabled ? "等待下一根钢管" : "等待检测";
      if (!isAdmin()) {
        detail = settings.enabled ? "钢管通过后，判定结果将显示在这里。" : "开启检测后，系统会自动判定每根钢管。";
      } else if (templateSummary()?.builtin) {
        detail = "调试模式下，检出任何孔洞或表面异常均判为不通过。";
      } else if (!settings.active_template) {
        detail = "点击右侧「采集新样管」直接采集一根合格样管，或选择左侧历史记录录入模板。";
      }
    }
    verdict.textContent = title || "正在读取检测设置";
    verdictDetail.textContent = detail;
    verdictDetail.hidden = !detail;

    const showAction =
      !(historyMode && historyLoading) &&
      (kind === "fail" || kind === "error");
    if (showAction) {
      const actionMsg = (!activeErr && res?.action)
        ? String(res.action).trim()
        : fallbackActionFor(diagnostic, activeErr || res?.reason);
      verdictActionText.textContent = actionMsg;
      const inLatestStreak =
        !historyRecord?.showReplay &&
        diagnostic === "mismatch" &&
        latestMismatchStreak >= 2 &&
        (!historyMode || latestMismatchFolders.has(selectedHistoryId));
      if (inLatestStreak) {
        verdictActionNote.textContent = `提示：近期连续 ${latestMismatchStreak} 根未匹配，疑似已换产但未切换检测模板。`;
        verdictActionNote.hidden = false;
      } else {
        verdictActionNote.textContent = "";
        verdictActionNote.hidden = true;
      }
      verdictAction.hidden = !actionMsg;
    } else {
      verdictActionText.textContent = "";
      verdictActionNote.textContent = "";
      verdictActionNote.hidden = true;
      verdictAction.hidden = true;
    }
  }

  function fitScaleFor(container, imgEl) {
    if (imgEl.hidden || !imgEl.naturalWidth || !imgEl.naturalHeight) return null;
    if (container.clientWidth < 20 || container.clientHeight < 20) return null;
    const w = Math.max(40, container.clientWidth - 24);
    const h = Math.max(40, container.clientHeight - 24);
    return Math.min(w / imgEl.naturalWidth, h / (imgEl.naturalHeight * (1 + Math.abs(comparison?.dy || 0))), 1);
  }

  function activeFitScale() {
    const scales = [];
    if (viewMode !== "template") {
      const s = fitScaleFor(scroll, comparison ? templateImage : image);
      if (s !== null) scales.push(s);
    }
    if (viewMode !== "current") {
      const s = fitScaleFor(templateScroll, templateImage);
      if (s !== null) scales.push(s);
    }
    return scales.length ? Math.min(...scales) : 1;
  }

  function fitWidthScaleFor(container, imgEl) {
    if (imgEl.hidden || !imgEl.naturalWidth || !imgEl.naturalHeight) return null;
    if (container.clientWidth < 20) return null;
    // 扣除左右内边距与微调余量，保证小屏也能直接看全管宽且不出现横向滚动条。
    const w = Math.max(40, container.clientWidth - 28);
    return Math.min(w / imgEl.naturalWidth, 1);
  }

  function activeFitWidthScale() {
    const scales = [];
    if (viewMode !== "template") {
      const s = fitWidthScaleFor(scroll, comparison ? templateImage : image);
      if (s !== null) scales.push(s);
    }
    if (viewMode !== "current") {
      const s = fitWidthScaleFor(templateScroll, templateImage);
      if (s !== null) scales.push(s);
    }
    return scales.length ? Math.min(...scales) : 1;
  }

  function resetZoom() {
    zoomMode = "fit-width";
    zoom = null;
    scroll.scrollTo(0, 0);
    templateScroll.scrollTo(0, 0);
  }

  function currentScale() {
    if (zoomMode === "custom" && Number.isFinite(zoom)) return zoom;
    if (zoomMode === "actual") return 1;
    if (zoomMode === "fit-width") return activeFitWidthScale();
    return activeFitScale();
  }

  function sizeImages() {
    if (root.hidden) return;
    for (const button of zoomButtons) {
      if (["fit", "fit-width", "actual"].includes(button.dataset.zoom)) {
        button.setAttribute("aria-pressed", String(button.dataset.zoom === zoomMode));
      }
    }
    const scale = currentScale();
    const base = comparison ? templateImage : image;
    const displayWidth = Math.max(1, Math.floor(base.naturalWidth * scale));
    if (!image.hidden && image.naturalWidth) image.parentElement.style.width = `${displayWidth}px`;
    const shift = comparison ? comparison.dy * displayWidth * base.naturalHeight / base.naturalWidth : 0;
    alignedSurface.style.aspectRatio = comparison ? `${base.naturalWidth} / ${base.naturalHeight}` : "";
    image.parentElement.style.marginTop = templateImage.parentElement.style.marginBottom = `${Math.max(0, shift)}px`;
    templateImage.parentElement.style.marginTop = image.parentElement.style.marginBottom = `${Math.max(0, -shift)}px`;
    if (!templateImage.hidden && templateImage.naturalWidth) {
      templateImage.parentElement.style.width = `${Math.max(1, Math.floor(templateImage.naturalWidth * scale))}px`;
    }
  }

  function unwrapContours(contours, cx, width) {
    return (contours || []).map((polygon) => polygon.map(([x, y]) =>
      [cx + ((((x - cx + width / 2) % width) + width) % width) - width / 2, y]));
  }

  function drawPolygons(ctx, contours, shifts, strokeStyle, fillStyle, dashed, unit) {
    ctx.strokeStyle = strokeStyle;
    ctx.fillStyle = fillStyle;
    if (dashed) ctx.setLineDash([4 * unit, 3 * unit]);
    for (const shift of shifts) {
      for (const polygon of contours) {
        if (polygon.length < 3) continue;
        ctx.beginPath();
        ctx.moveTo(polygon[0][0] + shift, polygon[0][1]);
        for (const [x, y] of polygon.slice(1)) ctx.lineTo(x + shift, y);
        ctx.closePath();
        if (fillStyle) ctx.fill();
        ctx.stroke();
      }
    }
    if (dashed) ctx.setLineDash([]);
  }

  function drawLabel(ctx, text, cx, cy, width, height, unit, fillColor) {
    const textWidth = ctx.measureText(text).width;
    const x = Math.max(2 * unit, Math.min(width - textWidth - 3 * unit, cx + 10 * unit));
    const y = Math.min(height - 4 * unit, Math.max(11 * unit, cy));
    ctx.strokeStyle = "#081014";
    ctx.lineWidth = Math.max(2.5, 2.2 * unit);
    ctx.fillStyle = fillColor;
    ctx.strokeText(text, x, y);
    ctx.fillText(text, x, y);
  }

  function drawOverlay() {
    const res = activeResult();
    const pid = activePipeId();
    const { width, height, findings } = res || {};
    canvas.hidden = true;
    if (res?.pipe_id !== pid || image.hidden || !findings?.length ||
        image.naturalWidth !== width || image.naturalHeight !== height) return;
    const scale = Math.min(1, Math.sqrt(5000000 / (width * height)));
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const ctx = canvas.getContext("2d");
    ctx.scale(canvas.width / width, canvas.height / height);
    const unit = width / 500;
    const shifts = [-width, 0, width];
    ctx.font = `600 ${Math.max(13, 11 * unit)}px "Microsoft YaHei", sans-serif`;

    const drawRef = viewMode === "compare" ? showRefOverlay.checked : showCurrentRefOverlay.checked;
    const drawOrder = findings.map((_, idx) => idx).sort((a, b) => {
      const rank = (index) => {
        if (selectedCompareKey === `f:${index}`) return 3;
        const k = findings[index].kind;
        if (k === "ok") return 0;
        if (k === "review") return 1;
        return 2;
      };
      return rank(a) - rank(b) || a - b;
    });

    for (const idx of drawOrder) {
      const finding = compareFinding(findings[idx]);
      const [cx, cy] = finding.center;
      const ok = finding.kind === "ok";
      const review = finding.kind === "review";
      const unaligned = review && finding.suspect_kind === "unaligned";
      const mismatchHole = unaligned && res?.failure_kind === "mismatch";
      const refOnly = isReferenceOnlyFinding(finding);
      const key = `f:${idx}`;
      const highlighted = selectedCompareKey === key;

      if (drawRef && !refOnly && finding.reference_contours?.length && finding.reference_center) {
        const [rx] = finding.reference_center;
        const refContours = unwrapContours(finding.reference_contours, rx, width);
        ctx.lineWidth = Math.max(1.5, (highlighted ? 2.4 : 1.5) * unit);
        drawPolygons(ctx, refContours, shifts, "#4dd4ff", "#4dd4ff20", true, unit);
      }

      const surfaceStyle = surfaceDefectPalette[finding.kind] || null;
      const wideSurface = isWideSurfaceFinding(finding);
      const contours = wideSurface ? (finding.contours || []) : unwrapContours(finding.contours, cx, width);
      const drawShifts = wideSurface && !comparison ? [0] : shifts;
      const points = contours.flat();
      ctx.lineWidth = Math.max(1.5, (highlighted ? 2.6 : 1.6) * unit);
      if (!refOnly) {
        const stroke = surfaceStyle
          ? surfaceStyle.stroke
          : (ok ? "#60f2a7" : (mismatchHole ? "#9d94ff" : (review ? "#efc36c" : "#ff555f")));
        const fill = surfaceStyle
          ? surfaceStyle.fill
          : (ok ? "#19ba7060" : (mismatchHole ? "#9d94ff38" : (review ? "#efc36c38" : "#ff555f40")));
        drawPolygons(ctx, contours, drawShifts, stroke, fill, false, unit);
      } else if (review) {
        drawPolygons(ctx, contours, shifts, "#efc36c", "#efc36c1c", true, unit);
      }

      if ((!ok && !unaligned) || highlighted) {
        const margin = (highlighted ? 6 : 3) * unit;
        ctx.strokeStyle = highlighted
          ? "#ffe066"
          : (surfaceStyle
            ? surfaceStyle.stroke
            : (mismatchHole ? "#9d94ff" : (review ? "#efc36c" : "#ff555f")));
        ctx.lineWidth = Math.max(1.8, (highlighted ? 2.4 : 1.6) * unit);
        if (wideSurface && contours.length) {
          for (const poly of contours) {
            if (!poly.length) continue;
            const left = Math.min(...poly.map((p) => p[0])) - margin;
            const right = Math.max(...poly.map((p) => p[0])) + margin;
            const top = Math.max(0, Math.min(...poly.map((p) => p[1])) - margin);
            const bottom = Math.min(height, Math.max(...poly.map((p) => p[1])) + margin);
            for (const shift of drawShifts) {
              ctx.strokeRect(left + shift, top, Math.max(1, right - left), Math.max(1, bottom - top));
            }
          }
        } else {
          const left0 = (points.length ? Math.min(...points.map((p) => p[0])) : cx - 5 * unit) - margin;
          const right0 = (points.length ? Math.max(...points.map((p) => p[0])) : cx + 5 * unit) + margin;
          const top = (points.length ? Math.min(...points.map((p) => p[1])) : cy - 5 * unit) - margin;
          const bottom = (points.length ? Math.max(...points.map((p) => p[1])) : cy + 5 * unit) + margin;
          for (const shift of shifts) {
            const left = left0 + shift;
            const right = right0 + shift;
            if (right < 0 || left >= width) continue;
            if (refOnly) ctx.setLineDash([4 * unit, 3 * unit]);
            ctx.strokeRect(left, top, right - left, bottom - top);
            ctx.setLineDash([]);
          }
        }
      }

      const indexPrefix = finding.template_index ? `#${finding.template_index}` : "";
      if (unaligned) {
        const confTag = finding.low_confidence && Number.isFinite(finding.score)
          ? ` ${(finding.score * 100).toFixed(0)}%`
          : "";
        drawLabel(ctx, `#${idx + 1}${confTag}`, cx, cy, width, height, unit, mismatchHole ? "#c7c1ff" : "#f6d58f");
      } else if (review) {
        const confTag = finding.low_confidence && Number.isFinite(finding.score)
          ? `${(finding.score * 100).toFixed(1)}%`
          : "";
        const label = [indexPrefix, findingLabel(finding), confTag].filter(Boolean).join(" ");
        drawLabel(ctx, label, cx, cy, width, height, unit, "#f6d58f");
      } else if (!ok) {
        const label = [indexPrefix, findingLabel(finding)].filter(Boolean).join(" ");
        const labelColor = surfaceStyle ? surfaceStyle.label : "#ff878e";
        drawLabel(ctx, label, cx, cy, width, height, unit, labelColor);
      } else if ((viewMode === "compare" || res?.failure_kind === "review" || res?.failure_kind === "mismatch") && indexPrefix) {
        drawLabel(ctx, indexPrefix, cx, cy, width, height, unit, "#88f7be");
      }
    }
    canvas.hidden = false;
  }

  function drawTemplateOverlay() {
    templateCanvas.hidden = true;
    if (!templateDetail || templateImage.hidden || !templateDetail.holes?.length ||
        templateImage.naturalWidth !== templateDetail.width ||
        templateImage.naturalHeight !== templateDetail.height) {
      return;
    }
    const { width, height, holes } = templateDetail;
    const res = activeResult();
    const flipped = isTemplateFlipped();
    templateImage.classList.toggle("flipped-view", flipped);

    const scale = Math.min(1, Math.sqrt(5000000 / (width * height)));
    templateCanvas.width = Math.max(1, Math.round(width * scale));
    templateCanvas.height = Math.max(1, Math.round(height * scale));
    const ctx = templateCanvas.getContext("2d");
    ctx.scale(templateCanvas.width / width, templateCanvas.height / height);
    const unit = width / 500;
    const shifts = [-width, 0, width];
    ctx.font = `600 ${Math.max(13, 11 * unit)}px "Microsoft YaHei", sans-serif`;

    for (const hole of holes) {
      const rawCx = hole.center[0];
      const rawCy = hole.center[1];
      const cx = flipped ? width - rawCx : rawCx;
      const cy = flipped ? height - rawCy : rawCy;
      const rawContours = unwrapContours(hole.contours, rawCx, width);
      const contours = flipped
        ? rawContours.map((poly) => poly.map(([x, y]) => [width - x, height - y]))
        : rawContours;
      const key = viewMode === "template" ? `t:${hole.index}` : `ti:${hole.index}`;
      const highlighted = selectedCompareKey === key ||
        (viewMode === "compare" && selectedCompareKey.startsWith("f:") &&
          res?.findings?.[Number(selectedCompareKey.slice(2))]?.template_index === hole.index);

      ctx.lineWidth = Math.max(1.5, (highlighted ? 2.6 : 1.6) * unit);
      drawPolygons(ctx, contours, shifts, "#4dd4ff", "#4dd4ff38", false, unit);

      if (highlighted) {
        const points = contours.flat();
        const margin = 6 * unit;
        const left0 = (points.length ? Math.min(...points.map((p) => p[0])) : cx - 5 * unit) - margin;
        const right0 = (points.length ? Math.max(...points.map((p) => p[0])) : cx + 5 * unit) + margin;
        const top = (points.length ? Math.min(...points.map((p) => p[1])) : cy - 5 * unit) - margin;
        const bottom = (points.length ? Math.max(...points.map((p) => p[1])) : cy + 5 * unit) + margin;
        ctx.strokeStyle = "#ffe066";
        ctx.lineWidth = Math.max(2, 2.4 * unit);
        for (const shift of shifts) {
          const left = left0 + shift;
          const right = right0 + shift;
          if (right < 0 || left >= width) continue;
          ctx.strokeRect(left, top, right - left, bottom - top);
        }
      }

      drawLabel(ctx, `#${hole.index}`, cx, cy, width, height, unit, "#8ae6ff");
    }
    templateCanvas.hidden = false;
  }

  function scrollPaneTo(container, imgEl, cx, cy, imgWidth, imgHeight) {
    if (imgEl.hidden || !imgWidth || !imgHeight) return;
    const cur = currentScale();
    const minZoom = Math.min(1, Math.max(cur, 0.45));
    if (zoomMode === "fit" && cur < minZoom) {
      zoomMode = "custom";
      zoom = minZoom;
      sizeImages();
    }
    const stack = imgEl.parentElement;
    const displayW = stack.offsetWidth;
    const displayH = stack.offsetHeight;
    const targetX = (cx / imgWidth) * displayW - container.clientWidth / 2;
    const targetY = (cy / imgHeight) * displayH + (parseFloat(stack.style.marginTop) || 0) - container.clientHeight / 2;
    suppressSyncUntil = performance.now() + 650;
    container.scrollTo({
      left: Math.max(0, targetX),
      top: Math.max(0, targetY),
      behavior: "smooth",
    });
  }

  function renderCompareTable() {
    compareHead.replaceChildren();
    compareBody.replaceChildren();

    if (viewMode === "template") {
      if (!templateDetail?.holes?.length) {
        compareDrawer.hidden = true;
        return;
      }
      compareDrawer.hidden = false;
      compareDrawerTitle.textContent = `模板「${templateDetail.name}」分割孔洞明细`;
      compareDrawerSummary.textContent = `共 ${templateDetail.holes.length} 孔 · 点击行定位`;
      const headRow = document.createElement("tr");
      for (const label of ["孔号", "状态", "中心坐标 (px)", "分割面积 (px²)", "置信度"]) {
        const th = document.createElement("th");
        th.textContent = label;
        headRow.appendChild(th);
      }
      compareHead.appendChild(headRow);
      for (const hole of templateDetail.holes) {
        const key = `t:${hole.index}`;
        const tr = document.createElement("tr");
        if (selectedCompareKey === key) tr.classList.add("selected");
        const cells = [
          `#${hole.index}`,
          null,
          `(${Math.round(hole.center[0])}, ${Math.round(hole.center[1])})`,
          `${Math.round(hole.area)}`,
          `${(hole.score * 100).toFixed(1)}%`,
        ];
        cells.forEach((value, i) => {
          const td = document.createElement("td");
          if (i === 1) {
            const badge = document.createElement("span");
            badge.className = "compare-badge template";
            badge.textContent = "模板基准";
            td.appendChild(badge);
          } else {
            td.textContent = value;
          }
          tr.appendChild(td);
        });
        tr.addEventListener("click", () => {
          selectedCompareKey = key;
          renderCompareTable();
          drawTemplateOverlay();
          scrollPaneTo(templateScroll, templateImage, hole.center[0], hole.center[1],
            templateDetail.width, templateDetail.height);
        });
        compareBody.appendChild(tr);
      }
      return;
    }

    const res = activeResult();
    const pid = activePipeId();
    const findings = res?.pipe_id === pid ? (res.findings || []) : [];

    const isMismatch = res?.failure_kind === "mismatch";
    const okCount = findings.filter((f) => f.kind === "ok").length;
    const unalignedCount = isMismatch
      ? findings.filter((f) => f.kind === "review" && f.suspect_kind === "unaligned").length
      : 0;
    const reviewCount = findings.filter((f) => f.kind === "review").length - unalignedCount;
    const defectCount = findings.length - okCount - reviewCount - unalignedCount;
    const summaryCounts = (reviewCount > 0 || unalignedCount > 0)
      ? [
          okCount > 0 ? `合格 ${okCount}` : "",
          unalignedCount > 0 ? `未匹配已检出 ${unalignedCount}` : "",
          reviewCount > 0 ? `疑似异常 ${reviewCount}` : "",
          defectCount > 0 ? `异常 ${defectCount}` : "",
        ].filter(Boolean).join(" · ")
      : `合格 ${okCount} · 异常 ${defectCount}`;

    if (viewMode === "current") {
      if (!findings.length) {
        compareDrawer.hidden = true;
        compareDrawer.open = false;
        return;
      }
      compareDrawer.hidden = false;
      compareDrawerTitle.textContent = `${resultSource()}检测孔洞明细`;
      compareDrawerSummary.textContent = `${summaryCounts} · 点击行定位`;
    } else {
      // Compare mode
      if (!findings.length) {
        compareDrawer.hidden = false;
        compareDrawerTitle.textContent = `模板与${resultSource()}孔洞对比`;
        if (res?.failure_kind === "review" || isMismatch) {
          const legacyHint = res.hole_count > 0 ? "（该旧记录未保存分割轮廓）" : "";
          const prefix = isMismatch ? "模板不匹配" : "无法可靠判定";
          compareDrawerSummary.textContent = `${prefix}：${res.reason || ""}${legacyHint}`;
        } else {
          compareDrawerSummary.textContent = res?.failure_kind === "error"
            ? `检测失败：${res.reason || ""}`
            : "暂无分割对比数据";
        }
        return;
      }
      compareDrawer.hidden = false;
      compareDrawerTitle.textContent = `模板与${resultSource()}孔洞逐孔对比`;
      compareDrawerSummary.textContent = `${summaryCounts} · 点击行同步定位`;
    }

    const headRow = document.createElement("tr");
    for (const label of ["孔号", "判定", "模板面积", "检出面积 (偏差)", "形状重合", "位置偏差", "置信度"]) {
      const th = document.createElement("th");
      th.textContent = label;
      headRow.appendChild(th);
    }
    compareHead.appendChild(headRow);

    findings.forEach((finding, idx) => {
      const key = `f:${idx}`;
      const tr = document.createElement("tr");
      if (selectedCompareKey === key) tr.classList.add("selected");
      const ok = finding.kind === "ok";
      const review = finding.kind === "review";
      const surfaceStyle = surfaceDefectPalette[finding.kind] || null;
      const holeLabel = finding.template_index
        ? `#${finding.template_index}`
        : (surfaceStyle
          ? surfaceStyle.short
          : (finding.kind === "extra" || finding.suspect_kind === "extra"
            ? "新增"
            : (finding.suspect_kind === "ambiguous" ? "冲突" : `#${idx + 1}`)));
      const refArea = Number.isFinite(finding.reference_area) ? `${Math.round(finding.reference_area)} px²` : "—";
      let curArea = "—";
      if (Number.isFinite(finding.area)) {
        const diff = Number.isFinite(finding.area_diff_pct)
          ? ` (${finding.area_diff_pct >= 0 ? "+" : ""}${finding.area_diff_pct.toFixed(1)}%)`
          : "";
        curArea = `${Math.round(finding.area)} px²${diff}`;
      }
      const iouText = Number.isFinite(finding.shape_iou) ? `${(finding.shape_iou * 100).toFixed(1)}%` : "—";
      const posText = Number.isFinite(finding.position_diff_pct) ? `${finding.position_diff_pct.toFixed(2)}%` : "—";
      const scoreText = Number.isFinite(finding.score) ? `${(finding.score * 100).toFixed(1)}%` : "—";

      const cells = [holeLabel, null, refArea, curArea, iouText, posText, scoreText];
      cells.forEach((value, i) => {
        const td = document.createElement("td");
        if (i === 1) {
          const badge = document.createElement("span");
          const mismatchBadge = isMismatch && review && finding.suspect_kind === "unaligned";
          const badgeKind = surfaceStyle
            ? surfaceStyle.badge
            : (ok ? "ok" : (mismatchBadge ? "mismatch" : (review ? "review" : "defect")));
          badge.className = `compare-badge ${badgeKind}`;
          badge.textContent = findingLabel(finding);
          td.appendChild(badge);
        } else {
          td.textContent = value;
        }
        tr.appendChild(td);
      });
      tr.addEventListener("click", () => {
        selectedCompareKey = key;
        renderCompareTable();
        drawOverlay();
        drawTemplateOverlay();
        if (finding.center && res?.width && res?.height) {
          const [x, y] = comparison ? comparePoint(finding.center) : finding.center;
          scrollPaneTo(scroll, image, x, y, res.width, res.height);
          if (comparison && !finding.template_index) {
            scrollPaneTo(templateScroll, templateImage, x, y + comparison.dy * res.height, res.width, res.height);
          }
        }
        if (viewMode === "compare" && templateDetail && finding.template_index) {
          const thole = templateDetail.holes.find((h) => h.index === finding.template_index);
          if (thole) {
            const flipped = isTemplateFlipped();
            const tx = flipped ? templateDetail.width - thole.center[0] : thole.center[0];
            const ty = flipped ? templateDetail.height - thole.center[1] : thole.center[1];
            scrollPaneTo(templateScroll, templateImage, tx, ty, templateDetail.width, templateDetail.height);
          }
        }
      });
      compareBody.appendChild(tr);
    });
  }

  async function ensureTemplateLoaded(force = false) {
    if (viewMode === "compare" && !canOpenCompareMode()) {
      setViewMode("current");
      return;
    }
    const id = currentTemplateId();
    const missingTmpl = missingCompareTemplateName();
    if (!id) {
      templateDetail = null;
      templateLoadedId = "";
      templateImage.hidden = true;
      templateCanvas.hidden = true;
      templatePlaceholder.hidden = false;
      if (missingTmpl) {
        templatePlaceholder.querySelector("strong").textContent = `原模板「${missingTmpl}」已被删除`;
        templatePlaceholder.querySelector("p").textContent = "该历史记录对应的原模板图像已不存在；仍可在右侧与下方查看检测结果及孔洞明细。";
      } else {
        templatePlaceholder.querySelector("strong").textContent = "未选择模板";
        templatePlaceholder.querySelector("p").textContent = "请在右侧选择检测模板。";
      }
      updateViewerHeader();
      renderCompareTable();
      updateControls();
      return;
    }

    if (!force && templateDetail?.id === id && !templateImageError) {
      updateViewerHeader();
      if (templateDetail.surface_image && templateImage.complete && templateImage.naturalWidth) {
        templateImage.hidden = false;
        templatePlaceholder.hidden = true;
      }
      drawTemplateOverlay();
      renderCompareTable();
      sizeImages();
      updateControls();
      return;
    }

    templateLoadingId = id;
    templateImageError = false;
    if (templateLoadedId !== id) {
      templateImage.hidden = true;
      templateCanvas.hidden = true;
      templatePlaceholder.hidden = false;
      templatePlaceholder.querySelector("strong").textContent = "正在加载模板";
      templatePlaceholder.querySelector("p").textContent = "";
    }

    try {
      let detail = force ? null : templateCache.get(id);
      if (!detail) {
        const data = await api(`/templates/${encodeURIComponent(id)}`);
        detail = data.template;
        templateCache.set(id, detail);
      }
      if (templateLoadingId !== id) return;
      templateDetail = detail;
      updateViewerHeader();
      renderCompareTable();
      if (detail.surface_image && detail.image_url) {
        const url = new URL(detail.image_url, window.location.href);
        url.searchParams.set("id", id);
        if (templateLoadedId !== id || templateImage.hidden) {
          templateLoadedId = id;
          if (templateImage.src === url.href && templateImage.complete && templateImage.naturalWidth) {
            templateImage.hidden = false;
            templatePlaceholder.hidden = true;
            sizeImages();
            drawTemplateOverlay();
          } else {
            templateImage.src = url.href;
          }
        } else {
          drawTemplateOverlay();
          sizeImages();
        }
      } else {
        templateLoadedId = id;
        templateImage.hidden = true;
        templateCanvas.hidden = true;
        templatePlaceholder.hidden = false;
        templatePlaceholder.querySelector("strong").textContent = "该模板未保存展开原图";
        templatePlaceholder.querySelector("p").textContent = `模板「${detail.name}」包含 ${detail.hole_count} 个孔洞基准，可在下方查看孔洞明细。`;
      }
    } catch (err) {
      if (templateLoadingId !== id) return;
      templateDetail = null;
      templateImage.hidden = true;
      templateCanvas.hidden = true;
      templatePlaceholder.hidden = false;
      templatePlaceholder.querySelector("strong").textContent = "模板读取失败";
      templatePlaceholder.querySelector("p").textContent = err.message;
    } finally {
      updateControls();
    }
  }

  function setViewMode(nextMode) {
    if (nextMode === "template" && !canOpenTemplateMode()) return;
    if (nextMode === "compare" && !canOpenCompareMode()) return;
    if (nextMode !== viewMode) compareDrawer.open = false;
    viewMode = nextMode;
    selectedCompareKey = "";
    viewerStage.dataset.mode = viewMode;
    templatePane.hidden = viewMode === "current";
    currentPane.hidden = viewMode === "template";
    currentPaneBar.hidden = viewMode !== "compare";
    resetZoom();
    updateViewerHeader();
    updateControls();
    if (viewMode !== "current") void ensureTemplateLoaded();
    renderCompareTable();
    requestAnimationFrame(() => {
      sizeImages();
      drawOverlay();
      drawTemplateOverlay();
    });
  }

  function loadDisplayImage(url, loadingText, subText) {
    const token = ++imageLoadToken;
    image.dataset.loadToken = String(token);
    canvas.hidden = true;
    if (!url) {
      image.hidden = true;
      image.removeAttribute("src");
      placeholder.hidden = false;
      placeholder.querySelector("strong").textContent = loadingText;
      placeholder.querySelector("p").textContent = subText || "";
      updateControls();
      return;
    }
    const absoluteUrl = new URL(url, window.location.href).href;
    if (image.src === absoluteUrl && image.complete && image.naturalWidth > 0) {
      image.hidden = false;
      placeholder.hidden = true;
      sizeImages();
      updateControls();
      drawOverlay();
      return;
    }
    image.hidden = true;
    placeholder.hidden = false;
    placeholder.querySelector("strong").textContent = loadingText;
    placeholder.querySelector("p").textContent = subText || "";
    image.src = absoluteUrl;
    updateControls();
  }

  function renderCurrentSurface({ preservePosition = false } = {}) {
    selectedCompareKey = "";
    compareDrawer.open = false;
    // Keep the same part of a long tube in view when alternating original and trial.
    const keep = preservePosition && !image.hidden;
    const x = keep ? scroll.scrollLeft / Math.max(1, scroll.scrollWidth - scroll.clientWidth) : 0;
    const y = keep ? scroll.scrollTop / Math.max(1, scroll.scrollHeight - scroll.clientHeight) : 0;
    if (!keep && viewMode !== "template") resetZoom();
    if (historyMode) {
      if (historyLoading) {
        loadDisplayImage("", "正在读取历史检测记录", selectedHistoryId);
      } else if (historyDetailError) {
        loadDisplayImage("", "历史检测记录读取失败", historyDetailError);
      } else if (historyRecord) {
        const source = displayedHistory();
        if (source.image_url) {
          loadDisplayImage(source.image_url, `正在加载${resultSource()}展开图`, historyRecord.pipe_id);
          if (keep && image.hidden) {
            const token = imageLoadToken;
            image.addEventListener("load", () => {
              if (token !== imageLoadToken) return;
              scroll.scrollTo(x * (scroll.scrollWidth - scroll.clientWidth), y * (scroll.scrollHeight - scroll.clientHeight));
            }, { once: true });
          }
        } else {
          loadDisplayImage(
            "",
            "该历史记录无展开图",
            historyRecord.result?.reason || "该批次未生成可显示的展开图。",
          );
        }
      }
    } else {
      if (livePipeId && liveCaptureUrl) {
        const url = new URL(liveCaptureUrl, window.location.href);
        url.searchParams.set("pipe", livePipeId);
        loadDisplayImage(url.href, "正在加载展开图", livePipeId);
      } else if (sampleCapture?.status === "captured" && sampleCapture.pipe_id && livePipeId !== sampleCapture.pipe_id) {
        loadDisplayImage(
          "",
          "正在生成样管展开图",
          "样管采图已完成并已自动停采，正在发布展开图供确认…",
        );
      } else if (sampleCapture?.active) {
        loadDisplayImage(
          "",
          "等待合格样管过线",
          "请送入一根合格样管，采集完成后自动停采。",
        );
      } else if (settings?.enabled) {
        loadDisplayImage("", "等待钢管通过", "采集完成后，这里会显示钢管展开图。");
      } else if (settings && (!settings.active_template || (!isAdmin() && templateSummary()?.builtin))) {
        loadDisplayImage("", "未选择检测模板", isAdmin() ? "请选择或录入检测模板。" : lineHint.textContent);
      } else {
        loadDisplayImage("", "暂无展开图", "确认右侧模板后，点击「开启流水线检测」。");
      }
    }
    updateViewerHeader();
    showStatus();
    renderCompareTable();
    updateControls();
    if (viewMode !== "current") void ensureTemplateLoaded();
  }

  // ---------- History Panel Logic ----------

  function computeHistorySignature(total, filtered, counts, streak, items) {
    return JSON.stringify([
      total,
      filtered,
      counts.pass || 0,
      counts.fail || 0,
      streak || 0,
      items.map((it) => [
        it.folder_name,
        it.category_dir || "",
        it.pipe_id,
        it.status,
        it.template_name,
        it.matched_template_name || "",
        it.hole_count,
        it.review_count || 0,
        it.defect_count || 0,
        Boolean(it.has_image),
        it.reason,
        it.captured_at,
        it.inspected_at,
      ]),
    ]);
  }

  function updateBatchControls() {
    historyBatchBtn.setAttribute("aria-pressed", String(historyBatchMode));
    historyBatchBtn.disabled = historyDeleting || (historyTotal === 0 && !historyBatchMode);
    historyBatchBar.hidden = !historyBatchMode;
    if (!historyBatchMode) return;
    const visibleIds = historyItems.map((it) => it.folder_name);
    const visibleSelected = visibleIds.filter((id) => selectedBatchIds.has(id)).length;
    const totalSelected = selectedBatchIds.size;
    historySelectedCount.textContent = `已选 ${totalSelected} 条`;
    historySelectAll.disabled = !visibleIds.length || historyDeleting;
    historySelectAll.checked = visibleIds.length > 0 && visibleSelected === visibleIds.length;
    historySelectAll.indeterminate = visibleSelected > 0 && visibleSelected < visibleIds.length;
    historyBatchDeleteBtn.disabled = totalSelected === 0 || historyDeleting;
    historyBatchCancelBtn.disabled = historyDeleting;
  }

  function closeHistoryDeleteConfirm() {
    pendingDeleteFolders = [];
    pendingDeleteSource = "";
    historyDeleteConfirm.hidden = true;
    historyBannerDeleteConfirm.hidden = true;
  }

  function setHistoryBatchMode(enabled) {
    historyBatchMode = isAdmin() && Boolean(enabled);
    if (!historyBatchMode) {
      selectedBatchIds.clear();
      if (pendingDeleteSource === "panel") closeHistoryDeleteConfirm();
    }
    updateBatchControls();
    renderHistoryList();
  }

  function buildDeleteConfirmMessage(folderNames) {
    const idSet = new Set(folderNames);
    const pipeIds = new Set(folderNames);
    for (const item of historyItems) {
      if (idSet.has(item.folder_name) && item.pipe_id) pipeIds.add(item.pipe_id);
    }
    if (historyRecord && idSet.has(historyRecord.folder_name) && historyRecord.pipe_id) {
      pipeIds.add(historyRecord.pipe_id);
    }
    const touchesTemplate = Boolean(
      settings?.templates?.some((t) => pipeIds.has(t.pipe_id)),
    );
    const templateNote = touchesTemplate ? "（已录入的模板不受影响）" : "";
    if (folderNames.length === 1) {
      const target = folderNames[0];
      const item = historyItems.find((it) => it.folder_name === target);
      const label = item?.pipe_id || (historyRecord?.folder_name === target ? historyRecord.pipe_id : target);
      return `确认删除历史记录「${label}」？将同时删除该批次目录及图像文件，删除后不可恢复。${templateNote}`;
    }
    return `确认删除已选的 ${folderNames.length} 条历史记录？将同时删除对应批次目录及图像文件，删除后不可恢复。${templateNote}`;
  }

  function promptDeleteHistory(folderNames, source = "panel") {
    const names = Array.from(new Set((folderNames || []).filter(Boolean)));
    if (!names.length || historyDeleting) return;
    pendingDeleteFolders = names;
    pendingDeleteSource = source;
    const message = buildDeleteConfirmMessage(names);
    if (source === "banner") {
      historyDeleteConfirm.hidden = true;
      historyBannerDeleteText.textContent = message;
      historyBannerDeleteConfirm.hidden = false;
      historyBannerConfirmDeleteBtn.disabled = false;
      historyBannerCancelDeleteBtn.disabled = false;
    } else {
      historyBannerDeleteConfirm.hidden = true;
      historyDeleteConfirmText.textContent = message;
      historyDeleteConfirm.hidden = false;
      historyConfirmDeleteBtn.disabled = false;
      historyCancelDeleteBtn.disabled = false;
    }
  }

  async function executeDeleteHistory() {
    if (historyDeleting || !pendingDeleteFolders.length) return;
    const targets = [...pendingDeleteFolders];
    historyDeleting = true;
    historyConfirmDeleteBtn.disabled = true;
    historyCancelDeleteBtn.disabled = true;
    historyBannerConfirmDeleteBtn.disabled = true;
    historyBannerCancelDeleteBtn.disabled = true;
    updateBatchControls();
    updateHistoryBanner();

    const targetSet = new Set(targets);
    let nextFolderToView = "";
    const deletingCurrent = historyMode && targetSet.has(selectedHistoryId);
    if (deletingCurrent) {
      const curIdx = historyItems.findIndex((it) => it.folder_name === selectedHistoryId);
      const remaining = historyItems.filter((it) => !targetSet.has(it.folder_name));
      if (remaining.length) {
        const after = curIdx >= 0
          ? historyItems.slice(curIdx + 1).find((it) => !targetSet.has(it.folder_name))
          : null;
        const before = curIdx > 0
          ? [...historyItems.slice(0, curIdx)].reverse().find((it) => !targetSet.has(it.folder_name))
          : null;
        nextFolderToView = (after || before || remaining[0]).folder_name;
      }
    }

    try {
      const body = targets.length === 1
        ? { folder_name: targets[0] }
        : { folder_names: targets };
      const data = await api("/history/delete", body);
      const deleted = Array.isArray(data.deleted) ? data.deleted : [];
      const failed = Array.isArray(data.failed) ? data.failed : [];
      const deletedSet = new Set(deleted.map((d) => d.folder_name));
      for (const name of deletedSet) selectedBatchIds.delete(name);
      closeHistoryDeleteConfirm();

      if (failed.length && deleted.length) {
        notifyToast(
          "部分历史记录已删除",
          `已删除 ${deleted.length} 条，${failed.length} 条失败：${failed[0].error}`,
          "warn",
        );
      } else if (deleted.length === 1) {
        notifyToast("已删除历史记录", deleted[0].pipe_id || deleted[0].folder_name, "success");
      } else if (deleted.length > 1) {
        notifyToast("已删除历史记录", `共删除 ${deleted.length} 条记录及批次目录。`, "success");
      }

      lastHistorySignature = "";
      await refreshHistory({ silent: true, forceRender: true });
      window.dispatchEvent(new CustomEvent("inspection:history-updated"));
      if (historyBatchMode && historyTotal === 0) {
        historyBatchMode = false;
        selectedBatchIds.clear();
        updateBatchControls();
      }
      if (deletingCurrent && deletedSet.has(selectedHistoryId)) {
        if (nextFolderToView && historyItems.some((it) => it.folder_name === nextFolderToView)) {
          void selectHistoryRecord(nextFolderToView);
        } else {
          exitHistoryMode();
        }
      }
    } catch (err) {
      notifyToast("删除历史记录失败", err.message, "error");
    } finally {
      historyDeleting = false;
      historyConfirmDeleteBtn.disabled = false;
      historyCancelDeleteBtn.disabled = false;
      historyBannerConfirmDeleteBtn.disabled = false;
      historyBannerCancelDeleteBtn.disabled = false;
      updateBatchControls();
      updateHistoryBanner();
    }
  }

  function createTrashIconSvg() {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", "M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6");
    svg.appendChild(path);
    return svg;
  }

  function renderHistoryList() {
    const prevScrollTop = historyListEl.scrollTop;
    historyPassCount.textContent = String(historyCounts.pass || 0);
    historyFailCount.textContent = String(historyCounts.fail || 0);
    historyCount.textContent = historyFiltered !== historyTotal
      ? `${historyFiltered} / ${historyTotal} 条`
      : `${historyTotal} 条`;
    updateBatchControls();

    historyListEl.replaceChildren();
    if (historyListError) {
      const empty = document.createElement("div");
      empty.className = "inspection-history-empty";
      empty.textContent = `历史记录加载失败：${historyListError}`;
      historyListEl.appendChild(empty);
      return;
    }

    if (!historyItems.length) {
      const empty = document.createElement("div");
      empty.className = "inspection-history-empty";
      empty.textContent = historyTotal > 0
        ? "当前筛选条件下没有匹配的历史记录。"
        : "暂无已归档的历史检测记录。\n完成流水线检测后会自动显示在此处。";
      historyListEl.appendChild(empty);
      return;
    }

    const fragment = document.createDocumentFragment();
    for (const item of historyItems) {
      const card = document.createElement("div");
      card.className = "history-record-card";
      card.setAttribute("role", "option");
      card.tabIndex = 0;
      card.dataset.folder = item.folder_name;
      card.dataset.status = item.status || "fail";

      const isSelected = historyMode && selectedHistoryId === item.folder_name;
      const isLiveLatest = Boolean(livePipeId && item.pipe_id === livePipeId);
      const isChecked = historyBatchMode && selectedBatchIds.has(item.folder_name);
      card.classList.toggle("selected", isSelected);
      card.classList.toggle("live-current", !historyMode && isLiveLatest);
      card.classList.toggle("batch-checked", isChecked);
      card.setAttribute("aria-selected", String(historyBatchMode ? isChecked : isSelected));

      const top = document.createElement("div");
      top.className = "history-card-top";
      if (historyBatchMode) {
        const check = document.createElement("input");
        check.type = "checkbox";
        check.className = "history-card-check";
        check.checked = isChecked;
        check.setAttribute("aria-label", `选择 ${item.pipe_id}`);
        check.addEventListener("click", (event) => {
          event.stopPropagation();
          if (check.checked) selectedBatchIds.add(item.folder_name);
          else selectedBatchIds.delete(item.folder_name);
          card.classList.toggle("batch-checked", check.checked);
          card.setAttribute("aria-selected", String(check.checked));
          updateBatchControls();
        });
        top.appendChild(check);
      }

      const idSpan = document.createElement("span");
      idSpan.className = "history-card-id";
      idSpan.textContent = item.pipe_id;
      idSpan.title = item.category_dir ? `${item.category_dir}/${item.pipe_id}` : item.pipe_id;

      const topRight = document.createElement("div");
      topRight.className = "history-card-top-right";

      const pill = document.createElement("span");
      const pillClass = historyPillLabels[item.status] ? item.status : "fail";
      pill.className = `history-status-pill ${pillClass}`;
      pill.textContent = historyPillLabels[pillClass];
      topRight.appendChild(pill);

      if (isAdmin() && !historyBatchMode) {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "history-card-delete-btn";
        delBtn.title = `删除 ${item.pipe_id}`;
        delBtn.setAttribute("aria-label", `删除历史记录 ${item.pipe_id}`);
        delBtn.appendChild(createTrashIconSvg());
        delBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          promptDeleteHistory([item.folder_name], "panel");
        });
        topRight.appendChild(delBtn);
      }

      top.append(idSpan, topRight);

      const meta = document.createElement("div");
      meta.className = "history-card-meta";

      const timeSpan = document.createElement("span");
      timeSpan.textContent = formatTimestamp(item.captured_at, true);
      meta.appendChild(timeSpan);

      if (item.template_name) {
        const tmplSpan = document.createElement("span");
        tmplSpan.textContent = `模板 ${item.template_name}`;
        meta.appendChild(tmplSpan);
      }

      if (item.defect_count > 0) {
        const defSpan = document.createElement("span");
        defSpan.className = "history-card-defect";
        defSpan.textContent = `异常 ${item.defect_count}`;
        meta.appendChild(defSpan);
      } else if (Number.isFinite(item.hole_count)) {
        const holeSpan = document.createElement("span");
        holeSpan.textContent = `${item.hole_count} 孔`;
        meta.appendChild(holeSpan);
      }

      if (item.matched_template_name) {
        const matchSpan = document.createElement("span");
        matchSpan.className = "history-card-mismatch";
        matchSpan.textContent = `疑似模板 ${item.matched_template_name}`;
        meta.appendChild(matchSpan);
      }

      if (item.failure_kind === "review" && item.review_count > 0 && item.defect_count === 0) {
        const revSpan = document.createElement("span");
        revSpan.className = "history-card-review";
        revSpan.textContent = `疑似异常 ${item.review_count}`;
        meta.appendChild(revSpan);
      }

      if (isLiveLatest) {
        const latestTag = document.createElement("span");
        latestTag.className = "history-card-tag";
        latestTag.textContent = "最新";
        meta.appendChild(latestTag);
      }

      if (!item.has_image) {
        const noImgTag = document.createElement("span");
        noImgTag.className = "history-card-tag muted";
        noImgTag.textContent = "无展开图";
        meta.appendChild(noImgTag);
      }

      card.append(top, meta);

      if (item.status !== "pass" && item.reason) {
        const reasonLine = document.createElement("div");
        reasonLine.className = "history-card-reason";
        reasonLine.textContent = item.reason;
        reasonLine.title = item.reason;
        card.appendChild(reasonLine);
      }

      const activateCard = () => {
        if (historyBatchMode) {
          if (selectedBatchIds.has(item.folder_name)) selectedBatchIds.delete(item.folder_name);
          else selectedBatchIds.add(item.folder_name);
          const nowChecked = selectedBatchIds.has(item.folder_name);
          card.classList.toggle("batch-checked", nowChecked);
          card.setAttribute("aria-selected", String(nowChecked));
          const cb = card.querySelector(".history-card-check");
          if (cb) cb.checked = nowChecked;
          updateBatchControls();
          return;
        }
        void selectHistoryRecord(item.folder_name);
      };

      card.addEventListener("click", activateCard);
      card.addEventListener("keydown", (event) => {
        if (event.target !== card) return;
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          activateCard();
        }
      });
      fragment.appendChild(card);
    }
    historyListEl.appendChild(fragment);
    historyListEl.scrollTop = prevScrollTop;
  }

  async function refreshHistory({ silent = false, background = false, forceRender = false } = {}) {
    if (background && (historyRequestIsForeground || historyDeleting)) return;
    historyListController?.abort();
    const controller = new AbortController();
    historyListController = controller;
    historyRequestIsForeground = !background;
    if (!silent) historyRefreshBtn.classList.add("spinning");

    const params = new URLSearchParams({ limit: "300" });
    if (historyStatusFilter) params.set("status", historyStatusFilter);
    if (historySearchQuery.trim()) params.set("q", historySearchQuery.trim());

    try {
      const data = await api(`/history?${params}`, undefined, controller.signal);
      if (historyListController !== controller) return;
      const nextItems = Array.isArray(data.items) ? data.items : [];
      const nextCounts = data.counts || { pass: 0, fail: 0 };
      const nextTotal = Number(data.total || 0);
      const nextFiltered = Number(data.filtered ?? nextItems.length);
      const nextStreak = Number(data.latest_mismatch_streak || 0);
      const nextStreakFolders = new Set(Array.isArray(data.latest_mismatch_folders) ? data.latest_mismatch_folders : []);
      const signature = computeHistorySignature(nextTotal, nextFiltered, nextCounts, nextStreak, nextItems);
      const changed = signature !== lastHistorySignature || Boolean(historyListError) || !historyLoadedOnce;

      historyItems = nextItems;
      historyCounts = nextCounts;
      historyTotal = nextTotal;
      historyFiltered = nextFiltered;
      latestMismatchStreak = nextStreak;
      latestMismatchFolders = nextStreakFolders;
      historyListError = "";
      historyLoadedOnce = true;
      lastHistorySignature = signature;

      if (!historyStatusFilter && !historySearchQuery.trim() && selectedBatchIds.size) {
        const present = new Set(historyItems.map((it) => it.folder_name));
        for (const id of [...selectedBatchIds]) {
          if (!present.has(id)) selectedBatchIds.delete(id);
        }
      }

      if (changed || forceRender) {
        renderHistoryList();
        updateHistoryBanner();
        if (activeResult()?.failure_kind === "mismatch") showStatus();
      }
    } catch (err) {
      if (err.name === "AbortError" || historyListController !== controller) return;
      if (background && historyLoadedOnce) return;
      historyListError = err.message;
      renderHistoryList();
    } finally {
      if (historyListController === controller) {
        historyRequestIsForeground = false;
        historyRefreshBtn.classList.remove("spinning");
      }
    }
  }

  async function selectHistoryRecord(folderName) {
    if (!folderName) return;
    if (pendingDeleteSource === "banner") closeHistoryDeleteConfirm();
    historyDetailController?.abort();
    const controller = new AbortController();
    historyDetailController = controller;

    historyMode = true;
    selectedHistoryId = folderName;
    historyRecord = null;
    historyLoading = true;
    historyDetailError = "";
    closeEnrollForm();
    renderHistoryList();
    renderCurrentSurface();

    // Scroll selected card into view gently if keyboard navigating
    const selectedEl = historyListEl.querySelector(`.history-record-card.selected`);
    if (selectedEl) selectedEl.scrollIntoView({ block: "nearest" });

    try {
      const data = await api(`/history/${encodeURIComponent(folderName)}`, undefined, controller.signal);
      if (historyDetailController !== controller) return;
      historyRecord = data.record;
      historyLoading = false;
      historyDetailError = "";
      renderCurrentSurface();
    } catch (err) {
      if (err.name === "AbortError" || historyDetailController !== controller) return;
      historyLoading = false;
      historyDetailError = err.message;
      renderCurrentSurface();
    }
  }

  function exitHistoryMode() {
    if (!historyMode) return;
    if (pendingDeleteSource === "banner") closeHistoryDeleteConfirm();
    historyDetailController?.abort();
    historyDetailController = null;
    liveWatchController?.abort();
    liveWatchController = null;
    liveResetToken += 1;

    const serverState = window.consoleBus?.getServerState?.();
    const serverLatest = serverState?.latest_unwrapped;
    const suppressPipeId = livePipeId || latestServerPipeId || serverLatest?.pipe_id || dismissedLivePipeId;
    const suppressStamp = livePipeId
      ? liveCapturedAt
      : (latestServerPipeId
        ? latestServerCapturedAt
        : (serverLatest?.pipe_id ? (serverLatest.captured_at || "") : dismissedLiveCapturedAt));
    const suppressAttempt = lastSeenSaveAttempt || serverState?.save_pipe_id || "";
    if (suppressPipeId) {
      dismissedLivePipeId = suppressPipeId;
      dismissedLiveCapturedAt = suppressStamp;
    }
    if (suppressAttempt) {
      lastCheckedAttempt = suppressAttempt;
    }

    historyMode = false;
    selectedHistoryId = "";
    historyRecord = null;
    historyLoading = false;
    historyDetailError = "";

    livePipeId = "";
    liveCapturedAt = "";
    liveCaptureUrl = "";
    liveCaptureDims = null;
    liveRetryImage = false;
    liveResult = null;
    error = "";

    viewMode = "current";
    selectedCompareKey = "";
    resetZoom();
    templateLoadingId = "";
    viewerStage.dataset.mode = "current";
    templatePane.hidden = true;
    currentPane.hidden = false;
    currentPaneBar.hidden = true;
    templateImage.classList.remove("flipped-view");
    image.parentElement.style.width = "";
    templateImage.parentElement.style.width = "";
    templateScroll.scrollTo(0, 0);
    if (templateDetail && templateDetail.id !== currentTemplateId()) {
      templateDetail = null;
      templateLoadedId = "";
      templateImage.hidden = true;
      templateImage.removeAttribute("src");
      templateCanvas.hidden = true;
    }
    showCurrentRefOverlay.checked = false;
    compareDrawer.open = false;
    compareDrawer.hidden = true;
    compareDrawerTitle.textContent = "孔洞对比明细";
    compareDrawerSummary.textContent = "";
    historyBannerText.textContent = "";
    historyBannerMeta.textContent = "";
    deleteConfirm.hidden = true;
    enrollTarget = null;
    form.hidden = true;
    form.reset();
    if (enrollSourceNote) {
      enrollSourceNote.textContent = "";
      enrollSourceNote.hidden = true;
    }
    if (recaptureSampleBtn) recaptureSampleBtn.hidden = true;

    renderHistoryList();
    renderCurrentSurface();
  }

  function stepHistory(delta) {
    if (!historyMode || !historyItems.length) return;
    const idx = historyItems.findIndex((item) => item.folder_name === selectedHistoryId);
    if (idx < 0) return;
    const nextIdx = idx + delta;
    if (nextIdx >= 0 && nextIdx < historyItems.length) {
      void selectHistoryRecord(historyItems[nextIdx].folder_name);
    }
  }

  async function openHistoryFolder() {
    if (!selectedHistoryId) return;
    try {
      const data = await api("/history/open-folder", { folder_name: selectedHistoryId });
      notifyToast("已打开历史记录目录", data.path || selectedHistoryId, "success");
    } catch (err) {
      notifyToast("打开目录失败", err.message, "error");
    }
  }

  // ---------- Live Result & Capture Sync ----------

  async function watchLiveResult({ notifyNew = false } = {}) {
    liveWatchController?.abort();
    if (!livePipeId) return;
    const controller = new AbortController();
    liveWatchController = controller;
    const targetPipe = livePipeId;
    const query = new URLSearchParams({ pipe: targetPipe, wait: "1" });
    let wasPending = false;
    try {
      do {
        const data = await api(`/result?${query}`, undefined, controller.signal);
        if (liveWatchController !== controller) return;
        liveResult = data.result;
        if (liveResult?.status === "pending") wasPending = true;
        if (!historyMode) {
          showStatus();
          updateViewerHeader();
          updateControls();
          drawOverlay();
          renderCompareTable();
          if (viewMode === "compare") void ensureTemplateLoaded();
        }
      } while (liveResult?.status === "pending");

      if (liveResult && liveResult.status !== "pending") {
        const syncKey = `${targetPipe}:${liveResult.status}`;
        if (liveResult.status !== "template" &&
            (wasPending || notifyNew || !historyLoadedOnce || lastHistorySyncedKey !== syncKey)) {
          lastHistorySyncedKey = syncKey;
          void refreshHistory({ silent: true });
          window.dispatchEvent(new CustomEvent("inspection:history-updated", { detail: { pipe_id: targetPipe, status: liveResult.status } }));
        }
      }
    } catch (err) {
      if (err.name !== "AbortError" && liveWatchController === controller && !historyMode) {
        error = err.message;
        showStatus();
      }
    }
  }

  async function change(path, body, label = "") {
    busy = true;
    busyLabel = label;
    error = "";
    updateControls();
    showStatus();
    try {
      const data = await api(path, body);
      showSettings(data.state, data.mode, data.sample_capture);
      if (!historyMode && !livePipeId) renderCurrentSurface();
      if (data.warning) notifyToast("检测范围提示", data.warning, "warn");
      if ((path === "/enabled" || path.startsWith("/sample-capture/")) && window.consoleBus?.pollStateNow) {
        void window.consoleBus.pollStateNow();
      }
      return true;
    } catch (err) {
      if (settings) showSettings(settings);
      error = err.message;
      return false;
    } finally {
      busy = false;
      busyLabel = "";
      updateControls();
      showStatus();
    }
  }

  async function syncInspectionState({ notifySampleOutcome = false } = {}) {
    if (sampleCaptureSyncInFlight) return;
    sampleCaptureSyncInFlight = true;
    const wasWaiting = Boolean(sampleCapture?.active);
    try {
      const data = await api();
      showSettings(data.state, data.mode, data.sample_capture);
      const nextSample = data.sample_capture;
      if (wasWaiting && nextSample && !nextSample.active) {
        if (nextSample.status === "failed") {
          renderCurrentSurface();
          if (notifySampleOutcome) {
            notifyToast("样管采集未完成", nextSample.error || "请检查相机或光电触发后重新采集。", "warn");
          }
        } else if (nextSample.status === "captured" && nextSample.pipe_id) {
          const latest = window.consoleBus?.getServerState?.()?.latest_unwrapped;
          if (latest?.pipe_id === nextSample.pipe_id && livePipeId !== nextSample.pipe_id) {
            handleLiveCapture(latest, { fromSampleCapture: true });
          } else if (livePipeId === nextSample.pipe_id && form.hidden) {
            openEnrollForm({ source: "live", pipeId: livePipeId, captured: true });
          }
        } else {
          renderCurrentSurface();
        }
      }
      showStatus();
      updateControls();
    } catch {
      // Ignore transient poll errors.
    } finally {
      sampleCaptureSyncInFlight = false;
    }
  }

  async function startSampleCapture() {
    if (busy || !settings || settings.enabled || settings.recording || sampleCapture?.active) return;
    deleteConfirm.hidden = true;
    closeEnrollForm();

    const serverState = window.consoleBus?.getServerState?.();
    const baselinePipe = livePipeId || latestServerPipeId || serverState?.latest_unwrapped?.pipe_id || dismissedLivePipeId || "";
    const baselineStamp = livePipeId
      ? liveCapturedAt
      : (latestServerPipeId
        ? latestServerCapturedAt
        : (serverState?.latest_unwrapped?.pipe_id ? (serverState.latest_unwrapped.captured_at || "") : dismissedLiveCapturedAt));
    const baselineSave = lastSeenSaveAttempt || serverState?.save_pipe_id || "";

    const ok = await change("/sample-capture/start", {}, "正在启动样管采集");
    if (!ok) {
      notifyToast("启动样管采集失败", error || "请检查相机连接状态。", "error");
      return;
    }

    sampleCaptureBaselinePipeId = baselinePipe;
    sampleCaptureBaselineSaveId = baselineSave;
    if (historyMode) {
      exitHistoryMode();
    } else {
      liveWatchController?.abort();
      liveWatchController = null;
      liveResetToken += 1;
      if (baselinePipe) {
        dismissedLivePipeId = baselinePipe;
        dismissedLiveCapturedAt = baselineStamp;
      }
      livePipeId = "";
      liveCapturedAt = "";
      liveCaptureUrl = "";
      liveCaptureDims = null;
      liveRetryImage = false;
      liveResult = null;
      error = "";
      if (viewMode !== "current") setViewMode("current");
      renderCurrentSurface();
    }
    notifyToast("已开始等待样管", "请送入一根合格样管，采图完成后将自动停采并显示展开图。", "success");
  }

  async function stopSampleCapture() {
    if (busy) return;
    const wasWaiting = Boolean(sampleCapture?.active);
    const ok = await change("/sample-capture/stop", {}, wasWaiting ? "正在取消样管采集" : "");
    if (ok) {
      renderCurrentSurface();
      if (wasWaiting) {
        notifyToast("已取消样管采集", "相机触发采集已停止。", "success");
      }
    }
  }

  function handleLiveCapture(capture, { fromSampleCapture = false } = {}) {
    if (!capture?.pipe_id || !capture.url) return;
    const stamp = capture.captured_at || "";
    if (!initialServerStateSynced && !dismissedLivePipeId && !livePipeId && capture.archive_status !== "pending") {
      latestServerPipeId = capture.pipe_id;
      latestServerCapturedAt = stamp;
      dismissedLivePipeId = capture.pipe_id;
      dismissedLiveCapturedAt = stamp;
      return;
    }
    if (stamp ? (!latestServerCapturedAt || stamp >= latestServerCapturedAt) : !latestServerCapturedAt) {
      latestServerPipeId = capture.pipe_id;
      latestServerCapturedAt = stamp;
    }
    const hadDismissedLive = Boolean(dismissedLivePipeId);
    if (dismissedLivePipeId) {
      if (capture.pipe_id === dismissedLivePipeId) return;
      if (stamp && dismissedLiveCapturedAt && stamp < dismissedLiveCapturedAt) return;
      dismissedLivePipeId = "";
      dismissedLiveCapturedAt = "";
    }
    if (stamp && stamp < liveCapturedAt) return;
    const changed = livePipeId !== capture.pipe_id;
    if (!changed && !liveRetryImage && !fromSampleCapture) return;

    const expectingSample = Boolean(
      !sampleCapture?.calibrating && (
        sampleCapture?.active ||
        fromSampleCapture ||
        (sampleCapture?.status === "captured" && sampleCapture?.pipe_id === capture.pipe_id)
      ) &&
      capture.pipe_id !== sampleCaptureBaselinePipeId,
    );
    if (expectingSample && capture.pipe_id.startsWith("incomplete_")) {
      void syncInspectionState({ notifySampleOutcome: true });
      return;
    }

    const hadPreviousLive = Boolean(livePipeId || hadDismissedLive);
    livePipeId = capture.pipe_id;
    liveCapturedAt = stamp;
    liveCaptureUrl = capture.url;
    liveCaptureDims = { width: capture.width, height: capture.height };
    liveRetryImage = false;

    if (changed) {
      liveResult = settings?.enabled ? { pipe_id: livePipeId, status: "pending" } : null;
      error = "";
      if (!expectingSample) {
        enrollTarget = null;
        form.hidden = true;
        form.reset();
      }
    }

    if (expectingSample) {
      if (historyMode) {
        historyDetailController?.abort();
        historyDetailController = null;
        historyMode = false;
        selectedHistoryId = "";
        historyRecord = null;
        historyLoading = false;
        historyDetailError = "";
      }
      if (viewMode !== "current") {
        viewMode = "current";
        viewerStage.dataset.mode = "current";
        templatePane.hidden = true;
        currentPane.hidden = false;
        currentPaneBar.hidden = true;
      }
      applySampleCaptureState({ active: false, status: "captured", pipe_id: livePipeId, error: "" });
      renderCurrentSurface();
      renderHistoryList();
      openEnrollForm({ source: "live", pipeId: livePipeId, captured: true });
      notifyToast("样管采集完成", "已自动停止采集，请确认展开图无误后输入模板名称。", "success");
      void syncInspectionState();
      if (window.consoleBus?.pollStateNow) void window.consoleBus.pollStateNow();
      return;
    }

    if (historyMode) {
      renderHistoryList();
      if (changed) void watchLiveResult({ notifyNew: hadPreviousLive });
      return;
    }

    renderCurrentSurface();
    renderHistoryList();
    if (changed) void watchLiveResult({ notifyNew: hadPreviousLive });
  }

  async function handleConsoleState(serverState) {
    if (!serverState) return;
    if (!initialServerStateSynced) {
      initialServerStateSynced = true;
      const baseline = serverState.latest_unwrapped;
      if (baseline?.pipe_id) {
        const baselineStamp = baseline.captured_at || "";
        if (baselineStamp ? (!latestServerCapturedAt || baselineStamp >= latestServerCapturedAt) : !latestServerCapturedAt) {
          latestServerPipeId = baseline.pipe_id;
          latestServerCapturedAt = baselineStamp;
        }
        if (!livePipeId && !dismissedLivePipeId) {
          dismissedLivePipeId = baseline.pipe_id;
          dismissedLiveCapturedAt = baselineStamp;
        }
      }
      if (serverState.save_pipe_id) {
        lastSeenSaveAttempt = serverState.save_pipe_id;
        if (["raw_saving", "raw_saved", "completed", "failed"].includes(serverState.save_phase)) {
          lastCheckedAttempt = serverState.save_pipe_id;
        }
        if (serverState.save_phase === "completed" || serverState.save_phase === "failed") {
          lastCompletedSaveKey = `${serverState.save_pipe_id}:${serverState.save_phase}`;
        }
      }
    }
    if (serverState.mode && serverState.mode !== captureMode) {
      captureMode = serverState.mode;
      updateLineState();
      updateReplayControls();
    }
    if (isAdmin()) updateReplaySizes(serverState.unwrap_size);
    if ((sampleCapture?.active || settings?.enabled) && serverState.mode && serverState.mode !== "acquisition") {
      void syncInspectionState({ notifySampleOutcome: true });
    }
    if (serverState.output_path && serverState.output_path !== lastOutputPath) {
      const changedDir = Boolean(lastOutputPath);
      lastOutputPath = serverState.output_path;
      if (outputPathEl) {
        outputPathEl.textContent = lastOutputPath;
        outputPathEl.title = lastOutputPath;
      }
      renderClassifyStorageSettings();
      if (changedDir) {
        closeHistoryDeleteConfirm();
        selectedBatchIds.clear();
        if (historyBatchMode) setHistoryBatchMode(false);
        if (historyMode) exitHistoryMode();
        lastHistorySignature = "";
        void refreshHistory({ silent: true, forceRender: true });
      }
    }
    if (serverState.latest_unwrapped) {
      handleLiveCapture(serverState.latest_unwrapped);
    }
    updateTrainingButton();

    const attempt = serverState.save_pipe_id;
    const phase = serverState.save_phase;
    if (attempt) lastSeenSaveAttempt = attempt;
    if (sampleCapture?.active && attempt && attempt !== sampleCaptureBaselineSaveId &&
        ["raw_saving", "raw_saved", "completed", "failed"].includes(phase)) {
      void syncInspectionState({ notifySampleOutcome: true });
    }
    if (attempt && (phase === "completed" || phase === "failed")) {
      const saveKey = `${attempt}:${phase}`;
      if (saveKey !== lastCompletedSaveKey) {
        lastCompletedSaveKey = saveKey;
        void refreshHistory({ silent: true });
        window.dispatchEvent(new CustomEvent("inspection:history-updated", { detail: { pipe_id: attempt } }));
      }
    }

    // A failed or skipped capture can have a verdict even when it produced no panorama.
    if (settings?.enabled && attempt && attempt !== livePipeId && attempt !== dismissedLivePipeId &&
        attempt !== lastCheckedAttempt &&
        ["raw_saving", "raw_saved", "completed", "failed"].includes(phase)) {
      const displayed = livePipeId;
      const resetToken = liveResetToken;
      try {
        const data = await api(`/result?${new URLSearchParams({ pipe: attempt })}`);
        if (resetToken === liveResetToken && displayed === livePipeId &&
            data.result?.status === "fail") {
          lastCheckedAttempt = attempt;
          liveWatchController?.abort();
          liveResult = data.result;
          void refreshHistory({ silent: true });
          if (!historyMode) {
            showStatus();
            updateControls();
            drawOverlay();
          }
        }
      } catch {
        // Ignore transient poll errors.
      }
    }
  }

  // ---------- Event Listeners ----------

  function syncScroll(source, target) {
    if (viewMode !== "compare" || syncingScroll || performance.now() < suppressSyncUntil) return;
    syncingScroll = true;
    const maxSrcY = Math.max(1, source.scrollHeight - source.clientHeight);
    const maxDstY = Math.max(1, target.scrollHeight - target.clientHeight);
    target.scrollTop = (source.scrollTop / maxSrcY) * maxDstY;
    if (comparison) target.scrollLeft = source.scrollLeft;
    requestAnimationFrame(() => { syncingScroll = false; });
  }

  scroll.addEventListener("scroll", () => syncScroll(scroll, templateScroll), { passive: true });
  templateScroll.addEventListener("scroll", () => syncScroll(templateScroll, scroll), { passive: true });

  image.addEventListener("load", () => {
    if (image.dataset.loadToken !== String(imageLoadToken) || !image.getAttribute("src")) return;
    image.hidden = false;
    placeholder.hidden = true;
    sizeImages();
    updateViewerHeader();
    updateControls();
    drawOverlay();
    if (!form.hidden && enrollTarget && isEnrollTargetValid()) {
      const nameInput = form.elements.namedItem("name");
      if (nameInput && !nameInput.disabled && document.activeElement !== nameInput) {
        nameInput.focus();
      }
    }
  });
  image.addEventListener("error", () => {
    if (image.dataset.loadToken !== String(imageLoadToken) || !image.getAttribute("src")) return;
    image.hidden = true;
    canvas.hidden = true;
    placeholder.hidden = false;
    if (historyMode) {
      placeholder.querySelector("strong").textContent = `${resultSource()}展开图读取失败`;
      placeholder.querySelector("p").textContent = historyRecord?.showReplay
        ? "调试预览已失效，请重新展开并检测。" : "该历史记录的 unwrapped.png 无法读取或已移动。";
    } else {
      liveRetryImage = true;
      placeholder.querySelector("strong").textContent = "展开图读取失败";
      placeholder.querySelector("p").textContent = "正在重新获取当前批次。";
    }
    updateControls();
  });

  templateImage.addEventListener("load", () => {
    if (!templateImage.getAttribute("src")) return;
    templateImage.hidden = false;
    templatePlaceholder.hidden = true;
    templateImageError = false;
    sizeImages();
    updateControls();
    drawTemplateOverlay();
  });
  templateImage.addEventListener("error", () => {
    if (!templateImage.getAttribute("src")) return;
    templateImageError = true;
    templateImage.hidden = true;
    templateCanvas.hidden = true;
    templatePlaceholder.hidden = false;
    templatePlaceholder.querySelector("strong").textContent = "模板图像读取失败";
    templatePlaceholder.querySelector("p").textContent = "未找到对应的模板展开图文件。";
    updateControls();
  });

  let resizeRaf = 0;
  const resizeObserver = new ResizeObserver(() => {
    if (resizeRaf) cancelAnimationFrame(resizeRaf);
    resizeRaf = requestAnimationFrame(() => {
      resizeRaf = 0;
      sizeImages();
    });
  });
  resizeObserver.observe(scroll);
  resizeObserver.observe(templateScroll);

  for (const button of modeButtons) {
    button.addEventListener("click", () => setViewMode(button.dataset.viewMode));
  }
  for (const button of zoomButtons) {
    button.addEventListener("click", () => {
      const action = button.dataset.zoom;
      const scale = currentScale();
      if (action === "fit") {
        zoomMode = "fit";
        zoom = null;
      } else if (action === "fit-width") {
        zoomMode = "fit-width";
        zoom = null;
        scroll.scrollLeft = 0;
        templateScroll.scrollLeft = 0;
      } else if (action === "actual") {
        zoomMode = "actual";
        zoom = null;
        scroll.scrollLeft = 0;
        templateScroll.scrollLeft = 0;
      } else {
        zoomMode = "custom";
        zoom = Math.min(4, Math.max(0.02, scale * (action === "in" ? 1.35 : 1 / 1.35)));
      }
      sizeImages();
    });
  }

  // History panel events
  historyRefreshBtn.addEventListener("click", () => void refreshHistory({ forceRender: true }));
  historyCollapseBtn.addEventListener("click", () => {
    historyCollapsed = true;
    applyHistoryCollapsed();
  });
  historyExpandBtn.addEventListener("click", () => {
    historyCollapsed = false;
    applyHistoryCollapsed();
  });
  historyReturnLiveBtn.addEventListener("click", exitHistoryMode);
  historyBackToLiveBtn.addEventListener("click", exitHistoryMode);
  historyPrevBtn.addEventListener("click", () => stepHistory(-1));
  historyNextBtn.addEventListener("click", () => stepHistory(1));
  historyOpenFolderBtn.addEventListener("click", () => void openHistoryFolder());
  replayBtn.addEventListener("click", () => void replayHistory());
  originalBtn.addEventListener("click", () => showHistoryTrial(false));
  trialBtn.addEventListener("click", () => showHistoryTrial(true));
  applyReplayBtn.addEventListener("click", promptApplyReplay);
  applyCancel.addEventListener("click", () => applyDialog.close());
  applyConfirm.addEventListener("click", () => void applyHistoryReplay());
  replaySize.addEventListener("change", updateReplayControls);
  limits.addEventListener("input", updateReplayControls);
  if (historyEnrollBtn) {
    historyEnrollBtn.addEventListener("click", () => {
      if (!canEnrollCurrentHistory() || settings?.enabled || busy || sampleCapture?.active) return;
      openEnrollForm({
        source: "history",
        folderName: selectedHistoryId,
        pipeId: historyRecord?.pipe_id || selectedHistoryId,
      });
    });
  }
  historyDeleteBtn.addEventListener("click", () => {
    if (selectedHistoryId) promptDeleteHistory([selectedHistoryId], "banner");
  });
  historyBatchBtn.addEventListener("click", () => setHistoryBatchMode(!historyBatchMode));
  historyBatchCancelBtn.addEventListener("click", () => setHistoryBatchMode(false));
  historySelectAll.addEventListener("change", () => {
    for (const item of historyItems) {
      if (historySelectAll.checked) selectedBatchIds.add(item.folder_name);
      else selectedBatchIds.delete(item.folder_name);
    }
    renderHistoryList();
  });
  historyBatchDeleteBtn.addEventListener("click", () => {
    promptDeleteHistory([...selectedBatchIds], "panel");
  });
  historyConfirmDeleteBtn.addEventListener("click", () => void executeDeleteHistory());
  historyCancelDeleteBtn.addEventListener("click", closeHistoryDeleteConfirm);
  historyBannerConfirmDeleteBtn.addEventListener("click", () => void executeDeleteHistory());
  historyBannerCancelDeleteBtn.addEventListener("click", closeHistoryDeleteConfirm);

  for (const btn of historyFilterButtons) {
    btn.addEventListener("click", () => {
      historyStatusFilter = btn.dataset.historyStatus || "";
      for (const b of historyFilterButtons) {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      }
      void refreshHistory({ forceRender: true });
    });
  }

  historySearchInput.addEventListener("input", () => {
    historySearchQuery = historySearchInput.value;
    window.clearTimeout(historySearchTimer);
    historySearchTimer = window.setTimeout(() => void refreshHistory({ silent: true, forceRender: true }), 180);
  });

  historyPanel.addEventListener("keydown", (event) => {
    if (event.target === historySearchInput) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!historyMode && historyItems.length) void selectHistoryRecord(historyItems[0].folder_name);
      else stepHistory(1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (historyMode) stepHistory(-1);
    } else if (event.key === "Escape") {
      if (pendingDeleteFolders.length) {
        event.preventDefault();
        closeHistoryDeleteConfirm();
      } else if (historyBatchMode) {
        event.preventDefault();
        setHistoryBatchMode(false);
      } else if (historyMode) {
        event.preventDefault();
        exitHistoryMode();
      }
    }
  });

  // Overlay & Settings events
  alignCurrent.addEventListener("change", refreshComparison);
  showRefOverlay.addEventListener("change", drawOverlay);
  showCurrentRefOverlay.addEventListener("change", drawOverlay);
  templateFollowFlip.addEventListener("change", drawTemplateOverlay);

  select.addEventListener("change", async () => {
    deleteConfirm.hidden = true;
    if (await change("/config", { active_template: select.value })) {
      if (!historyMode) void watchLiveResult();
      if (viewMode !== "current") void ensureTemplateLoaded();
    }
  });
  viewTemplateBtn.addEventListener("click", () => setViewMode("template"));
  compareTemplateBtn.addEventListener("click", () => setViewMode("compare"));
  deleteTemplateBtn.addEventListener("click", () => {
    const active = templateSummary();
    if (!active || active.builtin) return;
    deleteConfirmText.textContent = `确认删除模板「${active.name}」（${active.pipe_id}，${active.hole_count} 孔）？删除后不可恢复。`;
    deleteConfirm.hidden = false;
  });
  cancelDeleteBtn.addEventListener("click", () => { deleteConfirm.hidden = true; });
  confirmDeleteBtn.addEventListener("click", async () => {
    const targetId = settings?.active_template;
    if (!targetId || templateSummary(targetId)?.builtin || busy) return;
    deleteConfirm.hidden = true;
    if (await change("/templates/delete", { template_id: targetId }, "正在删除模板")) {
      templateCache.delete(targetId);
      if (templateDetail?.id === targetId) {
        templateDetail = null;
        templateLoadedId = "";
      }
      if (!canOpenTemplateMode() && viewMode === "template") {
        setViewMode("current");
      } else if (viewMode !== "current") {
        void ensureTemplateLoaded(true);
      }
      if (!historyMode) void watchLiveResult();
      void refreshHistory({ silent: true });
    }
  });

  backend.addEventListener("change", () => change("/config", { backend: backend.value }));
  toggle.addEventListener("click", () => {
    const nextEnabled = !settings.enabled;
    if (nextEnabled && !isAdmin()) {
      enrollSection.open = false;
      limits.closest("details").open = false;
      if (historyMode) exitHistoryMode();
      if (viewMode !== "current") setViewMode("current");
    }
    const label = nextEnabled ? "正在启动触发采集与流水线" : "正在停止流水线检测";
    void change("/enabled", { enabled: nextEnabled }, label);
  });
  window.installRoundCalibration({
    api, isAdmin,
    sources() {
      const choices = [];
      const latest = window.consoleBus?.getServerState?.()?.latest_unwrapped;
      if (latest?.pipe_id && !latest.pipe_id.startsWith("incomplete_")) {
        choices.push({ pipe_id: latest.pipe_id, label: `当前样管 · ${latest.pipe_id}` });
      }
      for (const item of historyItems) {
        if (item.complete === false || !item.folder_name || !item.pipe_id) continue;
        const entry = { pipe_id: item.pipe_id, folder_name: item.folder_name, label: `历史 · ${item.pipe_id}` };
        if (item.folder_name === selectedHistoryId) choices.unshift(entry);
        else choices.push(entry);
      }
      return choices;
    },
    sync(data) {
      showSettings(data.state, data.mode, data.sample_capture);
      if (data.sample_capture?.calibrating) closeEnrollForm();
      window.consoleBus?.pollStateNow?.();
    },
    saved(both) {
      if (both) {
        closeEnrollForm();
        templateCache.clear();
        setViewMode("template");
        void ensureTemplateLoaded(true);
      }
      notifyToast("圆管标定已保存", both ? "已同步录入并切换到新模板。" : "可在模板录入中选择此标定方案。");
    },
  });
  if (sampleCaptureBtn) {
    sampleCaptureBtn.addEventListener("click", () => void startSampleCapture());
  }
  if (sampleRetryBtn) {
    sampleRetryBtn.addEventListener("click", () => void startSampleCapture());
  }
  if (sampleCancelBtn) {
    sampleCancelBtn.addEventListener("click", () => void stopSampleCapture());
  }
  if (recaptureSampleBtn) {
    recaptureSampleBtn.addEventListener("click", () => void startSampleCapture());
  }
  record.addEventListener("click", () => {
    if (busy || settings?.enabled || sampleCapture?.active) return;
    if (historyMode) {
      if (!canEnrollCurrentHistory()) return;
      openEnrollForm({
        source: "history",
        folderName: selectedHistoryId,
        pipeId: historyRecord?.pipe_id || selectedHistoryId,
      });
      return;
    }
    if (!canEnrollCurrentLive()) return;
    const isFreshSample = sampleCapture?.status === "captured" && sampleCapture?.pipe_id === livePipeId;
    openEnrollForm({ source: "live", pipeId: livePipeId, captured: isFreshSample });
  });
  byId("pipeCancelTemplate").addEventListener("click", () => closeEnrollForm());
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || sampleCapture?.active || !isEnrollTargetValid()) return;
    const target = enrollTarget;
    const name = form.elements.namedItem("name").value;
    const payload = target.source === "history"
      ? { name, folder_name: target.folderName }
      : { name, pipe_id: target.pipeId };
    payload.calibration = templateLink.value;
    if (await change("/templates", payload, "正在分割并录入模板")) {
      const created = templateSummary();
      closeEnrollForm();
      if (!isAdmin()) enrollSection.open = false;
      templateCache.clear();
      notifyToast(
        "模板录入成功",
        created
          ? `模板「${created.name}」（共 ${created.hole_count} 孔）已保存并设为当前检测模板。${created.has_round_calibration ? "已保存圆管标定。" : ""}`
          : "新模板已保存并设为当前检测模板。",
        "success",
      );
      if (target.source === "history") {
        setViewMode("template");
        void ensureTemplateLoaded(true);
        void refreshHistory({ silent: true });
      } else {
        void watchLiveResult();
        void refreshHistory({ silent: true });
        if (viewMode !== "current") void ensureTemplateLoaded(true);
      }
    } else {
      notifyToast("模板录入失败", error, "error");
    }
  });
  limits.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || limits.querySelector("button").disabled) return;
    if (await change("/config", { tolerances: readTolerances() })) {
      notifyToast("检测参数已保存", "下次开启流水线检测时使用新公差。", "success");
      if (!isAdmin()) limits.closest("details").open = false;
    } else {
      notifyToast("公差未保存", error, "error");
    }
  });
  if (chooseOutputBtn) {
    chooseOutputBtn.addEventListener("click", () => {
      void window.consoleBus?.chooseOutputDirectory?.(chooseOutputBtn);
    });
  }
  if (openOutputBtn) {
    openOutputBtn.addEventListener("click", () => {
      void window.consoleBus?.openOutputDirectory?.(openOutputBtn);
    });
  }

  // ---------- Classified Storage Controls ----------

  function shortStorageRoot(rawPath) {
    const cleaned = String(rawPath || "captures").replace(/[\\/]+$/, "");
    if (cleaned.length <= 24) return cleaned || "captures";
    const parts = cleaned.split(/[\\/]/).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : cleaned;
  }

  function buildClassifyPreview(cfg) {
    const base = shortStorageRoot(lastOutputPath || "captures");
    if (!cfg || !cfg.enabled) {
      return {
        short: `${base}\\pipe_xxx\\`,
        full: `${lastOutputPath || "captures"}\\pipe_xxx\\（关闭自动分类，按批次平铺保存）`,
      };
    }
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const activeTpl = templateSummary();
    const tplLabel = activeTpl?.name || "模板名";
    const prefixSegs = [];
    if (cfg.group_by_date) prefixSegs.push(today);
    if (cfg.group_by_template) prefixSegs.push(tplLabel);
    const tail = cfg.mode === "status_defect" ? ["不通过", "漏孔", "pipe_xxx"] : ["通过", "pipe_xxx"];
    const rel = [...prefixSegs, ...tail].join("\\");
    return {
      short: `${base}\\${rel}\\`,
      full: `${lastOutputPath || "captures"}\\${rel}\\`,
    };
  }

  function renderClassifyStorageSettings() {
    if (!classifyBox) return;
    const cfg = classifyStorageState;
    const ready = Boolean(cfg);
    const enabled = ready ? Boolean(cfg.enabled) : true;
    const mode = cfg?.mode === "status_defect" ? "status_defect" : "status";
    const byDate = Boolean(cfg?.group_by_date);
    const byTemplate = Boolean(cfg?.group_by_template);

    classifyBox.dataset.enabled = String(enabled);
    if (storageModeTag) {
      storageModeTag.textContent = !ready ? "本地目录" : (enabled ? "按结果分类" : "平铺保存");
    }
    if (classifyToggleBtn) {
      classifyToggleBtn.setAttribute("aria-checked", String(enabled));
      classifyToggleBtn.disabled = classifyStorageBusy || !ready;
    }
    if (classifyToggleText) {
      classifyToggleText.textContent = !ready ? "读取中" : (enabled ? "已开启" : "已关闭");
    }
    const rulesDisabled = classifyStorageBusy || !ready || !enabled;
    if (classifyModeSelect) {
      classifyModeSelect.value = mode;
      classifyModeSelect.disabled = rulesDisabled;
    }
    if (classifyByDateInput) {
      classifyByDateInput.checked = byDate;
      classifyByDateInput.disabled = rulesDisabled;
    }
    if (classifyByTemplateInput) {
      classifyByTemplateInput.checked = byTemplate;
      classifyByTemplateInput.disabled = rulesDisabled;
    }
    if (classifyPreviewEl) {
      const preview = buildClassifyPreview(cfg);
      classifyPreviewEl.textContent = preview.short;
      classifyPreviewEl.title = preview.full;
    }
    if (classifyHintEl) {
      if (!ready) {
        classifyHintEl.textContent = "正在读取分类存储设置…";
      } else if (!enabled) {
        classifyHintEl.textContent = "已关闭自动分类；新采集的钢管将直接平铺保存在根目录，已有分类历史仍可正常查看。";
      } else if (mode === "status_defect") {
        classifyHintEl.textContent = "“不通过”将按漏孔、多孔、白漆字、划痕、焊接等细类建子目录，多项异常归入「多项异常」；修改从下一根生效。";
      } else {
        classifyHintEl.textContent = "检测完成后自动归入「通过 / 不通过」目录，修改从下一根生效。";
      }
    }
  }

  async function saveClassifyStorageSettings(patch, toastInfo = null) {
    if (!classifyBox || classifyStorageBusy) return;
    classifyStorageBusy = true;
    renderClassifyStorageSettings();
    try {
      const data = await readJson("/api/inspection/storage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (data.storage) {
        classifyStorageState = data.storage;
        if (settings) settings.classified_storage = data.storage;
        window.dispatchEvent(new CustomEvent("inspection:storage-updated", { detail: data.storage }));
      }
      if (toastInfo) {
        notifyToast(toastInfo.title, toastInfo.message, toastInfo.type || "success");
      }
    } catch (err) {
      notifyToast("分类存储设置未保存", err.message, "error");
    } finally {
      classifyStorageBusy = false;
      renderClassifyStorageSettings();
    }
  }

  if (classifyToggleBtn) {
    classifyToggleBtn.addEventListener("click", () => {
      const nextEnabled = !Boolean(classifyStorageState?.enabled);
      void saveClassifyStorageSettings(
        { enabled: nextEnabled },
        {
          title: nextEnabled ? "已开启按结果分类存储" : "已关闭按结果分类存储",
          message: nextEnabled
            ? "后续检测完成的钢管整管目录将自动按判别结果归类存放。"
            : "后续采集的钢管将直接平铺保存在输出根目录。",
        },
      );
    });
  }
  if (classifyModeSelect) {
    classifyModeSelect.addEventListener("change", () => {
      const nextMode = classifyModeSelect.value;
      void saveClassifyStorageSettings(
        { mode: nextMode },
        {
          title: "分类规则已更新",
          message: nextMode === "status_defect"
            ? "“不通过”批次将按具体缺陷细类分目录保存（从下一根生效）。"
            : "将按通过 / 不通过分目录保存（从下一根生效）。",
        },
      );
    });
  }
  if (classifyByDateInput) {
    classifyByDateInput.addEventListener("change", () => {
      const checked = classifyByDateInput.checked;
      void saveClassifyStorageSettings(
        { group_by_date: checked },
        {
          title: checked ? "已开启按日期分层" : "已关闭按日期分层",
          message: checked ? "分类目录前将增加 YYYY-MM-DD 日期层级。" : "不再按日期创建上级目录。",
        },
      );
    });
  }
  if (classifyByTemplateInput) {
    classifyByTemplateInput.addEventListener("change", () => {
      const checked = classifyByTemplateInput.checked;
      void saveClassifyStorageSettings(
        { group_by_template: checked },
        {
          title: checked ? "已开启按模板分层" : "已关闭按模板分层",
          message: checked ? "分类目录前将增加检测模板名称层级。" : "不再按模板名创建上级目录。",
        },
      );
    });
  }

  // ---------- Voice Announcement Controls ----------

  function renderVoiceSettings() {
    if (!voicePanel) return;
    const audio = voiceState;
    const supported = audio ? audio.supported !== false : true;
    const ready = Boolean(audio) && supported;
    const enabled = Boolean(audio?.enabled);
    const devices = Array.isArray(audio?.devices) ? audio.devices : [];
    const selectedId = String(audio?.device_id || "");
    const selectedAvailable = audio ? audio.selected_device_available !== false : true;
    const defaultName = String(audio?.default_device_name || "").trim();
    const activeName = String(audio?.active_device_name || defaultName || "系统默认输出设备");
    const volume = Number.isFinite(Number(audio?.volume)) ? Number(audio.volume) : 100;

    voicePanel.dataset.enabled = String(enabled);
    if (voiceToggleBtn) {
      voiceToggleBtn.setAttribute("aria-checked", String(enabled));
      voiceToggleBtn.disabled = voiceBusy || !ready;
    }
    if (voiceToggleText) {
      voiceToggleText.textContent = !audio ? "读取中" : (enabled ? "已开启" : "已关闭");
    }
    if (voiceQuickBadge) {
      voiceQuickBadge.setAttribute("aria-pressed", String(enabled));
      voiceQuickBadge.disabled = voiceBusy || !ready;
      voiceQuickBadge.dataset.warn = String(enabled && (!selectedAvailable || Boolean(audio?.error)));
      voiceQuickBadge.title = !audio
        ? "正在读取电脑声音输出设备"
        : enabled
          ? `语音播报已开启（输出：${activeName}），点击关闭`
          : "语音播报已关闭，点击开启";
    }
    if (voiceQuickLabel) {
      voiceQuickLabel.textContent = !audio ? "语音" : (enabled ? "语音开" : "静音");
    }

    if (voiceDeviceSelect) {
      const options = [];
      const defaultLabel = defaultName
        ? `跟随系统默认（${defaultName}）`
        : "跟随系统默认输出设备";
      options.push(new Option(defaultLabel, ""));
      let hasSelected = selectedId === "";
      for (const dev of devices) {
        if (!dev?.id) continue;
        const suffix = dev.is_default ? " · 系统默认" : "";
        options.push(new Option(`${dev.name}${suffix}`, dev.id));
        if (dev.id === selectedId) hasSelected = true;
      }
      if (selectedId && !hasSelected) {
        const offlineName = audio?.device_name || "上次选择的设备";
        options.push(new Option(`${offlineName}（当前未连接）`, selectedId));
      }
      voiceDeviceSelect.replaceChildren(...options);
      voiceDeviceSelect.value = selectedId;
      voiceDeviceSelect.disabled = voiceBusy || voiceRefreshing || !supported;
    }

    if (voiceRefreshBtn) {
      voiceRefreshBtn.disabled = voiceBusy || voiceRefreshing || !supported;
      voiceRefreshBtn.classList.toggle("spinning", voiceRefreshing);
    }
    if (voiceVolumeInput) {
      voiceVolumeInput.value = String(volume);
      voiceVolumeInput.disabled = voiceBusy || !supported;
    }
    if (voiceVolumeValue) {
      voiceVolumeValue.textContent = `${volume}%`;
    }
    const testDisabled = voiceBusy || voiceTesting || !supported || (!devices.length && Boolean(audio?.error));
    if (voiceTestPassBtn) voiceTestPassBtn.disabled = testDisabled;
    if (voiceTestFailBtn) voiceTestFailBtn.disabled = testDisabled;

    if (voiceHint) {
      voiceHint.dataset.tone = "";
      if (!audio) {
        voiceHint.textContent = "正在读取电脑声音输出设备…";
      } else if (!supported) {
        voiceHint.dataset.tone = "warn";
        voiceHint.textContent = "当前运行环境不支持本地音频设备播报。";
      } else if (audio.error) {
        voiceHint.dataset.tone = "error";
        voiceHint.textContent = `音频设备读取异常：${audio.error}`;
      } else if (!enabled) {
        voiceHint.textContent = "已关闭自动播报；钢管检测结果仅在页面显示，不发出声音。";
      } else if (!selectedAvailable) {
        voiceHint.dataset.tone = "warn";
        voiceHint.textContent = "所选输出设备当前未连接，播报将自动回退至系统默认设备。";
      } else if (!devices.length) {
        voiceHint.dataset.tone = "warn";
        voiceHint.textContent = "未检测到可用声音输出设备，请插入扬声器或耳机后点击刷新。";
      } else {
        voiceHint.textContent = `当前输出：${activeName} · 结果生成后自动播报通过/不通过。`;
      }
    }
  }

  async function loadVoiceSettings({ refresh = false, silent = true } = {}) {
    if (!isAdmin() || !voicePanel) return;
    voiceRefreshing = refresh;
    renderVoiceSettings();
    try {
      const data = await readJson(refresh ? "/api/audio/settings?refresh=1" : "/api/audio/settings");
      voiceState = data.audio || null;
      if (!silent && voiceState) {
        const count = (voiceState.devices || []).length;
        notifyToast(
          count ? "声音设备列表已刷新" : "未检测到声音输出设备",
          count ? `共读取到 ${count} 个电脑声音输出设备。` : "请检查电脑扬声器、耳机或音频驱动。",
          count ? "success" : "warn",
        );
      }
    } catch (err) {
      if (!silent) notifyToast("读取声音设备失败", err.message, "error");
    } finally {
      voiceRefreshing = false;
      renderVoiceSettings();
    }
  }

  async function saveVoiceSettings(patch, toastInfo = null) {
    if (!voicePanel || voiceBusy) return;
    voiceBusy = true;
    renderVoiceSettings();
    try {
      const data = await readJson("/api/audio/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      voiceState = data.audio || voiceState;
      if (toastInfo) {
        const msg = typeof toastInfo.message === "function" ? toastInfo.message(voiceState) : toastInfo.message;
        notifyToast(toastInfo.title, msg, toastInfo.type || "success");
      }
    } catch (err) {
      notifyToast("语音设置未保存", err.message, "error");
    } finally {
      voiceBusy = false;
      renderVoiceSettings();
    }
  }

  async function runVoiceTest(statusKey) {
    if (!voicePanel || voiceTesting || voiceBusy) return;
    voiceTesting = true;
    renderVoiceSettings();
    try {
      const data = await readJson("/api/audio/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: statusKey }),
      });
      if (data.audio) voiceState = data.audio;
      const ann = data.announcement || {};
      const devLabel = ann.device_name || voiceState?.active_device_name || "系统默认输出设备";
      if (ann.fallback) {
        notifyToast("已回退至默认设备试听", `原选设备未连接，已通过「${devLabel}」播报“${ann.text || ""}”。`, "warn");
      } else {
        notifyToast("已发送试听播报", `输出设备：${devLabel}（${ann.text || ""}）`, "success");
      }
    } catch (err) {
      notifyToast("试听播报失败", err.message, "error");
    } finally {
      voiceTesting = false;
      renderVoiceSettings();
    }
  }

  if (voiceToggleBtn) {
    voiceToggleBtn.addEventListener("click", () => {
      const nextEnabled = !Boolean(voiceState?.enabled);
      void saveVoiceSettings(
        { enabled: nextEnabled },
        {
          title: nextEnabled ? "语音播报已开启" : "语音播报已关闭",
          message: (st) => nextEnabled
            ? `将在钢管检测出结果后通过「${st?.active_device_name || "系统默认输出设备"}」自动播报。`
            : "后续检测结果不再自动发出语音播报。",
        },
      );
    });
  }
  if (voiceQuickBadge) {
    voiceQuickBadge.addEventListener("click", () => {
      voiceToggleBtn?.click();
    });
  }
  if (voiceDeviceSelect) {
    voiceDeviceSelect.addEventListener("change", () => {
      const chosenId = voiceDeviceSelect.value;
      void saveVoiceSettings(
        { device_id: chosenId },
        {
          title: "声音输出设备已更新",
          message: (st) => chosenId
            ? `语音播报将输出至「${st?.active_device_name || "所选设备"}」。`
            : `已切换为跟随系统默认设备（${st?.active_device_name || "系统默认"}）。`,
        },
      );
    });
  }
  if (voiceRefreshBtn) {
    voiceRefreshBtn.addEventListener("click", () => {
      void loadVoiceSettings({ refresh: true, silent: false });
    });
  }
  if (voiceVolumeInput) {
    voiceVolumeInput.addEventListener("input", () => {
      if (voiceVolumeValue) voiceVolumeValue.textContent = `${voiceVolumeInput.value}%`;
    });
    voiceVolumeInput.addEventListener("change", () => {
      void saveVoiceSettings({ volume: Number(voiceVolumeInput.value) });
    });
  }
  if (voiceTestPassBtn) {
    voiceTestPassBtn.addEventListener("click", () => void runVoiceTest("pass"));
  }
  if (voiceTestFailBtn) {
    voiceTestFailBtn.addEventListener("click", () => void runVoiceTest("fail"));
  }

  // Console bus events from app.js
  window.addEventListener("console:state", (event) => {
    void handleConsoleState(event.detail);
  });
  window.addEventListener("console:unwrapped", (event) => {
    handleLiveCapture(event.detail);
  });
  window.addEventListener("inspection:open-history", (event) => {
    const folderName = event.detail?.folderName;
    if (!folderName) return;
    if (historyCollapsed) {
      historyCollapsed = false;
      applyHistoryCollapsed();
    }
    void refreshHistory({ silent: true, forceRender: true }).then(() => {
      void selectHistoryRecord(folderName);
    });
  });
  window.addEventListener("console:accesschange", () => {
    enrollSection.open = isAdmin() || sampleCapture.active || !form.hidden;
    if (isAdmin()) {
      void loadVoiceSettings();
      renderHistoryList();
    } else {
      // Neither trial results nor unfinished destructive actions belong on the line.
      closeHistoryDeleteConfirm();
      setHistoryBatchMode(false);
      deleteConfirm.hidden = true;
      limits.closest("details").open = false;
      if (historyRecord) {
        delete historyRecord.replay;
        historyRecord.showReplay = false;
      }
      error = "";
    }
    root.querySelector(".inspection-sidebar").scrollTop = 0;
    if (settings) showSettings(settings);
    renderCurrentSurface();
    void syncInspectionState();
  });
  window.addEventListener("console:viewchange", (event) => {
    if (event.detail?.view === "inspection") {
      void refreshHistory({ silent: historyLoadedOnce });
      if (!voiceState) void loadVoiceSettings({ refresh: false, silent: true });
      requestAnimationFrame(() => {
        sizeImages();
        drawOverlay();
        drawTemplateOverlay();
      });
    }
  });

  window.addEventListener("inspection:storage-updated", (event) => {
    const nextStorage = event.detail;
    if (!nextStorage || typeof nextStorage !== "object") return;
    classifyStorageState = nextStorage;
    if (settings) settings.classified_storage = nextStorage;
    renderClassifyStorageSettings();
  });

  // Initial bootstrap & automatic background sync
  applyHistoryCollapsed();
  renderClassifyStorageSettings();
  renderVoiceSettings();
  api().then((data) => {
    showSettings(data.state, data.mode, data.sample_capture);
    renderCurrentSurface();
    showStatus();
  }).catch((err) => {
    error = err.message;
    showStatus();
  });
  void refreshHistory({ silent: true }).then(() => {
    const requestedHistory = new URLSearchParams(window.location.search).get("history");
    if (requestedHistory) {
      if (historyCollapsed) {
        historyCollapsed = false;
        applyHistoryCollapsed();
      }
      void selectHistoryRecord(requestedHistory);
    }
  });

  window.setInterval(() => {
    if (!root.hidden && !document.hidden) {
      void refreshHistory({ silent: true, background: true });
    }
  }, HISTORY_AUTO_REFRESH_MS);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !root.hidden) {
      void refreshHistory({ silent: true, background: true });
    }
  });

  const initialServerState = window.consoleBus?.getServerState?.();
  if (initialServerState) {
    void handleConsoleState(initialServerState);
  }
})();
