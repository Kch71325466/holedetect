(() => {
  "use strict";

  const DEFAULT_CAMERA_SERIALS = ["DB0959183", "DB2692106", "DB0426965", "DB0426961"];
  const CAMERA_NAMES = ["cam_0", "cam_90", "cam_180", "cam_270"];
  const CAMERA_ANGLES = [0, 90, 180, 270];
  const CAMERA_CLOCK_LABELS = ["12点钟", "9点钟", "6点钟", "3点钟"];
  const CAMERA_CLOCK_SHORT = ["12点", "9点", "6点", "3点"];
  const CAMERA_DIRECTIONS = ["正上方", "正左侧", "正下方", "正右侧"];
  const SERIAL_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]*$/;
  const STORAGE_KEY = "hikrobotCapture.ui.v1";

  const ui = {
    adminEntry: document.getElementById("adminEntryBtn"),
    adminExit: document.getElementById("adminExitBtn"),
    adminLogin: document.getElementById("adminLoginDialog"),
    adminForm: document.getElementById("adminLoginForm"),
    adminPassword: document.getElementById("adminPassword"),
    adminSetupHint: document.getElementById("adminSetupHint"),
    adminLoginError: document.getElementById("adminLoginError"),
    adminSubmit: document.getElementById("adminLoginSubmit"),
    inspectionDebugTab: document.getElementById("inspectionDebugTab"),
    singleViewTab: document.getElementById("singleViewTab"),
    quadViewTab: document.getElementById("quadViewTab"),
    unwrappedViewTab: document.getElementById("unwrappedViewTab"),
    inspectionViewTab: document.getElementById("inspectionViewTab"),
    dailyStatsViewTab: document.getElementById("dailyStatsViewTab"),
    consoleMainLayout: document.getElementById("consoleMainLayout"),
    inspectionView: document.getElementById("inspectionView"),
    dailyStatsView: document.getElementById("dailyStatsView"),
    unwrappedView: document.getElementById("unwrappedView"),
    unwrappedImage: document.getElementById("unwrappedImage"),
    unwrapSizeForm: document.getElementById("unwrapSizeForm"),
    unwrapSizePreset: document.getElementById("unwrapSizePreset"),
    unwrapSizeActive: document.getElementById("unwrapSizeActive"),
    unwrapWidth: document.getElementById("unwrapWidth"),
    unwrapHeight: document.getElementById("unwrapHeight"),
    unwrapCustomDims: document.getElementById("unwrapCustomDims"),
    unwrapSizeHint: document.getElementById("unwrapSizeHint"),
    applyUnwrapSize: document.getElementById("applyUnwrapSize"),
    unwrappedMeta: document.getElementById("unwrappedMeta"),
    unwrappedPlaceholder: document.getElementById("unwrappedPlaceholder"),
    unwrappedScroll: document.getElementById("unwrappedScroll"),
    unwrappedZoomOutBtn: document.getElementById("unwrappedZoomOutBtn"),
    unwrappedFitBtn: document.getElementById("unwrappedFitBtn"),
    unwrappedZoomInBtn: document.getElementById("unwrappedZoomInBtn"),
    unwrappedOpenOutputBtn: document.getElementById("unwrappedOpenOutputBtn"),
    unwrappedTrainingBtn: document.getElementById("unwrappedTrainingBtn"),
    trainingReview: document.getElementById("trainingReview"),
    clockTime: document.getElementById("clockTime"),
    clockDate: document.getElementById("clockDate"),
    appFullscreenBtn: document.getElementById("appFullscreenBtn"),
    appFullscreenLabel: document.getElementById("appFullscreenLabel"),
    sdkBadgeDot: document.getElementById("sdkBadgeDot"),
    sdkBadgeText: document.getElementById("sdkBadgeText"),
    onlineSummary: document.getElementById("onlineSummary"),
    refreshBtn: document.getElementById("refreshBtn"),
    connectAllBtn: document.getElementById("connectAllBtn"),
    disconnectAllBtn: document.getElementById("disconnectAllBtn"),
    openCameraMappingBtn: document.getElementById("openCameraMappingBtn"),
    quickRemapBtn: document.getElementById("quickRemapBtn"),
    cameraMappingModal: document.getElementById("cameraMappingModal"),
    cameraMappingRef: document.getElementById("cameraMappingRef"),
    closeCameraMappingBtn: document.getElementById("closeCameraMappingBtn"),
    mappingLockBanner: document.getElementById("mappingLockBanner"),
    mappingDiscoveredCount: document.getElementById("mappingDiscoveredCount"),
    mappingRefreshDevicesBtn: document.getElementById("mappingRefreshDevicesBtn"),
    mappingTargetHint: document.getElementById("mappingTargetHint"),
    mappingDiscoveredList: document.getElementById("mappingDiscoveredList"),
    mappingRows: document.getElementById("mappingRows"),
    mappingAllowOffline: document.getElementById("mappingAllowOffline"),
    mappingFeedback: document.getElementById("mappingFeedback"),
    mappingCancelBtn: document.getElementById("mappingCancelBtn"),
    mappingBindAllBtn: document.getElementById("mappingBindAllBtn"),
    ringNodes: [0, 1, 2, 3].map((idx) => document.getElementById(`ringNode${idx}`)),
    ringSerials: [0, 1, 2, 3].map((idx) => document.getElementById(`ringSerial${idx}`)),
    cameraList: document.getElementById("cameraList"),
    viewGrid: document.getElementById("viewGrid"),
    stageCameraName: document.getElementById("stageCameraName"),
    stageCameraDetail: document.getElementById("stageCameraDetail"),
    stageLiveDot: document.getElementById("stageLiveDot"),
    previewBtn: document.getElementById("previewBtn"),
    acquireBtn: document.getElementById("acquireBtn"),
    batchFlash: document.getElementById("batchFlash"),
    currentModeLabel: document.getElementById("currentModeLabel"),
    pipeCount: document.getElementById("pipeCount"),
    savedCount: document.getElementById("savedCount"),
    outputPath: document.getElementById("outputPath"),
    selectedIndexChip: document.getElementById("selectedIndexChip"),
    controlDeviceState: document.getElementById("controlDeviceState"),
    controlDeviceName: document.getElementById("controlDeviceName"),
    controlDeviceSerial: document.getElementById("controlDeviceSerial"),
    parameterState: document.getElementById("parameterState"),
    exposureInput: document.getElementById("exposureInput"),
    gainInput: document.getElementById("gainInput"),
    lineRateInput: document.getElementById("lineRateInput"),
    triggerSourceSelect: document.getElementById("triggerSourceSelect"),
    polaritySelect: document.getElementById("polaritySelect"),
    applyParamsBtn: document.getElementById("applyParamsBtn"),
    acquisitionState: document.getElementById("acquisitionState"),
    headDelayInput: document.getElementById("headDelayInput"),
    tailDelayInput: document.getElementById("tailDelayInput"),
    noSignalInput: document.getElementById("noSignalInput"),
    streamAlignInput: document.getElementById("streamAlignInput"),
    startAcquisitionBtn: document.getElementById("startAcquisitionBtn"),
    storageState: document.getElementById("storageState"),
    outputDirInput: document.getElementById("outputDirInput"),
    folderPrefixInput: document.getElementById("folderPrefixInput"),
    chooseOutputDirBtn: document.getElementById("chooseOutputDirBtn"),
    storageName: document.getElementById("storageName"),
    storageSummaryNote: document.getElementById("storageSummaryNote"),
    captureClassifyBox: document.getElementById("captureClassifyBox"),
    captureClassifyToggle: document.getElementById("captureClassifyToggle"),
    captureClassifyToggleText: document.getElementById("captureClassifyToggleText"),
    captureClassifyMode: document.getElementById("captureClassifyMode"),
    captureClassifyByDate: document.getElementById("captureClassifyByDate"),
    captureClassifyByTemplate: document.getElementById("captureClassifyByTemplate"),
    captureClassifyPreview: document.getElementById("captureClassifyPreview"),
    openOutputBtn: document.getElementById("openOutputBtn"),
    clearLogBtn: document.getElementById("clearLogBtn"),
    eventList: document.getElementById("eventList"),
    footerDot: document.getElementById("footerDot"),
    footerStatus: document.getElementById("footerStatus"),
    footerMode: document.getElementById("footerMode"),
    footerOnline: document.getElementById("footerOnline"),
    footerPipes: document.getElementById("footerPipes"),
    footerDirectory: document.getElementById("footerDirectory"),
    historySummary: document.getElementById("historySummary"),
    historyList: document.getElementById("historyList"),
    historyEmpty: document.getElementById("historyEmpty"),
    toastStack: document.getElementById("toastStack"),
    cameraCardTemplate: document.getElementById("cameraCardTemplate")
  };

  const savedUi = (() => {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}"); }
    catch { return {}; }
  })();
  const workerViews = ["inspection", "daily"];
  const adminViews = ["single", "quad", "unwrapped", "inspection"];
  const requestedView = new URLSearchParams(window.location.search).get("view")
    || window.location.hash.replace(/^#/, "");
  // A new page is always locked, even with an old saved camera view or a deep link.
  const initialView = workerViews.includes(requestedView) ? requestedView : "inspection";
  let returnView = initialView;
  const restartHint = "旧版服务仍在运行。请停止检测和采集，等待保存完成，在原启动窗口按 Ctrl+C 退出，再运行「一键部署启动.bat」并刷新网页。";
  let outdatedConsole = false;
  let adminToken = "";
  let adminActivity = false;
  let lockTimer;
  let idleMs;
  const isAdmin = () => Boolean(adminToken);
  const state = {
    selected: Number.isInteger(savedUi.selected) ? savedUi.selected : 0,
    view: initialView,
    server: null,
    cards: [],
    viewports: [],
    previewImages: [null, null, null, null],
    previewInFlight: [false, false, false, false],
    inputDirty: false,
    unwrapSizeDirty: false,
    unwrapSizeSaving: false,
    classifyStorage: null,
    classifyStorageBusy: false,
    actionBusy: false,
    previousPipeCount: 0,
    latestUnwrappedPipeId: "",
    latestUnwrappedRevision: "",
    latestUnwrappedAt: "",
    retryUnwrappedImage: false,
    pendingUnwrappedReveal: false,
    logsSignature: "",
    historySignature: "",
    pollTimer: null,
    previewTimer: null,
    renderTimer: null,
    mappingOpen: false,
    mappingBusy: false,
    mappingActiveSlot: 0,
    mappingData: null,
    mappingDirty: [false, false, false, false],
    mappingRowEls: [],
    mappingInputs: [],
    mappingBindBtns: [],
    mappingStatusEls: [],
    mappingHintEls: []
  };

  let flashTimer = null;

  function saveUiState() {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ selected: state.selected }));
  }

  function buildUi() {
    for (let index = 0; index < 4; index += 1) {
      const card = ui.cameraCardTemplate.content.firstElementChild.cloneNode(true);
      card.dataset.index = String(index);
      card.querySelector(".camera-name").textContent = CAMERA_NAMES[index];
      const anglePill = card.querySelector(".camera-angle-pill");
      if (anglePill) anglePill.textContent = `${CAMERA_ANGLES[index]}° · ${CAMERA_CLOCK_SHORT[index]}`;
      card.querySelector(".camera-serial").textContent = `SN ${DEFAULT_CAMERA_SERIALS[index]}`;
      card.querySelector(".camera-select-surface").addEventListener("click", () => selectCamera(index));
      card.querySelector(".camera-connect-button").addEventListener("click", (event) => {
        event.stopPropagation();
        toggleConnection(index);
      });
      ui.cameraList.appendChild(card);
      state.cards.push(card);

      const viewport = document.createElement("div");
      viewport.className = "viewport offline";
      viewport.dataset.index = String(index);
      viewport.innerHTML = `
        <canvas></canvas>
        <div class="viewport-topline">
          <span class="viewport-id"><span class="viewport-live-dot"></span><span class="viewport-name">${CAMERA_NAMES[index]}</span></span>
          <span class="viewport-badge">NO SIGNAL</span>
        </div>
        <div class="viewport-bottomline">
          <span class="viewport-meta viewport-resolution">-- × --</span>
          <span class="viewport-meta viewport-stats">MVS 未连接</span>
        </div>
        <div class="viewport-empty">
          <div class="empty-core">
            <strong>未检测到相机</strong>
            <span>CHECK MVS / POE / CAMERA IP</span>
          </div>
        </div>`;
      viewport.addEventListener("click", () => selectCamera(index));
      ui.viewGrid.appendChild(viewport);
      state.viewports.push(viewport);
    }
    state.selected = Math.min(3, Math.max(0, state.selected));
    buildMappingRows();
    setView(state.view);
  }

  function validateSerialHint(raw) {
    const text = String(raw || "").trim();
    if (!text) return { ok: false, reason: "请输入相机序列号" };
    if (/\s/.test(text)) return { ok: false, reason: "序列号不能包含空格" };
    if (!SERIAL_PATTERN.test(text)) return { ok: false, reason: "仅支持英文字母、数字、短横线(-)或下划线(_)" };
    if (text.length < 6 || text.length > 32) return { ok: false, reason: `长度应为 6～32 位（当前 ${text.length} 位）` };
    if (!/\d/.test(text)) return { ok: false, reason: "序列号中必须包含数字" };
    const upper = text.toUpperCase();
    if (new Set(upper.split("")).size === 1) return { ok: false, reason: "序列号不能为全相同字符" };
    return { ok: true, normalized: upper, reason: "" };
  }

  function currentMappingSlots() {
    const serverCameras = state.server?.cameras || [];
    const mappingSlots = Array.isArray(state.mappingData?.slots) ? state.mappingData.slots : [];
    return [0, 1, 2, 3].map((slot) => {
      const cam = serverCameras[slot] || mappingSlots[slot] || {};
      return {
        slot,
        angle: cam.angle ?? CAMERA_ANGLES[slot],
        name: cam.name || CAMERA_NAMES[slot],
        clock_position: cam.clock_position || CAMERA_CLOCK_LABELS[slot],
        direction: cam.direction || CAMERA_DIRECTIONS[slot],
        serial: cam.serial || DEFAULT_CAMERA_SERIALS[slot],
        status: cam.status || "offline",
        model: cam.model || "MV-CL024-91GM",
        ip: cam.ip || "",
        detected: Boolean(cam.detected),
        detected_model: cam.detected_model || "",
        detected_ip: cam.detected_ip || "",
      };
    });
  }

  function currentDiscoveredDevices() {
    if (Array.isArray(state.server?.discovered_devices)) {
      return state.server.discovered_devices;
    }
    return Array.isArray(state.mappingData?.discovered_devices) ? state.mappingData.discovered_devices : [];
  }

  function currentMappingLockState() {
    if (state.mappingData?.locked) {
      return { locked: true, reason: state.mappingData.lock_reason || "当前状态不可修改序列号映射" };
    }
    if (state.server?.mode === "acquisition") {
      return { locked: true, reason: "正在触发采集，请先停止采集后再修改序列号映射" };
    }
    return { locked: false, reason: "" };
  }

  function buildMappingRows() {
    if (!ui.mappingRows) return;
    ui.mappingRows.innerHTML = "";
    state.mappingRowEls = [];
    state.mappingInputs = [];
    state.mappingBindBtns = [];
    state.mappingStatusEls = [];
    state.mappingHintEls = [];

    for (let slot = 0; slot < 4; slot += 1) {
      const row = document.createElement("div");
      row.className = `mapping-row${slot === state.mappingActiveSlot ? " active" : ""}`;
      row.dataset.slot = String(slot);
      row.innerHTML = `
        <div class="mapping-row-head">
          <div class="mapping-row-title">
            <span class="mapping-angle-badge">${CAMERA_ANGLES[slot]}°</span>
            <span class="mapping-row-pos">${CAMERA_CLOCK_LABELS[slot]} · ${CAMERA_DIRECTIONS[slot]}</span>
            <span class="mapping-row-cam">${CAMERA_NAMES[slot]}</span>
          </div>
          <span class="mapping-row-status">未发现</span>
        </div>
        <div class="mapping-row-controls">
          <input class="mapping-serial-input" type="text" maxlength="32" spellcheck="false" autocomplete="off"
                 aria-label="${CAMERA_ANGLES[slot]}度相机序列号" placeholder="输入 ${CAMERA_ANGLES[slot]}° 相机序列号，例如 DB0959183">
          <button class="mapping-bind-one-btn" type="button">绑定</button>
        </div>
        <div class="mapping-row-hint">等待读取绑定状态…</div>
      `;
      const input = row.querySelector(".mapping-serial-input");
      const bindBtn = row.querySelector(".mapping-bind-one-btn");
      const statusEl = row.querySelector(".mapping-row-status");
      const hintEl = row.querySelector(".mapping-row-hint");

      row.addEventListener("click", () => setMappingActiveSlot(slot, false));
      input.addEventListener("focus", () => setMappingActiveSlot(slot, false));
      input.addEventListener("input", () => {
        state.mappingDirty[slot] = true;
        renderMappingHints();
      });
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          void bindSingleAngle(slot);
        }
      });
      bindBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        setMappingActiveSlot(slot, false);
        void bindSingleAngle(slot);
      });

      ui.mappingRows.appendChild(row);
      state.mappingRowEls.push(row);
      state.mappingInputs.push(input);
      state.mappingBindBtns.push(bindBtn);
      state.mappingStatusEls.push(statusEl);
      state.mappingHintEls.push(hintEl);
    }

    ui.ringNodes.forEach((node, slot) => {
      if (!node) return;
      node.addEventListener("click", () => setMappingActiveSlot(slot, true));
    });
  }

  function setMappingActiveSlot(slot, focusInput = false) {
    const next = Math.min(3, Math.max(0, Number(slot) || 0));
    state.mappingActiveSlot = next;
    state.mappingRowEls.forEach((row, idx) => row.classList.toggle("active", idx === next));
    ui.ringNodes.forEach((node, idx) => {
      if (node) node.classList.toggle("active", idx === next);
    });
    if (ui.mappingTargetHint) {
      ui.mappingTargetHint.innerHTML = `点击下方在线设备，可快速填入当前选中的 <strong>${CAMERA_ANGLES[next]}°（${CAMERA_NAMES[next]} · ${CAMERA_CLOCK_LABELS[next]}）</strong>`;
    }
    if (focusInput && state.mappingInputs[next]) {
      state.mappingInputs[next].focus();
      state.mappingInputs[next].select();
    }
  }

  function showMappingFeedback(type, message) {
    if (!ui.mappingFeedback) return;
    if (!message) {
      ui.mappingFeedback.hidden = true;
      ui.mappingFeedback.textContent = "";
      ui.mappingFeedback.className = "mapping-feedback";
      return;
    }
    ui.mappingFeedback.hidden = false;
    ui.mappingFeedback.className = `mapping-feedback ${type}`;
    ui.mappingFeedback.textContent = message;
  }

  function renderMappingHints() {
    if (!state.mappingInputs.length) return;
    const slots = currentMappingSlots();
    const discovered = currentDiscoveredDevices();
    const discoveredByUpper = new Map(discovered.map((item) => [String(item.serial || "").toUpperCase(), item]));
    const normalizedValues = state.mappingInputs.map((input) => String(input.value || "").trim().toUpperCase());

    for (let slot = 0; slot < 4; slot += 1) {
      const row = state.mappingRowEls[slot];
      const hintEl = state.mappingHintEls[slot];
      const slotInfo = slots[slot];
      const raw = state.mappingInputs[slot].value;
      const check = validateSerialHint(raw);
      const savedUpper = String(slotInfo?.serial || "").toUpperCase();

      row.classList.remove("has-error");
      if (!check.ok) {
        row.classList.add("has-error");
        hintEl.className = "mapping-row-hint error";
        hintEl.textContent = `格式不合理：${check.reason}`;
        continue;
      }

      const dupSlot = normalizedValues.findIndex((val, idx) => idx !== slot && val && val === check.normalized);
      if (dupSlot !== -1) {
        row.classList.add("has-error");
        hintEl.className = "mapping-row-hint error";
        hintEl.textContent = `与 ${CAMERA_ANGLES[dupSlot]}°（${CAMERA_NAMES[dupSlot]}）输入重复，请确保四路序列号唯一`;
        continue;
      }

      const matchedDevice = discoveredByUpper.get(check.normalized);
      const changed = check.normalized !== savedUpper;
      if (matchedDevice) {
        hintEl.className = "mapping-row-hint ok";
        hintEl.textContent = changed
          ? `✓ 已匹配 MVS 在线设备（${matchedDevice.model || "MV-CL024-91GM"} · ${matchedDevice.ip || "已发现"}），点击「绑定」生效`
          : `已绑定 · MVS 已发现（${matchedDevice.ip || slotInfo?.ip || "在线"}）`;
      } else if (changed) {
        hintEl.className = "mapping-row-hint warn";
        hintEl.textContent = ui.mappingAllowOffline?.checked
          ? "已修改（离线预绑定模式），点击「绑定」保存"
          : "已修改，未在当前 MVS 列表中看到此序列号；若未通电可勾选下方「允许离线预绑定」";
      } else {
        hintEl.className = "mapping-row-hint";
        hintEl.textContent = slotInfo?.status === "online"
          ? `当前已连接（${slotInfo.ip || "在线"}）`
          : "当前已保存此绑定，尚未检测到该设备上线";
      }
    }
  }

  function renderCameraMappingModal(syncInputs = false) {
    if (!ui.cameraMappingModal) return;
    const slots = currentMappingSlots();
    const discovered = currentDiscoveredDevices();
    const lockState = currentMappingLockState();

    if (ui.cameraMappingRef && state.mappingData?.reference) {
      ui.cameraMappingRef.textContent = `基准：${state.mappingData.reference}`;
    }

    if (ui.mappingLockBanner) {
      ui.mappingLockBanner.hidden = !lockState.locked;
      ui.mappingLockBanner.textContent = lockState.reason || "";
    }

    slots.forEach((slotInfo, slot) => {
      const node = ui.ringNodes[slot];
      const serialSpan = ui.ringSerials[slot];
      const isOnline = slotInfo.status === "online";
      const isDetected = Boolean(slotInfo.detected);
      if (node) {
        node.classList.toggle("online", isOnline);
        node.classList.toggle("detected", !isOnline && isDetected);
      }
      if (serialSpan) serialSpan.textContent = slotInfo.serial || "--";

      const statusEl = state.mappingStatusEls[slot];
      if (statusEl) {
        statusEl.textContent = isOnline ? "已在线" : isDetected ? "MVS已发现" : "未发现";
        statusEl.className = `mapping-row-status${isOnline ? " online" : isDetected ? " detected" : ""}`;
      }

      const input = state.mappingInputs[slot];
      if (input) {
        if (syncInputs || !state.mappingDirty[slot]) {
          input.value = slotInfo.serial || "";
        }
        input.disabled = state.mappingBusy || lockState.locked;
      }

      const bindBtn = state.mappingBindBtns[slot];
      if (bindBtn) {
        bindBtn.disabled = state.mappingBusy || lockState.locked;
      }
    });

    if (ui.mappingBindAllBtn) ui.mappingBindAllBtn.disabled = state.mappingBusy || lockState.locked;
    if (ui.mappingRefreshDevicesBtn) ui.mappingRefreshDevicesBtn.disabled = state.mappingBusy || !state.server?.sdk_ready;
    if (ui.mappingAllowOffline) ui.mappingAllowOffline.disabled = state.mappingBusy || lockState.locked;

    if (ui.mappingDiscoveredCount) {
      ui.mappingDiscoveredCount.textContent = `${discovered.length} 台`;
    }

    if (ui.mappingDiscoveredList) {
      ui.mappingDiscoveredList.innerHTML = "";
      if (!discovered.length) {
        const empty = document.createElement("div");
        empty.className = "mapping-discovered-empty";
        empty.textContent = state.server?.sdk_ready
          ? "当前 MVS 未发现任何相机。请确认 PoE 供电、网线与 IP 后点击「刷新设备」，或勾选右侧「允许离线预绑定」。"
          : "MVS SDK 当前不可用。可勾选右侧「允许离线预绑定」预先录入四路序列号。";
        ui.mappingDiscoveredList.appendChild(empty);
      } else {
        discovered.forEach((dev) => {
          const btn = document.createElement("button");
          btn.type = "button";
          const isUnbound = dev.bound_angle === null || dev.bound_angle === undefined;
          btn.className = `discovered-chip${isUnbound ? " unbound" : ""}`;
          btn.disabled = state.mappingBusy || lockState.locked;
          btn.title = `点击将 ${dev.serial} 填入当前选中的角度输入框`;
          btn.innerHTML = `
            <span class="discovered-chip-main">
              <span class="discovered-chip-sn"></span>
              <span class="discovered-chip-meta"></span>
            </span>
            <span class="discovered-chip-badge ${isUnbound ? "unbound" : "bound"}"></span>
          `;
          btn.querySelector(".discovered-chip-sn").textContent = dev.serial;
          btn.querySelector(".discovered-chip-meta").textContent = `${dev.model || "MV-CL024-91GM"} · ${dev.ip || "--"}`;
          btn.querySelector(".discovered-chip-badge").textContent = isUnbound
            ? "未绑定 · 新相机"
            : `已绑 ${dev.bound_angle}°`;
          btn.addEventListener("click", () => {
            const target = state.mappingActiveSlot;
            const input = state.mappingInputs[target];
            if (!input || input.disabled) return;
            input.value = dev.serial;
            state.mappingDirty[target] = true;
            input.focus();
            renderMappingHints();
          });
          ui.mappingDiscoveredList.appendChild(btn);
        });
      }
    }

    setMappingActiveSlot(state.mappingActiveSlot, false);
    renderMappingHints();
  }

  async function loadCameraMapping(refresh = false) {
    if (!ui.cameraMappingModal) return;
    state.mappingBusy = true;
    renderCameraMappingModal(false);
    try {
      const data = await apiRequest(`/api/camera-mapping${refresh ? "?refresh=1" : ""}`);
      if (data.mapping) state.mappingData = data.mapping;
      renderCameraMappingModal(false);
    } catch (error) {
      showMappingFeedback("error", error.message || "读取序列号映射失败");
    } finally {
      state.mappingBusy = false;
      renderCameraMappingModal(false);
    }
  }

  async function openCameraMapping(initialSlot = state.selected) {
    if (!isAdmin() || !ui.cameraMappingModal) return;
    state.mappingOpen = true;
    state.mappingActiveSlot = Math.min(3, Math.max(0, Number(initialSlot) || 0));
    state.mappingDirty = [false, false, false, false];
    showMappingFeedback("", "");
    ui.cameraMappingModal.hidden = false;
    renderCameraMappingModal(true);
    setMappingActiveSlot(state.mappingActiveSlot, true);
    await loadCameraMapping(Boolean(state.server?.sdk_ready));
  }

  function closeCameraMapping() {
    if (!ui.cameraMappingModal || state.mappingBusy) return;
    state.mappingOpen = false;
    ui.cameraMappingModal.hidden = true;
    showMappingFeedback("", "");
  }

  async function bindSingleAngle(slot) {
    if (state.mappingBusy) return;
    const input = state.mappingInputs[slot];
    if (!input) return;
    state.mappingBusy = true;
    renderCameraMappingModal(false);
    showMappingFeedback("", "");
    try {
      const data = await apiRequest("/api/camera-mapping", {
        angle: CAMERA_ANGLES[slot],
        serial: input.value,
        allow_offline: Boolean(ui.mappingAllowOffline?.checked),
        refresh: true,
      });
      if (data.mapping) state.mappingData = data.mapping;
      state.mappingDirty[slot] = false;
      const warnings = Array.isArray(data.warnings) && data.warnings.length ? `\n提示：${data.warnings.join("；")}` : "";
      showMappingFeedback(warnings ? "warn" : "success", `✓ ${data.message || "绑定成功"}${warnings}`);
      showToast("绑定成功", data.message || `${CAMERA_ANGLES[slot]}° 序列号已绑定。`, "success");
      renderCameraMappingModal(false);
    } catch (error) {
      const msg = error.message || String(error);
      showMappingFeedback("error", `绑定未通过：${msg}`);
      showToast("序列号校验未通过", msg, "error");
    } finally {
      state.mappingBusy = false;
      renderCameraMappingModal(false);
    }
  }

  async function bindAllAngles() {
    if (state.mappingBusy) return;
    const mapping = {};
    for (let slot = 0; slot < 4; slot += 1) {
      mapping[String(CAMERA_ANGLES[slot])] = state.mappingInputs[slot]?.value || "";
    }
    state.mappingBusy = true;
    renderCameraMappingModal(false);
    showMappingFeedback("", "");
    try {
      const data = await apiRequest("/api/camera-mapping", {
        mapping,
        allow_offline: Boolean(ui.mappingAllowOffline?.checked),
        refresh: true,
      });
      if (data.mapping) state.mappingData = data.mapping;
      state.mappingDirty = [false, false, false, false];
      const warnings = Array.isArray(data.warnings) && data.warnings.length ? `\n提示：${data.warnings.join("；")}` : "";
      showMappingFeedback(warnings ? "warn" : "success", `✓ ${data.message || "全部角度绑定成功"}${warnings}`);
      showToast("绑定成功", data.message || "四路相机序列号映射已保存。", "success");
      renderCameraMappingModal(true);
    } catch (error) {
      const msg = error.message || String(error);
      showMappingFeedback("error", `绑定未通过：${msg}`);
      showToast("序列号校验未通过", msg, "error");
    } finally {
      state.mappingBusy = false;
      renderCameraMappingModal(false);
    }
  }

  function selectCamera(index) {
    state.selected = index;
    state.inputDirty = false;
    if (state.view === "single") updateViewportVisibility();
    updateSelectedCard();
    renderCameraInfo();
    syncInputsFromConfig(state.server);
    updateActionButtons();
    saveUiState();
  }

  function setView(view) {
    if (!(isAdmin() ? adminViews : workerViews).includes(view)) return;
    state.view = view;
    const isInspection = state.view === "inspection";
    const isDaily = state.view === "daily";
    const isStandaloneBoard = isInspection || isDaily;
    const showCameras = state.view === "single" || state.view === "quad";
    if (ui.consoleMainLayout) ui.consoleMainLayout.hidden = isStandaloneBoard;
    if (ui.inspectionView) ui.inspectionView.hidden = !isInspection;
    if (ui.dailyStatsView) ui.dailyStatsView.hidden = !isDaily;
    ui.viewGrid.classList.toggle("hidden", !showCameras);
    ui.unwrappedView.classList.toggle("hidden", state.view !== "unwrapped");
    ui.viewGrid.classList.toggle("quad", state.view === "quad");
    ui.viewGrid.classList.toggle("single", state.view !== "quad");
    ui.singleViewTab.classList.toggle("active", state.view === "single");
    ui.quadViewTab.classList.toggle("active", state.view === "quad");
    ui.unwrappedViewTab.classList.toggle("active", state.view === "unwrapped");
    ui.inspectionViewTab.classList.toggle("active", isInspection && !isAdmin());
    ui.inspectionDebugTab.classList.toggle("active", isInspection && isAdmin());
    for (const tab of document.querySelectorAll(".view-tab")) {
      tab.setAttribute("aria-pressed", String(tab.classList.contains("active")));
    }
    if (ui.dailyStatsViewTab) ui.dailyStatsViewTab.classList.toggle("active", isDaily);
    updateViewportVisibility();
    updateSelectedCard();
    if (showCameras) renderFrames();
    window.dispatchEvent(new CustomEvent("console:viewchange", { detail: { view: state.view } }));
  }

  function fitUnwrappedWidth() {
    const image = ui.unwrappedImage;
    if (!image || !image.naturalWidth) return;
    image.parentElement.style.width = "100%";
    image.parentElement.style.maxWidth = `${image.naturalWidth}px`;
  }

  function changeUnwrappedZoom(delta) {
    const image = ui.unwrappedImage;
    if (image.hidden || !image.naturalWidth) return;
    const scale = Math.min(4, Math.max(0.1, image.clientWidth / image.naturalWidth + delta));
    image.parentElement.style.maxWidth = "none";
    image.parentElement.style.width = `${Math.round(image.naturalWidth * scale)}px`;
  }

  function showUnwrapSize(spec) {
    if (!spec) return;
    const select = ui.unwrapSizePreset;
    const signature = `${spec.max_width}x${spec.max_height}`;
    if (select.dataset.reference !== signature) {
      const options = spec.presets.map(p => new Option(`${p.label}　${p.width} × ${p.height}`, `${p.width}x${p.height}`));
      select.replaceChildren(...options, new Option("自定义宽高…", "custom"));
      select.dataset.reference = signature;
      ui.unwrapWidth.min = spec.min_width; ui.unwrapWidth.max = spec.max_width;
      ui.unwrapHeight.min = spec.min_height; ui.unwrapHeight.max = spec.max_height;
    }
    // Keep a partially typed size intact when the camera changes or /api/state is polled.
    if (!state.unwrapSizeDirty) {
      const match = spec.presets.some(p => p.width === spec.width && p.height === spec.height);
      select.value = match ? `${spec.width}x${spec.height}` : "custom";
      ui.unwrapWidth.value = spec.width;
      ui.unwrapHeight.value = spec.height;
    }
    const custom = select.value === "custom";
    if (!custom) [ui.unwrapWidth.value, ui.unwrapHeight.value] = select.value.split("x");
    ui.unwrapCustomDims.hidden = !custom;
    select.disabled = state.unwrapSizeSaving;
    ui.unwrapWidth.disabled = ui.unwrapHeight.disabled = !custom || state.unwrapSizeSaving;
    const w = ui.unwrapWidth.valueAsNumber, h = ui.unwrapHeight.valueAsNumber;
    const valid = Number.isInteger(w) && w >= spec.min_width && w <= spec.max_width &&
      Number.isInteger(h) && h >= spec.min_height && h <= spec.max_height;
    ui.unwrapSizeActive.textContent = `当前 ${spec.width} × ${spec.height}`;
    ui.unwrapSizeActive.className = "tiny-status ok";
    ui.applyUnwrapSize.disabled = state.unwrapSizeSaving || !valid || (w === spec.width && h === spec.height);
    ui.unwrapSizeHint.textContent = valid
      ? `输出像素量为原档的 ${Number((100 * w * h / (spec.max_width * spec.max_height)).toFixed(1))}%。` +
        (Math.abs(w / spec.max_width - h / spec.max_height) > 0.001 ? "宽高未等比缩放，孔的外形比例会改变。" : "")
      : `请输入整数：宽 ${spec.min_width}–${spec.max_width}，高 ${spec.min_height}–${spec.max_height}。`;
  }

  async function saveUnwrapSize(event) {
    event.preventDefault();
    if (ui.applyUnwrapSize.disabled || !state.server?.unwrap_size) return;
    const size = {width: ui.unwrapWidth.valueAsNumber, height: ui.unwrapHeight.valueAsNumber};
    state.unwrapSizeSaving = true;
    showUnwrapSize(state.server.unwrap_size);
    try {
      await apiRequest("/api/unwrap-size", size);
      state.unwrapSizeDirty = false;
      showToast("展开尺寸已保存", `下一根钢管起使用 ${size.width} × ${size.height}。`, "success");
    } catch (error) {
      showToast("展开尺寸未保存", error.message, "error");
    } finally {
      state.unwrapSizeSaving = false;
      showUnwrapSize(state.server.unwrap_size);
    }
  }

  let lastTrainingSample = null;

  function updateTrainingButton(button, folderName, capturedAt, ready, label = "") {
    const server = state.server;
    const saving = folderName && folderName === server?.save_pipe_id && server.save_phase !== "completed";
    const outputPath = server?.output_path;
    const latest = server?.latest_unwrapped;
    const changedDisk = latest?.pipe_id === folderName && latest?.output_path && latest.output_path !== outputPath;
    if (lastTrainingSample && lastTrainingSample.output_path === outputPath &&
        lastTrainingSample.folder_name === folderName && lastTrainingSample.captured_at === capturedAt) {
      label = lastTrainingSample.label;
    }
    const text = label ? `已存训练样本 · ${label}` : "保存训练样本";
    if (button.textContent !== text) button.textContent = text;
    button.toggleAttribute("data-saved", Boolean(label));
    button.disabled = Boolean(label) || changedDisk || !ready || !outputPath || !folderName || !capturedAt || saving || folderName.startsWith("incomplete_");
    if (changedDisk) {
      button.title = "存储目录已更改，请选择新目录的采集记录";
      return;
    }
    if (label) {
      button.title = `该批次已按人工审核结果「${label}」保存`;
      return;
    }
    button.title = button.disabled ? "请选择已完整归档的展开图" : "人工审核后保存四路原图、展开图及采集记录";
    button.onclick = () => {
      // Pin the reviewed batch even if the next pipe arrives while the dialog is open.
      const target = { folder_name: folderName, captured_at: capturedAt, output_path: outputPath };
      document.getElementById("trainingBatch").textContent = folderName;
      document.getElementById("trainingPath").textContent = `${outputPath.replace(/[\\/]$/, "")}\\训练样本`;
      for (const action of ui.trainingReview.querySelectorAll("[data-verdict]")) {
        action.onclick = () => saveTrainingSample(target, action);
      }
      ui.trainingReview.showModal();
    };
  }

  async function saveTrainingSample(target, action) {
    const dialog = ui.trainingReview;
    const original = action.textContent;
    action.textContent = "保存中…";
    for (const button of dialog.querySelectorAll("button")) button.disabled = true;
    dialog.oncancel = (event) => event.preventDefault();
    try {
      const saved = await apiRequest("/api/inspection/training-samples", { ...target, verdict: action.dataset.verdict });
      lastTrainingSample = { ...target, label: saved.label };
      void pollState();
      showToast(`${saved.already_saved ? "训练样本已存在" : "训练样本已保存"} · ${saved.label}`, saved.path);
    } catch (error) {
      showToast("训练样本未保存", error.message, "error");
    } finally {
      dialog.oncancel = null;
      for (const button of dialog.querySelectorAll("button")) button.disabled = false;
      action.textContent = original;
      dialog.close();
    }
  }

  function updateUnwrappedResult(result, reveal = false) {
    if (!result || !result.url) return false;
    const pipeId = String(result.pipe_id || "");
    const changed = pipeId !== state.latestUnwrappedPipeId;
    const stamp = result.captured_at || "";
    // A full-state response already in flight must not undo a newer result notification.
    if (changed && stamp && stamp < state.latestUnwrappedAt) return false;
    const revision = result.revision || "";
    if (changed || state.retryUnwrappedImage || revision !== state.latestUnwrappedRevision) {
      state.latestUnwrappedPipeId = pipeId;
      state.latestUnwrappedRevision = revision;
      state.latestUnwrappedAt = stamp;
      state.retryUnwrappedImage = false;
      // Do not show the previous pipe under the new batch number during fetch/decode.
      ui.unwrappedImage.hidden = true;
      ui.unwrappedPlaceholder.hidden = false;
      ui.unwrappedPlaceholder.querySelector("strong").textContent = "正在加载展开图";
      ui.unwrappedPlaceholder.querySelector("p").textContent = pipeId;
      ui.unwrappedImage.onload = () => {
        fitUnwrappedWidth();
        ui.unwrappedScroll.scrollTo(0, 0);
        ui.unwrappedImage.hidden = false;
        ui.unwrappedPlaceholder.hidden = true;
        updateTrainingButton(ui.unwrappedTrainingBtn, pipeId, stamp, true, result.training_label);
      };
      ui.unwrappedImage.onerror = () => {
        state.retryUnwrappedImage = true;
        ui.unwrappedImage.hidden = true;
        ui.unwrappedPlaceholder.hidden = false;
        ui.unwrappedPlaceholder.querySelector("strong").textContent = "展开图读取失败";
        ui.unwrappedPlaceholder.querySelector("p").textContent = "正在重新获取当前批次结果。";
      };
      const url = new URL(result.url, window.location.href);
      url.searchParams.set("pipe", pipeId);
      if (revision) url.searchParams.set("revision", revision);
      ui.unwrappedImage.src = url.href;
    }
    updateTrainingButton(ui.unwrappedTrainingBtn, pipeId, stamp, !ui.unwrappedImage.hidden, result.training_label);
    const meta = [`${result.width || "?"} × ${result.height || "?"}`, pipeId || "最新结果"];
    if (result.message) meta.unshift(result.message);
    if (result.result_ready_ms) meta.push(`触发至可取图 ${Math.round(result.result_ready_ms)} ms`);
    else if (result.elapsed_ms) meta.push(`展开算法 ${Math.round(result.elapsed_ms)} ms`);
    const seam = result.panorama_seam;
    if (seam?.status === "no_clear_column") meta.push(`无共同空隙，切口仍经过 ${seam.crossing_candidates} 个候选孔，请复核`);
    else if (seam?.status === "limited_clearance") meta.push("切口已避孔，但边缘余量不足");
    else if (seam?.status === "no_candidates") meta.push("未找到孔候选，保留标定起点");
    else if (seam?.status === "shifted") meta.push(`已避开孔口（圆周起点 ${seam.cut_x} px）`);
    if (result.archive_status === "failed") meta.push("展开图归档失败，请检查磁盘和日志");
    else if (result.archive_status === "pending") meta.push("展开图后台归档中");
    if (result.raw_archive_error) meta.push("原图归档失败，请检查磁盘和日志");
    else if (result.raw_images_ready === false) meta.push("四张原图待保存");
    ui.unwrappedMeta.textContent = meta.join(" · ");
    if (reveal) setView("unwrapped");
    return changed;
  }

  async function watchUnwrappedResults() {
    // One outstanding lightweight request per tab. Normal state polling remains the fallback.
    let after = state.latestUnwrappedPipeId;
    for (;;) {
      try {
        const response = await fetch(`/api/unwrapped/wait?after=${encodeURIComponent(after)}`);
        if (!response.ok) throw new Error("结果通知暂不可用");
        const { result } = await response.json();
        if (result) {
          after = result.pipe_id;
          window.dispatchEvent(new CustomEvent("console:unwrapped", { detail: result }));
        }
        if (isAdmin() && result && updateUnwrappedResult(result) && state.view !== "inspection" && state.view !== "daily") {
          setView("unwrapped");
          showCaptureFlash("展开图已生成");
        }
      } catch {
        await new Promise(resolve => window.setTimeout(resolve, 1500));
      }
    }
  }

  function updateViewportVisibility() {
    state.viewports.forEach((viewport, index) => {
      viewport.classList.toggle("hidden", state.view === "single" && index !== state.selected);
    });
  }

  function updateSelectedCard() {
    state.cards.forEach((card, index) => card.classList.toggle("selected", index === state.selected));
    ui.selectedIndexChip.textContent = `CAM ${state.selected}`;
  }
  function createNoiseTile() {
    const canvas = document.createElement("canvas");
    canvas.width = 128;
    canvas.height = 128;
    const context = canvas.getContext("2d");
    const image = context.createImageData(128, 128);
    let seed = 90210;
    for (let offset = 0; offset < image.data.length; offset += 4) {
      seed = (seed * 16807) % 2147483647;
      const value = 92 + (seed % 70);
      image.data[offset] = value;
      image.data[offset + 1] = value + 2;
      image.data[offset + 2] = value + 3;
      image.data[offset + 3] = 255;
    }
    context.putImageData(image, 0, 0);
    return canvas;
  }

  const noiseTile = createNoiseTile();
  let renderCounter = 0;

  function drawDemoFrame(context, width, height, index, time) {
    const phase = time / 1400 + index * 0.4;
    const background = context.createLinearGradient(0, 0, width, height);
    background.addColorStop(0, "#0a1012");
    background.addColorStop(0.48, "#151c1d");
    background.addColorStop(1, "#060b0d");
    context.fillStyle = background;
    context.fillRect(0, 0, width, height);

    const inset = width * 0.04;
    const metal = context.createLinearGradient(inset, 0, width - inset, 0);
    metal.addColorStop(0, "#161d1f");
    metal.addColorStop(0.09, "#737b79");
    metal.addColorStop(0.22, "#272d2e");
    metal.addColorStop(0.4, "#b9beb8");
    metal.addColorStop(0.52, "#555c5b");
    metal.addColorStop(0.64, "#d0d2cb");
    metal.addColorStop(0.78, "#444b4d");
    metal.addColorStop(0.91, "#909793");
    metal.addColorStop(1, "#161c1e");
    context.fillStyle = metal;
    context.fillRect(inset, 0, width - inset * 2, height);

    context.save();
    context.globalAlpha = 0.16;
    for (let line = 0; line < 52; line += 1) {
      const fraction = Math.abs(Math.sin((line + 2) * (9.73 + index)));
      const x = inset + fraction * (width - inset * 2);
      context.strokeStyle = fraction > 0.52 ? "#f4f4ec" : "#080f11";
      context.lineWidth = fraction > 0.9 ? 1.25 : 0.55;
      context.beginPath();
      context.moveTo(x, 0);
      context.lineTo(x + Math.sin(phase + line) * 2, height);
      context.stroke();
    }
    context.restore();

    const seamX = inset + (width - inset * 2) * (0.57 + Math.sin(phase * 0.62) * 0.02);
    const glow = context.createLinearGradient(seamX - 22, 0, seamX + 22, 0);
    glow.addColorStop(0, "rgba(0,0,0,0)");
    glow.addColorStop(0.42, "rgba(235,240,230,0.22)");
    glow.addColorStop(0.54, "rgba(255,255,246,0.5)");
    glow.addColorStop(0.66, "rgba(18,22,22,0.52)");
    glow.addColorStop(1, "rgba(0,0,0,0)");
    context.fillStyle = glow;
    context.fillRect(seamX - 24, 0, 48, height);

    context.save();
    context.globalCompositeOperation = "overlay";
    context.globalAlpha = 0.1;
    const pattern = context.createPattern(noiseTile, "repeat");
    if (pattern) {
      context.fillStyle = pattern;
      context.fillRect(0, 0, width, height);
    }
    context.restore();

    const sheen = context.createLinearGradient(0, 0, width, 0);
    sheen.addColorStop(0.19 + Math.sin(phase) * 0.08, "rgba(255,255,255,0)");
    sheen.addColorStop(0.5 + Math.sin(phase) * 0.08, "rgba(255,255,255,0.23)");
    sheen.addColorStop(0.82 + Math.sin(phase) * 0.08, "rgba(255,255,255,0)");
    context.fillStyle = sheen;
    context.fillRect(0, 0, width, height);

    context.globalAlpha = 0.1;
    context.fillStyle = "#000";
    for (let y = 0; y < height; y += 4) context.fillRect(0, y, width, 1);
    context.globalAlpha = 1;
  }

  function resizeCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.min(window.devicePixelRatio || 1, 1.4);
    const width = Math.max(1, Math.round(rect.width * ratio));
    const height = Math.max(1, Math.round(rect.height * ratio));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    return { context: canvas.getContext("2d"), width, height };
  }

  function drawImageContain(context, image, width, height) {
    const scale = Math.min(width / image.naturalWidth, height / image.naturalHeight);
    const drawWidth = image.naturalWidth * scale;
    const drawHeight = image.naturalHeight * scale;
    const x = (width - drawWidth) / 2;
    const y = (height - drawHeight) / 2;
    context.fillStyle = "#020609";
    context.fillRect(0, 0, width, height);
    context.drawImage(image, x, y, drawWidth, drawHeight);
  }

  function drawCamera(cameraIndex, canvas, time) {
    if (!canvas || !canvas.getBoundingClientRect().width) return;
    const camera = state.server?.cameras?.[cameraIndex];
    const { context, width, height } = resizeCanvas(canvas);
    context.clearRect(0, 0, width, height);
    const preview = state.previewImages[cameraIndex];
    if (camera?.status === "online" && preview) {
      drawImageContain(context, preview, width, height);
    } else if (!camera || camera.status !== "online") {
      drawDemoFrame(context, width, height, cameraIndex, time);
    } else {
      context.fillStyle = "#03080b";
      context.fillRect(0, 0, width, height);
    }
  }

  function renderFrames() {
    if (state.view === "unwrapped" || state.view === "inspection" || state.view === "daily") return;
    const now = performance.now();
    state.cards.forEach((card, index) => {
      drawCamera(index, card.querySelector(".camera-thumb"), now);
    });
    state.viewports.forEach((viewport, index) => {
      if (state.view === "single" && index !== state.selected) return;
      drawCamera(index, viewport.querySelector("canvas"), now);
    });
  }

  function startRenderLoop() {
    if (state.renderTimer) return;
    const loop = () => {
      renderCounter += 1;
      if (renderCounter % 3 === 0) renderFrames();
      state.renderTimer = requestAnimationFrame(loop);
    };
    state.renderTimer = requestAnimationFrame(loop);
  }
  // The token belongs only to this page. Do not put it in cookies, URLs or browser storage.
  async function consoleFetch(path, options = {}) {
    const token = adminToken;
    if (!token) return fetch(path, options);
    const url = new URL(path, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) throw new Error("请求地址无效");
    const headers = new Headers(options.headers);
    headers.set("X-Admin-Token", token);
    if (adminActivity) {
      headers.set("X-Admin-Active", "1");
      adminActivity = false;
    }
    const response = await fetch(url, { ...options, headers, redirect: "error" });
    if (response.status === 401 && token === adminToken) lockAdmin(true);
    return response;
  }

  function noteAdminActivity() {
    if (!isAdmin()) return;
    adminActivity = true;
    window.clearTimeout(lockTimer);
    lockTimer = window.setTimeout(() => lockAdmin(true), idleMs);
  }

  function lockAdmin(expired = false) {
    if (!isAdmin()) return;
    const token = adminToken;
    adminToken = "";
    window.clearTimeout(lockTimer);
    void fetch("/api/admin/logout", {
      method: "POST", headers: { "X-Admin-Token": token }, keepalive: true,
    }).catch(() => {});
    document.body.classList.remove("admin-mode");
    for (const dialog of document.querySelectorAll("dialog[data-admin-only][open]")) dialog.close();
    state.mappingOpen = state.inputDirty = state.unwrapSizeDirty = false;
    ui.cameraMappingModal.hidden = true;
    ui.toastStack.replaceChildren();
    setView(returnView);
    window.dispatchEvent(new Event("console:accesschange"));
    ui.adminEntry.focus();
    if (expired) showToast("调试已锁定", "请重新输入管理员密码。", "warn");
  }

  async function loginAdmin(event) {
    event.preventDefault();
    if (ui.adminSubmit.disabled) return;
    if (outdatedConsole) {
      ui.adminPassword.value = "";
      ui.adminLoginError.textContent = restartHint;
      return;
    }
    ui.adminLoginError.textContent = "";
    ui.adminSubmit.disabled = true;
    try {
      const { token, idle_seconds } = await apiRequest("/api/admin/login", { password: ui.adminPassword.value });
      if (!token) throw new Error("未能登录，请重试。");
      adminToken = token;
      idleMs = idle_seconds * 1000;
      returnView = state.view;
      ui.adminLogin.close();
      noteAdminActivity();
      document.body.classList.add("admin-mode");
      setView("single");
      window.dispatchEvent(new Event("console:accesschange"));
      ui.singleViewTab.focus();
      void pollState();
      void loadClassifyStorageSettings();
    } catch (err) {
      ui.adminLoginError.textContent = err.message;
      ui.adminPassword.focus();
    } finally {
      ui.adminPassword.value = "";
      ui.adminSubmit.disabled = false;
    }
  }

  async function apiRequest(path, body = null) {
    const options = { method: body === null ? "GET" : "POST", headers: {} };
    if (body !== null) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    const response = await consoleFetch(path, options);
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (path === "/api/admin/login" && response.status === 404) throw new Error(restartHint);
    if (!response.ok || data.ok === false) {
      throw new Error(data.error || `请求失败 (${response.status})`);
    }
    if (path === "/api/state") outdatedConsole = data.console_api !== 2;
    if (data.state) updateServerState(data.state);
    return data;
  }

  async function runAction(button, pendingText, action) {
    if (state.actionBusy) return;
    state.actionBusy = true;
    const originalHtml = button?.innerHTML;
    if (button) {
      button.disabled = true;
      if (pendingText) button.textContent = pendingText;
    }
    try {
      await action();
    } catch (error) {
      showToast("操作失败", error.message || String(error), "error");
    } finally {
      state.actionBusy = false;
      if (button) {
        button.disabled = false;
        if (originalHtml) button.innerHTML = originalHtml;
      }
      updateActionButtons();
    }
  }

  function collectConfig() {
    return {
      slot: state.selected,
      exposure_us: Number(ui.exposureInput.value),
      gain_db: Number(ui.gainInput.value),
      line_rate_hz: Number(ui.lineRateInput.value),
      trigger_source: ui.triggerSourceSelect.value,
      trigger_polarity: ui.polaritySelect.value,
      head_delay_ms: Number(ui.headDelayInput.value),
      tail_delay_ms: Number(ui.tailDelayInput.value),
      no_signal_ms: Number(ui.noSignalInput.value),
      stream_align_ms: Number(ui.streamAlignInput.value),
      folder_prefix: ui.folderPrefixInput.value.trim() || "pipe",
      output_dir: ui.outputDirInput.value.trim() || "captures"
    };
  }

  async function applyParameters(options = {}) {
    const data = await apiRequest("/api/config", collectConfig());
    state.inputDirty = false;
    const camera = data.state?.cameras?.find((item) => item.slot === state.selected);
    if (camera?.error) {
      ui.parameterState.textContent = "部分失败";
      ui.parameterState.className = "tiny-status warn";
      showToast("参数未完全写入", camera.error, "warn");
      return;
    }
    ui.parameterState.textContent = "已应用";
    ui.parameterState.className = "tiny-status ok";
    if (!options.silent) showToast("参数已应用", `已写入 ${CAMERA_NAMES[state.selected]} 的曝光、增益、行频与触发参数。`, "success");
  }

  async function refreshDevices() {
    const data = await apiRequest("/api/refresh", {});
    if (data.device_count > 0) {
      showToast("相机列表已刷新", `MVS 发现 ${data.device_count} 台相机。`, "success");
    } else {
      showToast("未发现相机", "请检查 PoE 供电、网线、相机 IP 与 MVS 客户端设备列表。", "warn");
    }
  }

  async function connectAll() {
    const data = await apiRequest("/api/connect", {});
    const online = (data.state?.cameras || []).filter((camera) => camera.status === "online").length;
    showToast(online ? "相机连接完成" : "相机连接失败", online ? `已连接 ${online} / 4 台相机。` : "MVS 未发现设备，请检查相机链路。", online ? "success" : "error");
  }

  async function disconnectAll() {
    await apiRequest("/api/disconnect", {});
    showToast("已断开", "全部相机连接已关闭。", "success");
  }

  async function toggleConnection(slot) {
    const camera = state.server?.cameras?.[slot];
    if (!camera) return;
    try {
      if (camera.status === "online") {
        await apiRequest("/api/disconnect/one", { slot });
        showToast(`${camera.name} 已断开`, "该通道不再取流。", "success");
      } else {
        await apiRequest("/api/connect/one", { slot });
        showToast(`${camera.name} 已连接`, "可以开始实时预览或触发采集。", "success");
      }
    } catch (error) {
      showToast("通道操作失败", error.message, "error");
    }
  }

  async function handlePreview() {
    const mode = state.server?.mode || "idle";
    if (mode === "preview") {
      await apiRequest("/api/preview/stop", {});
      showToast("实时预览已停止", "相机已停止取流。", "success");
      return;
    }
    await applyParameters({ silent: true });
    await apiRequest("/api/preview/start", {});
    showToast("实时预览已启动", "四台已连接相机正在连续取流。", "success");
  }

  async function handleAcquisition() {
    const mode = state.server?.mode || "idle";
    if (mode === "acquisition") {
      await apiRequest("/api/acquisition/stop", {});
      showToast("触发采集已停止", "等待中的光电触发已取消。", "success");
      return;
    }
    await applyParameters({ silent: true });
    await apiRequest("/api/acquisition/start", {});
    showToast("已开始等待光电触发", "每来一根钢管将自动保存四张完整图像。", "success");
  }

  async function chooseOutputDirectory() {
    const data = await apiRequest("/api/select-output-dir", {});
    if (data.state) updateServerState(data.state);
    if (data.path) {
      showToast("保存目录已更改", data.path, "success");
    }
  }
  async function openOutputDirectory() {
    const data = await apiRequest("/api/open-output", {});
    showToast("已打开保存目录", data.path || "captures", "success");
  }

  function showCaptureFlash(text) {
    ui.batchFlash.querySelector("strong").textContent = text;
    ui.batchFlash.classList.add("visible");
    window.clearTimeout(flashTimer);
    flashTimer = window.setTimeout(() => ui.batchFlash.classList.remove("visible"), 1600);
  }

  function showToast(title, message, type = "success") {
    const node = document.createElement("div");
    node.className = `toast ${type}`;
    node.innerHTML = `<span class="toast-bar"></span><div class="toast-content"><strong></strong><span></span></div>`;
    node.querySelector("strong").textContent = title;
    node.querySelector(".toast-content span:last-child").textContent = message;
    ui.toastStack.appendChild(node);
    requestAnimationFrame(() => node.classList.add("visible"));
    window.setTimeout(() => {
      node.classList.remove("visible");
      window.setTimeout(() => node.remove(), 220);
    }, 4600);
  }
  function syncInputsFromConfig(server) {
    if (!server || state.inputDirty) return;
    const config = server.camera_configs?.[state.selected] || server.config || {};
    ui.exposureInput.value = config.exposure_us ?? 182;
    ui.gainInput.value = Number(config.gain_db ?? 0).toFixed(1);
    ui.lineRateInput.value = config.line_rate_hz ?? 4100;
    ui.triggerSourceSelect.value = config.trigger_source || "Line0";
    ui.polaritySelect.value = config.trigger_polarity || "LevelLow";
    ui.headDelayInput.value = config.head_delay_ms ?? 0;
    ui.tailDelayInput.value = config.tail_delay_ms ?? 430;
    ui.noSignalInput.value = config.no_signal_ms ?? 80;
    ui.streamAlignInput.value = server.config?.stream_align_ms ?? 1000;
    ui.folderPrefixInput.value = server.config?.folder_prefix || "pipe";
    ui.outputDirInput.value = server.config?.output_dir || "captures";
  }

  function renderClassifyStorageControls() {
    if (!ui.captureClassifyBox) return;
    const cfg = state.classifyStorage;
    const ready = Boolean(cfg);
    const enabled = ready ? Boolean(cfg.enabled) : true;
    const mode = cfg?.mode === "status_defect" ? "status_defect" : "status";
    const byDate = Boolean(cfg?.group_by_date);
    const byTemplate = Boolean(cfg?.group_by_template);

    ui.captureClassifyBox.dataset.enabled = String(enabled);
    if (ui.storageState) {
      ui.storageState.textContent = !ready ? "本地目录" : (enabled ? "按结果分类" : "本地目录");
    }
    if (ui.storageSummaryNote) {
      ui.storageSummaryNote.textContent = enabled
        ? "每根钢管按判别结果分目录存储"
        : "每根钢管一个独立文件夹";
    }
    if (ui.captureClassifyToggle) {
      ui.captureClassifyToggle.setAttribute("aria-checked", String(enabled));
      ui.captureClassifyToggle.disabled = state.classifyStorageBusy || !ready;
    }
    if (ui.captureClassifyToggleText) {
      ui.captureClassifyToggleText.textContent = !ready ? "读取中" : (enabled ? "已开启" : "已关闭");
    }
    const rulesDisabled = state.classifyStorageBusy || !ready || !enabled;
    if (ui.captureClassifyMode) {
      ui.captureClassifyMode.value = mode;
      ui.captureClassifyMode.disabled = rulesDisabled;
    }
    if (ui.captureClassifyByDate) {
      ui.captureClassifyByDate.checked = byDate;
      ui.captureClassifyByDate.disabled = rulesDisabled;
    }
    if (ui.captureClassifyByTemplate) {
      ui.captureClassifyByTemplate.checked = byTemplate;
      ui.captureClassifyByTemplate.disabled = rulesDisabled;
    }
    if (ui.captureClassifyPreview) {
      const rawRoot = String(state.server?.output_path || ui.outputDirInput?.value || "captures").replace(/[\\/]+$/, "");
      const parts = rawRoot.split(/[\\/]/).filter(Boolean);
      const base = rawRoot.length <= 22 ? (rawRoot || "captures") : (parts[parts.length - 1] || rawRoot);
      const prefix = (ui.folderPrefixInput?.value || state.server?.config?.folder_prefix || "pipe").trim() || "pipe";
      if (!enabled) {
        ui.captureClassifyPreview.textContent = `${base}\\${prefix}_xxx\\`;
        ui.captureClassifyPreview.title = `${rawRoot}\\${prefix}_xxx\\（关闭自动分类）`;
      } else {
        const now = new Date();
        const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
        const segs = [];
        if (byDate) segs.push(today);
        if (byTemplate) segs.push("模板名");
        if (mode === "status_defect") {
          segs.push("不通过", "漏孔", `${prefix}_xxx`);
        } else {
          segs.push("通过", `${prefix}_xxx`);
        }
        const rel = segs.join("\\");
        ui.captureClassifyPreview.textContent = `${base}\\${rel}\\`;
        ui.captureClassifyPreview.title = `${rawRoot}\\${rel}\\`;
      }
    }
  }

  async function loadClassifyStorageSettings() {
    if (!ui.captureClassifyBox) return;
    try {
      const data = await apiRequest("/api/inspection/storage");
      if (data.storage) {
        state.classifyStorage = data.storage;
        renderClassifyStorageControls();
        window.dispatchEvent(new CustomEvent("inspection:storage-updated", { detail: data.storage }));
      }
    } catch {
      // Ignore if inspection subsystem is unavailable.
    }
  }

  async function updateClassifyStorageSettings(patch, toastTitle, toastMessage) {
    if (!ui.captureClassifyBox || state.classifyStorageBusy) return;
    state.classifyStorageBusy = true;
    renderClassifyStorageControls();
    try {
      const data = await apiRequest("/api/inspection/storage", patch);
      if (data.storage) {
        state.classifyStorage = data.storage;
        window.dispatchEvent(new CustomEvent("inspection:storage-updated", { detail: data.storage }));
      }
      if (toastTitle) showToast(toastTitle, toastMessage || "", "success");
    } catch (error) {
      showToast("分类存储设置未保存", error.message || String(error), "error");
    } finally {
      state.classifyStorageBusy = false;
      renderClassifyStorageControls();
    }
  }

  function updateServerState(server) {
    if (!server) return;
    const previousPipes = state.previousPipeCount;
    const wasMonitoring = Boolean(state.server?.config);
    state.server = server;
    if (!isAdmin() || !server.config) {
      ui.adminSetupHint.hidden = server.admin_configured !== false;
      state.previousPipeCount = server.pipe_count || 0;
      ui.footerPipes.textContent = String(state.previousPipeCount);
      updateStatusText(server);
      window.dispatchEvent(new CustomEvent("console:state", { detail: server }));
      return;
    }
    showUnwrapSize(server.unwrap_size);
    syncInputsFromConfig(server);
    updateSdkStatus(server);
    updateCameraCards(server);
    renderCameraInfo();
    updateStatusText(server);
    renderLogs(server.logs || []);
    renderCaptureHistory(server);
    updateActionButtons();
    if (state.mappingOpen && !state.mappingBusy) {
      renderCameraMappingModal(false);
    }

    ui.pipeCount.textContent = String(server.pipe_count || 0);
    ui.savedCount.textContent = String(server.saved_count || 0);
    ui.outputPath.textContent = server.output_path || "captures";
    ui.storageName.textContent = server.output_path || "captures";
    renderClassifyStorageControls();
    ui.footerDirectory.textContent = `输出：${server.output_path || "captures"}`;
    ui.footerPipes.textContent = String(server.pipe_count || 0);

    const resultChanged = updateUnwrappedResult(server.latest_unwrapped, false);
    const sameActiveSave = Boolean(
      server.save_pipe_id &&
      server.latest_unwrapped?.pipe_id === server.save_pipe_id
    );
    const resultReadyPhases = ["unwrapped_ready", "raw_saving", "raw_saved", "completed"];
    if (wasMonitoring && resultChanged && sameActiveSave && resultReadyPhases.includes(server.save_phase)) {
      if (state.view !== "inspection" && state.view !== "daily") {
        setView("unwrapped");
        showCaptureFlash("展开图已生成");
      }
      state.pendingUnwrappedReveal = false;
      showToast(
        "展开图已生成",
        "已按所选尺寸发布展开图；保存状态见结果栏和采集记录。",
        "success",
      );
    }
    if (server.pipe_count > previousPipes) {
      if (state.view !== "inspection" && state.view !== "daily") showCaptureFlash("钢管处理完成");
      showToast("钢管处理完成", `累计 ${server.pipe_count} 根钢管，归档结果见采集记录。`, "success");
      state.previousPipeCount = server.pipe_count;
    } else if (state.previousPipeCount === 0) {
      state.previousPipeCount = server.pipe_count || 0;
    }
    window.dispatchEvent(new CustomEvent("console:state", { detail: server }));
  }

  function updateSdkStatus(server) {
    if (server.sdk_ready) {
      ui.sdkBadgeText.textContent = `MVS SDK 就绪 · ${server.sdk_version || ""}`;
      ui.sdkBadgeDot.style.background = "var(--accent)";
      ui.sdkBadgeDot.style.boxShadow = "0 0 10px rgba(104, 227, 194, 0.7)";
    } else {
      ui.sdkBadgeText.textContent = "MVS SDK 不可用";
      ui.sdkBadgeDot.style.background = "var(--danger)";
      ui.sdkBadgeDot.style.boxShadow = "0 0 10px rgba(255, 107, 120, 0.65)";
    }
  }

  function updateCameraCards(server) {
    const online = (server.cameras || []).filter((camera) => camera.status === "online").length;
    ui.onlineSummary.textContent = `${online} / 4 在线`;

    (server.cameras || []).forEach((camera, index) => {
      const card = state.cards[index];
      const viewport = state.viewports[index];
      const isOnline = camera.status === "online";
      card.classList.toggle("online", isOnline);
      card.classList.toggle("demo", false);
      card.querySelector(".camera-serial").textContent = `SN ${camera.serial}`;
      const anglePill = card.querySelector(".camera-angle-pill");
      if (anglePill) anglePill.textContent = `${camera.angle ?? CAMERA_ANGLES[index]}° · ${CAMERA_CLOCK_SHORT[index]}`;
      card.querySelector(".camera-device").textContent = camera.error
        ? camera.error
        : isOnline
          ? `${camera.model || "MV-CL024-91GM"} · ${camera.ip || "已连接"}`
          : camera.detected
            ? `已检测到设备 · ${camera.detected_ip || "待连接"}`
            : "未检测到相机";
      const connectButton = card.querySelector(".camera-connect-button");
      connectButton.textContent = camera.status === "connecting" ? "连接中" : isOnline ? "断开" : "连接";
      connectButton.disabled = camera.status === "connecting" || state.actionBusy;

      viewport.classList.toggle("offline", !isOnline);
      viewport.querySelector(".viewport-badge").textContent = isOnline
        ? (server.preview_paused ? "预览已暂停" : server.mode === "acquisition" ? "TRIGGER" : server.mode === "preview" ? "LIVE" : "MVS")
        : "NO SIGNAL";
      viewport.querySelector(".viewport-resolution").textContent = isOnline && camera.width
        ? `${camera.width} × ${camera.height || "?"}`
        : "-- × --";
      viewport.querySelector(".viewport-stats").textContent = isOnline
        ? `帧 ${camera.frame_count || 0}`
        : "MVS 未连接";
      viewport.querySelector(".empty-core strong").textContent = camera.error ? "相机连接异常" : "未检测到相机";
      viewport.querySelector(".empty-core span").textContent = camera.error ? camera.error : "CHECK MVS / POE / CAMERA IP";
      if (!isOnline) state.previewImages[index] = null;
    });
    updateSelectedCard();
  }

  function renderCameraInfo() {
    const camera = state.server?.cameras?.[state.selected];
    const angle = camera?.angle ?? CAMERA_ANGLES[state.selected];
    const clock = camera?.clock_position || CAMERA_CLOCK_LABELS[state.selected];
    if (!camera) {
      ui.stageCameraName.textContent = CAMERA_NAMES[state.selected];
      ui.stageCameraDetail.textContent = "正在读取 MVS 状态";
      ui.controlDeviceName.textContent = "MV-CL024-91GM";
      ui.controlDeviceSerial.textContent = `${angle}° · ${clock} · SERIAL: ${DEFAULT_CAMERA_SERIALS[state.selected]}`;
      ui.controlDeviceState.textContent = "等待连接";
      return;
    }
    const isOnline = camera.status === "online";
    ui.stageCameraName.textContent = camera.name;
    ui.stageCameraDetail.textContent = isOnline
      ? `${angle}°（${clock}） · ${camera.model || "MV-CL024-91GM"} · ${camera.serial} · ${camera.ip || "已连接"}`
      : (camera.error || `${angle}°（${clock}） · 未发现序列号 ${camera.serial}`);
    ui.controlDeviceName.textContent = camera.model || "MV-CL024-91GM";
    ui.controlDeviceSerial.textContent = `${angle}° · ${clock} · SERIAL: ${camera.serial}`;
    ui.controlDeviceState.textContent = isOnline ? "海康相机在线" : (camera.detected ? "已检测到" : "等待连接");
    ui.controlDeviceState.className = `tiny-status ${isOnline ? "ok" : "warn"}`;
    const mode = state.server?.mode || "idle";
    ui.stageLiveDot.className = `live-indicator${mode === "acquisition" ? " capturing" : isOnline ? " online" : ""}`;
  }

  function updateStatusText(server) {
    const modeLabels = { idle: "空闲", preview: "实时预览", acquisition: "等待光电触发" };
    const modeLabel = modeLabels[server.mode] || "空闲";
    const online = (server.cameras || []).filter((camera) => camera.status === "online").length;
    ui.footerOnline.textContent = `${online} / 4`;
    if (!isAdmin()) {
      ui.footerMode.textContent = modeLabel;
      const running = server.mode === "acquisition";
      if (!server.sdk_ready) ui.footerStatus.textContent = "相机服务未就绪，请联系管理员";
      else if (running && server.line0_capturing) ui.footerStatus.textContent = "正在采集钢管图像";
      else if (running) ui.footerStatus.textContent = server.line0_armed ? "等待钢管通过" : "等待光电开关复位";
      else ui.footerStatus.textContent = server.mode === "preview" ? "相机预览中" : "检测服务已连接";
      ui.footerDot.style.background = server.sdk_ready ? "var(--accent)" : "var(--danger)";
      return;
    }
    ui.currentModeLabel.textContent = server.preview_paused ? "展开中，预览已暂停" : modeLabel;
    ui.footerMode.textContent = modeLabel;
    ui.acquisitionState.textContent = server.mode === "acquisition" ? "运行中" : "已停止";
    ui.acquisitionState.className = `tiny-status ${server.mode === "acquisition" ? "warn" : ""}`;
    if (!server.sdk_ready) {
      ui.footerStatus.textContent = server.sdk_error || "MVS SDK 未就绪";
      ui.footerDot.style.background = "var(--danger)";
    } else if (server.preview_paused) {
      ui.footerStatus.textContent = "展开中 · 实时预览已暂停 · 相机采集继续";
      ui.footerDot.style.background = "var(--amber)";
    } else if (server.mode === "acquisition") {
      const last = server.line0_last_camera;
      ui.footerStatus.textContent = server.line0_capturing
        ? `采集中 · ${last} Line0 已触发`
        : server.line0_armed
          ? `等待四路 Line0 触发 · ${last ? `上次 ${last}` : `优先 ${server.trigger_camera}`}`
          : "等待 Line0 空闲复位 · 请检查接线和极性";
      ui.footerDot.style.background = "var(--danger)";
    } else if (server.mode === "preview") {
      ui.footerStatus.textContent = `实时预览中 · ${online} 路相机`;
      ui.footerDot.style.background = "var(--accent)";
    } else if (online === 0) {
      ui.footerStatus.textContent = "MVS 就绪 · 等待相机上线";
      ui.footerDot.style.background = "var(--amber)";
    } else {
      ui.footerStatus.textContent = `相机已连接 · ${online} / 4`;
      ui.footerDot.style.background = "var(--accent)";
    }
  }

  function renderLogs(logs) {
    const signature = logs.map((item) => `${item.time}|${item.level}|${item.message}`).join("\n");
    if (signature === state.logsSignature) return;
    state.logsSignature = signature;
    ui.eventList.innerHTML = "";
    [...logs].reverse().slice(0, 35).forEach((entry) => {
      const item = document.createElement("div");
      item.className = "event-item";
      const time = document.createElement("time");
      time.textContent = entry.time || "--:--:--";
      const text = document.createElement("span");
      text.textContent = entry.message || "";
      if (entry.level === "ERROR") text.style.color = "#ff9aa3";
      if (entry.level === "WARN") text.style.color = "#ddbd7d";
      item.append(time, text);
      ui.eventList.appendChild(item);
    });
  }
  function renderCaptureHistory(server) {
    const history = Array.isArray(server.capture_history) ? server.capture_history : [];
    const signature = history.map((item) => (
      `${item.序号}|${item.文件夹}|${item.分类目录 || ""}|${item.图像数量}|${item.采集状态}|${item.展开状态}|${item.保存状态 || ""}|${item.归档失败 ? 1 : 0}|${item.完成时间}`
    )).join("\n");
    if (signature === state.historySignature) return;
    state.historySignature = signature;
    const totalImages = history.reduce((sum, item) => sum + Number(item.图像数量 || 0), 0);
    ui.historySummary.textContent = `${history.length} 个文件夹 · ${totalImages} 张图像 · 钢管总数 ${server.pipe_count || 0}`;
    ui.historyList.innerHTML = "";
    if (!history.length) {
      const empty = document.createElement("div");
      empty.className = "history-empty";
      empty.textContent = "尚未完成钢管采集";
      ui.historyList.appendChild(empty);
      return;
    }
    [...history].sort((a, b) => Number(b.序号 || 0) - Number(a.序号 || 0)).forEach((item) => {
      const row = document.createElement("div");
      row.className = "history-row";
      const seq = document.createElement("span");
      seq.textContent = String(item.序号 || "");
      const folder = document.createElement("span");
      folder.className = "history-folder";
      folder.textContent = item.分类目录 ? `${item.分类目录} / ${item.文件夹 || ""}` : (item.文件夹 || "");
      folder.title = item.文件夹路径 || item.文件夹 || "";
      const images = document.createElement("span");
      images.textContent = `${item.图像数量 || 0} / ${item.预期图像数量 || 5}`;
      const status = document.createElement("span");
      const saveState = item.保存状态 || "";
      if (saveState === "unwrapping") {
        status.textContent = `${item.采集状态 || "未知"} · 展开中`;
        status.className = "history-warn";
      } else if (saveState === "raw_saving") {
        status.textContent = `${item.采集状态 || "未知"} · ${item.展开状态 || "未知"} · 保存原图中`;
        status.className = item.采集状态 === "完整" && item.展开状态 === "成功" && !item.归档失败 ? "history-ok" : "history-warn";
      } else {
        status.textContent = `${item.采集状态 || "未知"} · ${item.展开状态 || "未知"}`;
        if (item.归档失败) status.textContent += " · 归档失败";
        status.className = item.采集状态 === "完整" && item.展开状态 === "成功" && !item.归档失败 && saveState !== "failed" ? "history-ok" : "history-warn";
      }
      const completed = document.createElement("span");
      if (item.完成时间) {
        completed.textContent = String(item.完成时间).slice(11, 23) || "—";
      } else if (saveState === "unwrapping") {
        completed.textContent = "展开中...";
      } else if (saveState === "raw_saving") {
        completed.textContent = "保存中...";
      } else {
        completed.textContent = "—";
      }
      row.append(seq, folder, images, status, completed);
      ui.historyList.appendChild(row);
    });
  }

  function setButtonLabel(button, label) {
    if (!button) return;
    const icon = button.querySelector("svg");
    button.textContent = "";
    if (icon) button.appendChild(icon);
    button.appendChild(document.createTextNode(` ${label}`));
  }

  function updateActionButtons() {
    const server = state.server;
    const mode = server?.mode || "idle";
    const online = (server?.cameras || []).filter((camera) => camera.status === "online").length;
    const sdkReady = Boolean(server?.sdk_ready);
    ui.refreshBtn.disabled = state.actionBusy || !sdkReady;
    ui.connectAllBtn.disabled = state.actionBusy || !sdkReady;
    ui.disconnectAllBtn.disabled = state.actionBusy || online === 0;
    ui.applyParamsBtn.disabled = state.actionBusy || online === 0;
    ui.previewBtn.disabled = state.actionBusy || !sdkReady;
    ui.acquireBtn.disabled = state.actionBusy || !sdkReady;
    ui.openOutputBtn.disabled = state.actionBusy;

    setButtonLabel(ui.previewBtn, mode === "preview" ? "停止实时预览" : "开始实时预览");
    setButtonLabel(ui.acquireBtn, mode === "acquisition" ? "停止触发采集" : "开始触发采集");

    ui.startAcquisitionBtn.classList.toggle("running", mode === "acquisition");
    ui.startAcquisitionBtn.querySelector("span").textContent = mode === "acquisition" ? "停止光电触发采集" : "开始等待光电触发";
    ui.parameterState.textContent = state.inputDirty ? "待应用" : "已就绪";
    ui.parameterState.className = `tiny-status ${state.inputDirty ? "warn" : "ok"}`;
  }

  function pollPreviews() {
    if (!isAdmin() || state.server?.preview_paused || state.view === "inspection") return;
    (state.server?.cameras || []).forEach(async (camera, index) => {
      if (camera.status !== "online" || state.previewInFlight[index]) return;
      state.previewInFlight[index] = true;
      let url;
      try {
        const response = await consoleFetch(`/api/preview/${index}.bmp`);
        if (!response.ok) return;
        const image = new Image();
        url = URL.createObjectURL(await response.blob());
        image.src = url;
        await image.decode();
        if (isAdmin()) state.previewImages[index] = image;
      } catch {
        // Retry unavailable frames on the next preview tick.
      } finally {
        if (url) URL.revokeObjectURL(url);
        state.previewInFlight[index] = false;
      }
    });
  }

  async function pollState() {
    try {
      await apiRequest("/api/state");
    } catch (error) {
      ui.footerStatus.textContent = "本地采集服务连接中断";
      ui.footerDot.style.background = "var(--danger)";
    }
  }

  function updateClock() {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, "0");
    ui.clockTime.textContent = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
    ui.clockDate.textContent = `${now.getFullYear()}/${pad(now.getMonth() + 1)}/${pad(now.getDate())}`;
  }

  function currentFullscreenElement() {
    return document.fullscreenElement || document.webkitFullscreenElement || null;
  }

  function syncFullscreenButton() {
    if (!ui.appFullscreenBtn) return;
    const active = Boolean(currentFullscreenElement());
    ui.appFullscreenBtn.setAttribute("aria-pressed", String(active));
    ui.appFullscreenBtn.title = active ? "退出全屏显示 (Esc)" : "切换全屏显示";
    if (ui.appFullscreenLabel) {
      ui.appFullscreenLabel.textContent = active ? "退出全屏" : "全屏显示";
    }
    const enterIcon = ui.appFullscreenBtn.querySelector(".fs-icon-enter");
    const exitIcon = ui.appFullscreenBtn.querySelector(".fs-icon-exit");
    if (enterIcon) enterIcon.hidden = active;
    if (exitIcon) exitIcon.hidden = !active;
  }

  async function toggleFullscreen() {
    try {
      if (currentFullscreenElement()) {
        const exitFn = document.exitFullscreen || document.webkitExitFullscreen;
        if (typeof exitFn === "function") await exitFn.call(document);
      } else {
        const rootEl = document.documentElement;
        const enterFn = rootEl.requestFullscreen || rootEl.webkitRequestFullscreen;
        if (typeof enterFn !== "function") {
          showToast("当前浏览器不支持全屏接口", "可使用键盘 F11 切换全屏显示。", "warn");
          return;
        }
        await enterFn.call(rootEl);
      }
    } catch (error) {
      showToast("切换全屏失败", error?.message || "可使用键盘 F11 切换全屏显示。", "warn");
    } finally {
      syncFullscreenButton();
    }
  }

  function bindEvents() {
    function editUnwrapSize() {
      state.unwrapSizeDirty = true;
      showUnwrapSize(state.server?.unwrap_size);
    }
    ui.unwrapSizePreset.addEventListener("change", editUnwrapSize);
    ui.unwrapWidth.addEventListener("input", editUnwrapSize);
    ui.unwrapHeight.addEventListener("input", editUnwrapSize);
    ui.unwrapSizeForm.addEventListener("submit", saveUnwrapSize);
    ui.adminEntry.addEventListener("click", () => {
      ui.adminLoginError.textContent = outdatedConsole ? restartHint : "";
      ui.adminLogin.showModal();
    });
    ui.adminForm.addEventListener("submit", loginAdmin);
    ui.adminLogin.addEventListener("cancel", event => {
      if (ui.adminSubmit.disabled) event.preventDefault();
    });
    ui.adminLogin.addEventListener("close", () => ui.adminForm.reset());
    document.getElementById("adminLoginCancel").addEventListener("click", () => {
      if (!ui.adminSubmit.disabled) ui.adminLogin.close();
    });
    ui.adminExit.addEventListener("click", () => lockAdmin());
    for (const name of ["pointerdown", "keydown", "wheel"]) {
      document.addEventListener(name, noteAdminActivity, { passive: true, capture: true });
    }
    window.addEventListener("pagehide", () => lockAdmin());
    ui.inspectionDebugTab.addEventListener("click", () => setView("inspection"));
    ui.singleViewTab.addEventListener("click", () => setView("single"));
    ui.quadViewTab.addEventListener("click", () => setView("quad"));
    ui.unwrappedViewTab.addEventListener("click", () => setView("unwrapped"));
    if (ui.inspectionViewTab) ui.inspectionViewTab.addEventListener("click", () => setView("inspection"));
    if (ui.dailyStatsViewTab) ui.dailyStatsViewTab.addEventListener("click", () => setView("daily"));
    ui.unwrappedZoomOutBtn.addEventListener("click", () => changeUnwrappedZoom(-0.25));
    ui.unwrappedFitBtn.addEventListener("click", () => { fitUnwrappedWidth(); ui.unwrappedScroll.scrollLeft = 0; });
    ui.unwrappedZoomInBtn.addEventListener("click", () => changeUnwrappedZoom(0.25));
    ui.unwrappedOpenOutputBtn.addEventListener("click", () => runAction(ui.unwrappedOpenOutputBtn, "打开中", openOutputDirectory));
    document.getElementById("trainingCancel").addEventListener("click", () => ui.trainingReview.close());
    ui.refreshBtn.addEventListener("click", () => runAction(ui.refreshBtn, "刷新中", refreshDevices));
    ui.connectAllBtn.addEventListener("click", () => runAction(ui.connectAllBtn, "连接中", connectAll));
    ui.disconnectAllBtn.addEventListener("click", () => runAction(ui.disconnectAllBtn, "断开中", disconnectAll));
    if (ui.openCameraMappingBtn) {
      ui.openCameraMappingBtn.addEventListener("click", () => void openCameraMapping(state.selected));
    }
    if (ui.quickRemapBtn) {
      ui.quickRemapBtn.addEventListener("click", () => void openCameraMapping(state.selected));
    }
    if (ui.closeCameraMappingBtn) {
      ui.closeCameraMappingBtn.addEventListener("click", closeCameraMapping);
    }
    if (ui.mappingCancelBtn) {
      ui.mappingCancelBtn.addEventListener("click", closeCameraMapping);
    }
    if (ui.cameraMappingModal) {
      ui.cameraMappingModal.addEventListener("click", (event) => {
        if (event.target === ui.cameraMappingModal) closeCameraMapping();
      });
    }
    if (ui.mappingRefreshDevicesBtn) {
      ui.mappingRefreshDevicesBtn.addEventListener("click", () => void loadCameraMapping(true));
    }
    if (ui.mappingAllowOffline) {
      ui.mappingAllowOffline.addEventListener("change", () => renderMappingHints());
    }
    if (ui.mappingBindAllBtn) {
      ui.mappingBindAllBtn.addEventListener("click", () => void bindAllAngles());
    }
    ui.previewBtn.addEventListener("click", () => runAction(ui.previewBtn, "处理中", handlePreview));
    ui.acquireBtn.addEventListener("click", () => runAction(ui.acquireBtn, "处理中", handleAcquisition));
    ui.startAcquisitionBtn.addEventListener("click", () => runAction(ui.startAcquisitionBtn, "处理中", handleAcquisition));
    ui.applyParamsBtn.addEventListener("click", () => runAction(ui.applyParamsBtn, "应用中", () => applyParameters()));
    ui.openOutputBtn.addEventListener("click", () => runAction(ui.openOutputBtn, "打开中", openOutputDirectory));
    ui.chooseOutputDirBtn.addEventListener("click", () => runAction(ui.chooseOutputDirBtn, "选择中", chooseOutputDirectory));
    if (ui.captureClassifyToggle) {
      ui.captureClassifyToggle.addEventListener("click", () => {
        const nextEnabled = !Boolean(state.classifyStorage?.enabled);
        void updateClassifyStorageSettings(
          { enabled: nextEnabled },
          nextEnabled ? "已开启按结果分类存储" : "已关闭按结果分类存储",
          nextEnabled ? "后续检测完成的整管目录将按判别结果归类。" : "后续采集将直接平铺保存在根目录。",
        );
      });
    }
    if (ui.captureClassifyMode) {
      ui.captureClassifyMode.addEventListener("change", () => {
        const nextMode = ui.captureClassifyMode.value;
        void updateClassifyStorageSettings(
          { mode: nextMode },
          "分类规则已更新",
          nextMode === "status_defect"
            ? "“不通过”批次将按具体缺陷细类分目录保存。"
            : "将按通过 / 不通过分目录保存。",
        );
      });
    }
    if (ui.captureClassifyByDate) {
      ui.captureClassifyByDate.addEventListener("change", () => {
        const checked = ui.captureClassifyByDate.checked;
        void updateClassifyStorageSettings(
          { group_by_date: checked },
          checked ? "已开启按日期分层" : "已关闭按日期分层",
          checked ? "分类目录前将增加 YYYY-MM-DD 日期层级。" : "不再按日期创建上级目录。",
        );
      });
    }
    if (ui.captureClassifyByTemplate) {
      ui.captureClassifyByTemplate.addEventListener("change", () => {
        const checked = ui.captureClassifyByTemplate.checked;
        void updateClassifyStorageSettings(
          { group_by_template: checked },
          checked ? "已开启按模板分层" : "已关闭按模板分层",
          checked ? "分类目录前将增加检测模板名称层级。" : "不再按模板名创建上级目录。",
        );
      });
    }
    window.addEventListener("inspection:storage-updated", (event) => {
      const next = event.detail;
      if (!next || typeof next !== "object") return;
      state.classifyStorage = next;
      renderClassifyStorageControls();
    });

    ui.clearLogBtn.addEventListener("click", () => {
      ui.eventList.innerHTML = "";
      state.logsSignature = (state.server?.logs || []).map((item) => `${item.time}|${item.level}|${item.message}`).join("\n");
      showToast("日志已清空", "新的运行事件仍会继续记录。", "success");
    });

    const markDirty = () => {
      state.inputDirty = true;
      updateActionButtons();
    };
    [ui.exposureInput, ui.gainInput, ui.lineRateInput, ui.triggerSourceSelect, ui.polaritySelect,
      ui.headDelayInput, ui.tailDelayInput, ui.noSignalInput, ui.streamAlignInput, ui.folderPrefixInput, ui.outputDirInput].forEach((control) => {
      control.addEventListener("change", () => { markDirty(); renderClassifyStorageControls(); });
      control.addEventListener("input", () => { markDirty(); renderClassifyStorageControls(); });
    });

    if (ui.appFullscreenBtn) {
      ui.appFullscreenBtn.addEventListener("click", () => void toggleFullscreen());
      const onFullscreenChange = () => {
        syncFullscreenButton();
        requestAnimationFrame(() => {
          renderFrames();
          window.dispatchEvent(new Event("resize"));
        });
      };
      document.addEventListener("fullscreenchange", onFullscreenChange);
      document.addEventListener("webkitfullscreenchange", onFullscreenChange);
      syncFullscreenButton();
    }

    window.addEventListener("resize", () => window.setTimeout(renderFrames, 120));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && state.mappingOpen) {
        event.preventDefault();
        closeCameraMapping();
        return;
      }
      if (event.ctrlKey && event.key === "Enter") {
        if (!isAdmin() || state.mappingOpen || state.view === "inspection" || document.querySelector("dialog[open]")) return;
        const tag = event.target?.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
        event.preventDefault();
        runAction(ui.acquireBtn, "处理中", handleAcquisition);
      }
    });

    window.addEventListener("beforeunload", () => {
      if (state.pollTimer) window.clearInterval(state.pollTimer);
      if (state.previewTimer) window.clearInterval(state.previewTimer);
    });
  }

  async function init() {
    buildUi();
    bindEvents();
    updateClock();
    window.setInterval(updateClock, 1000);
    startRenderLoop();
    await pollState();
    watchUnwrappedResults();
    state.pollTimer = window.setInterval(pollState, 900);
    state.previewTimer = window.setInterval(pollPreviews, 360);
  }

  window.consoleBus = {
    isAdmin,
    consoleFetch,
    showToast,
    updateTrainingButton,
    getView: () => state.view,
    setView,
    getServerState: () => state.server,
    pollStateNow: pollState,
    chooseOutputDirectory: (button) => runAction(button, "选择中", chooseOutputDirectory),
    openOutputDirectory: (button) => runAction(button, "打开中", openOutputDirectory),
  };

  init().catch((error) => {
    showToast("界面初始化失败", error.message || String(error), "error");
  });
})();
