/* One finite, server-owned calibration draft. Only Save changes the production library. */
window.installRoundCalibration = function (options) {
  "use strict";
  const { api, isAdmin, sources, sync, saved } = options;
  const $ = id => document.getElementById(id);
  const dialog = $("roundDialog"), form = $("rcForm"), editor = $("rcEditor");
  const angles = [0, 90, 180, 270];
  const manual = () => form.elements.method.value === "manual";
  const linked = () => form.elements.mode.value === "both";
  let draft, pending = false, polling = 0, serial = 0, library = false;
  let captures = [], sourceList = [];
  const text = (tag, content, cls) => {
    const el = document.createElement(tag);
    el.textContent = content;
    if (cls) el.className = cls;
    return el;
  };
  function button(label, click, cls) {
    const el = text("button", label, cls);
    el.type = "button";
    el.addEventListener("click", click);
    return el;
  }
  function help(message = "", error = false) {
    $("rcMessage").dataset.error = String(error);
    $("rcMessage").textContent = message || (library ? "删除方案不会删除采集记录。" : linked()
      ? "模板或标定任一项校验失败，两者都不会保存。" : "保存后会参与同规格自动匹配，不切换检测模板。");
  }
  for (const [i, angle] of angles.entries()) {
    const tr = $("rcViews").insertRow();
    tr.insertCell().innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8" fill="none" stroke="#6c8993" stroke-width="2"/><circle cx="12" cy="4" r="3.6" fill="#68e3c2" transform="rotate(${-angle} 12 12)"/></svg>${angle}°`;
    for (const key of ["diameters", "phases"]) {
      const input = document.createElement("input");
      Object.assign(input, { id: `rc-${key}-${i}`, type: "number", step: "any", required: true, placeholder: "—", readOnly: true });
      input.setAttribute("aria-label", `${angle}° ${key === "diameters" ? "成像宽度" : "相位"}`);
      tr.insertCell().append(input);
    }
  }
  function fill(ref) {
    for (const key of ["diameters", "phases"]) {
      angles.forEach((_, i) => {
        const input = $(`rc-${key}-${i}`);
        input.min = key === "diameters" ? 32 : 0;
        input.max = (key === "diameters" ? draft.station.input_width : draft.station.reference_width) - .000001;
        input.value = ref ? +ref[key][i].toFixed(5) : "";
      });
    }
    $("rcPerspective").value = ref ? +ref.perspective.toFixed(8) : "";
    $("rcSurface").value = (ref || draft.station).raw_surface ? "raw" : "lut";
  }
  function manualValues() {
    const read = key => angles.map((_, i) => $(`rc-${key}-${i}`).valueAsNumber);
    return { diameters: read("diameters"), phases: read("phases"),
      perspective: $("rcPerspective").valueAsNumber, raw_surface: $("rcSurface").value === "raw" };
  }
  // Use a batch-specific source. A pending response must never overwrite a newer selection.
  const stage = $("rcStage"), film = $("rcFilm"), monitor = $("rcMonitor");
  const viewButtons = [...$("rcViewsBar").querySelectorAll("button")];
  let target = null, view = "panorama", transfer, liveTick, zoomed = false, drag;
  const originNames = {current: "当前样管", archive: "原存档", capture: "本次采集", rebuilt: "本次重算", camera: "相机原图"};
  function clearFilm() {
    transfer?.abort();
    clearTimeout(liveTick);
    film.replaceChildren(); monitor.replaceChildren();
    film.hidden = monitor.hidden = true;
    $("rcDimensions").textContent = "";
    $("rcZoom").disabled = true;
    $("rcZoom").textContent = "原大";
    stage.classList.remove("rc-native");
    zoomed = false; drag = null;
  }
  function notice(message, retry = false) {
    $("rcNotice").hidden = !message;
    $("rcNotice").firstElementChild.textContent = message;
    $("rcRetry").hidden = !retry;
  }
  function sizeFilm() {
    const img = film.firstElementChild;
    if (!img || !stage.clientWidth) return;
    // Rotate for display only: the long scan axis runs from left to right.
    const scale = zoomed ? 1 : Math.min(stage.clientWidth / img.naturalHeight, stage.clientHeight / img.naturalWidth);
    const w = Math.floor(img.naturalHeight * scale), h = Math.floor(img.naturalWidth * scale);
    film.style.width = `${w}px`; film.style.height = `${h}px`;
    img.style.width = `${h}px`; img.style.height = `${w}px`;
  }
  new ResizeObserver(sizeFilm).observe(stage);
  function zoom(fx = .5, fy = .5) {
    if (!film.firstElementChild) return;
    zoomed = !zoomed;
    stage.classList.toggle("rc-native", zoomed);
    $("rcZoom").textContent = zoomed ? "全图" : "原大";
    sizeFilm();
    stage.scrollTo(film.clientWidth * fx - stage.clientWidth / 2, film.clientHeight * fy - stage.clientHeight / 2);
  }
  $("rcZoom").onclick = () => zoom();
  film.onclick = e => {
    if (!zoomed) {
      const r = film.getBoundingClientRect();
      zoom((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height);
    }
  };
  stage.onpointerdown = e => {
    if (!zoomed || e.button !== 0) return;
    drag = [stage.scrollLeft + e.clientX, stage.scrollTop + e.clientY];
    stage.setPointerCapture(e.pointerId);
  };
  stage.onpointermove = e => { if (drag) stage.scrollTo(drag[0] - e.clientX, drag[1] - e.clientY); };
  stage.onlostpointercapture = () => { drag = null; };
  async function decode(response, alt) {
    const url = URL.createObjectURL(await response.blob());
    try {
      const img = new Image();
      img.alt = alt; img.draggable = false; img.src = url;
      await img.decode();
      return img;
    } finally { URL.revokeObjectURL(url); }
  }
  async function showMonitor(signal) {
    monitor.hidden = false;
    const tiles = angles.map(angle => {
      const tile = text("div", "");
      tile.append(text("span", `${angle}°`), text("small", "等待画面"));
      monitor.append(tile);
      return tile;
    });
    async function tick() {
      if (signal.aborted || !dialog.open || !isAdmin() || !draft?.remaining) return;
      await Promise.all(tiles.map(async (tile, slot) => {
        try {
          const r = await window.consoleBus.consoleFetch(`/api/preview/${slot}.bmp`, { signal });
          const time = Number(r.headers.get("X-Frame-Captured-At"));
          if (!r.ok || !time || Date.now() - time * 1000 > 2500) throw new Error();
          const image = await decode(r, `${angles[slot]}° 实时画面`);
          if (!signal.aborted) tile.lastElementChild.replaceWith(image);
        } catch {
          if (!signal.aborted) tile.lastElementChild.replaceWith(text("small", "等待画面"));
        }
      }));
      if (!signal.aborted) liveTick = setTimeout(tick, 800);
    }
    await tick();
  }
  async function preview(next, angle = "panorama") {
    clearFilm();
    target = next; view = angle;
    const live = view === "live";
    const many = library && $("rcSavedSource").length > 1;
    $("rcSavedSource").hidden = !many;
    $("rcPipe").hidden = many;
    $("rcPipe").textContent = live ? "过线后自动显示展开图" : target?.pipe_id || "";
    $("rcOrigin").textContent = live ? "四路实时" : "";
    for (const btn of viewButtons) {
      btn.setAttribute("aria-pressed", String(btn.dataset.view === view));
      btn.disabled = btn.dataset.view === "live" ? !draft?.remaining : !target;
    }
    for (const row of $("rcSamples").children) {
      row.classList.toggle("rc-viewing", !live && target?.scope === "sample" && row.dataset.pipe === target.pipe_id);
    }
    if (!target && !live) return notice(library ? "此方案未记录来源样管" : "选择批次或开始采集后，在这里核对成像");
    transfer = new AbortController();
    const { signal } = transfer;
    if (live) { notice(""); return showMonitor(signal); }
    notice("正在加载图像…");
    try {
      const response = await window.consoleBus.consoleFetch("/api/inspection/round-calibration/preview", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...target, view }), signal,
      });
      if (!response.ok) {
        const info = await response.json().catch(() => ({}));
        throw new Error(info.error || "图像暂不可用");
      }
      const img = await decode(response, `${next.pipe_id} ${angle === "panorama" ? "展开图" : angle + "° 原图"}`);
      if (signal.aborted || !dialog.open || !isAdmin()) return;
      $("rcOrigin").textContent = originNames[response.headers.get("X-Calibration-Source")] || "样管";
      $("rcDimensions").textContent = `${img.naturalWidth} × ${img.naturalHeight}`;
      notice(""); film.hidden = false; film.replaceChildren(img); sizeFilm();
      $("rcZoom").disabled = false;
    } catch (err) {
      if (!signal.aborted) notice(err.name === "EncodingError" ? "图片无法解码，请核对原图" : err.message, true);
    }
  }
  const showSample = key => preview({ scope: "sample", pipe_id: key });
  function showSource() {
    const src = sourceList[$("rcSource").selectedIndex];
    return preview(src ? { scope: src.folder_name ? "archive" : "current", pipe_id: src.pipe_id, folder_name: src.folder_name } : null);
  }
  function showProfile(profile) {
    const pick = $("rcSavedSource");
    pick.replaceChildren();
    for (const key of profile?.sample_ids || []) pick.add(new Option(key, key));
    for (const row of $("rcProfiles").children) row.classList.toggle("rc-viewing", row.dataset.id === profile?.id && !!profile);
    pick.onchange = () => preview(pick.value ? { scope: "archive", pipe_id: pick.value } : null);
    pick.onchange();
  }
  function showLastOrSource() {
    const last = draft?.rows.at(-1);
    if (last) showSample(last.pipe_id); else showSource();
  }
  $("rcTemplateSource").onchange = () => { if ($("rcTemplateSource").value) showSample($("rcTemplateSource").value); };
  $("rcSource").onchange = $("rcViewSource").onclick = showSource;
  $("rcRetry").onclick = () => preview(target, view);
  for (const btn of viewButtons) btn.onclick = () => preview(target, btn.dataset.view);

  function panel(showLibrary) {
    library = showLibrary;
    editor.hidden = library;
    $("rcLibrary").hidden = !library;
    const anchor = library ? $("rcProfiles") : editor.querySelector(".rc-grid");
    anchor.before($("rcPreview"));
    if (draft && dialog.open) {
      if (library) showProfile(draft.profiles[0]);
      else if (draft.remaining) preview(null, "live");
      else showLastOrSource();
    }
    $("rcNew").setAttribute("aria-pressed", String(!library));
    $("rcSaved").setAttribute("aria-pressed", String(library));
    $("rcSubmit").hidden = library;
    form.querySelector(".rc-scroll").scrollTop = 0;
    help();
    controls();
  }
  function controls() {
    const running = !!draft?.remaining, blocked = pending || running || !draft;
    $("rcSubmit").textContent = linked() ? "保存标定和模板" : "保存标定";
    $("rcSubmit").disabled = blocked || library || (!manual() && !draft?.recommended) ||
      (!!draft?.rows.length && !draft.used) || (linked() && !draft?.used) ||
      (!$("rcExcludeBox").hidden && !$("rcExclude").checked);
    $("rcStart").disabled = pending || !draft || (!running && draft.rows.length >= draft.limit);
    $("rcStart").dataset.running = String(running);
    $("rcStart").textContent = running ? "停止采集" : "开始采集";
    $("rcBatch").disabled = blocked;
    $("rcSource").disabled = $("rcViewSource").disabled = blocked || !sourceList.length;
    $("rcAdd").disabled = $("rcSource").disabled || draft.rows.length >= draft.limit;
    $("rcLive").hidden = !running;
    $("rcReset").disabled = blocked || !draft?.rows.length;
    $("rcSaved").disabled = blocked;
    $("rcSeed").disabled = blocked;
    $("rcName").readOnly = $("rcDiameter").readOnly = pending;
    $("rcNew").disabled = pending || running;
    $("rcClose").disabled = $("rcCancel").disabled = pending || running;
    for (const el of dialog.querySelectorAll("#rcSamples .rc-remove, #rcProfiles button:not([data-bound]), .rc-switch input")) el.disabled = blocked;
    $("rcLink").hidden = !linked();
    $("rcTemplateSource").disabled = $("rcTemplateName").disabled = !linked() || blocked;
    $("rcTemplateName").required = linked();
    $("rcSeed").hidden = !manual();
    for (const el of dialog.querySelectorAll(".rc-params input[type=number]")) el.readOnly = blocked || !manual();
    $("rcSurface").disabled = blocked || !manual();
    $("rcMethodHint").textContent = manual() ? "相位使用工位参考网格，单位不是角度。手动值仍需通过现场校验。" :
      draft?.recommended ? "以上为采用组的中位数。切换到手动输入可微调。" : "加入有效样管后显示推荐值，或切换到手动输入。";
  }
  function renderSamples() {
    const tray = $("rcSamples"), list = $("rcTemplateSource"), previous = list.value;
    tray.replaceChildren(); list.replaceChildren();
    $("rcCount").textContent = `已采用 ${draft.used} / ${draft.rows.length} 组`;
    if (!draft.rows.length) {
      const empty = text("div", "", "rc-empty");
      empty.innerHTML = `<svg viewBox="0 0 116 64" fill="none" aria-hidden="true"><g stroke="#58818a" stroke-width="1.5"><circle cx="58" cy="32" r="19"/><circle cx="58" cy="32" r="14" stroke-dasharray="3 3"/><path d="M3 32h29m52 0h29M58 6v52" stroke-dasharray="3 4"/></g><g fill="#68e3c2">${angles.map(a => `<rect x="52" y="2" width="12" height="6" rx="2" transform="rotate(${a} 58 32)"/>`).join("")}</g></svg><span>采集新样管，或从历史批次加入</span>`;
      tray.append(empty);
    }
    for (const sample of draft.rows) {
      const row = text("div", "", "rc-sample"), caption = text("div", sample.pipe_id);
      row.dataset.used = String(sample.used);
      row.dataset.pipe = sample.pipe_id;
      const values = sample.measurement?.diameters.map(x => x.toFixed(1)).join(" / ");
      caption.append(text("small", sample.reason || `四路宽度 ${values} px`));
      if (sample.measurement) caption.title = `四路宽度 ${values} px\n相位 ${sample.measurement.phases.map(x => x.toFixed(2)).join(" / ")}\n透视 ${sample.measurement.perspective.toFixed(6)}`;
      const see = button("看图", () => showSample(sample.pipe_id), "rc-plain");
      see.setAttribute("aria-label", `查看 ${sample.pipe_id} 成像`);
      const remove = button("移除", () => request("remove", { pipe_id: sample.pipe_id }), "rc-plain rc-remove");
      row.append(caption, text("span", sample.used ? "采用" : "未采用"), see, remove);
      tray.append(row);
      if (sample.used) list.add(new Option(sample.pipe_id, sample.pipe_id));
    }
    if (!list.length) list.add(new Option("请先加入有效样管", ""));
    if (previous && [...list.options].some(o => o.value === previous)) list.value = previous;
    $("rcExcludeBox").hidden = draft.used === 0 || draft.used === draft.rows.length;
    $("rcExclude").checked = false;
    const offered = [...sources(), ...captures];
    const seen = new Set(draft.rows.map(row => row.pipe_id));
    sourceList = offered.filter(src => {
      if (seen.has(src.pipe_id)) return false;
      seen.add(src.pipe_id);
      return true;
    });
    const select = $("rcSource");
    select.replaceChildren();
    sourceList.forEach((src, i) => select.add(new Option(src.label, String(i))));
    if (!sourceList.length) select.add(new Option(offered.length ? "可选批次均已加入" : "暂无当前或历史样管", ""));
    if (!manual()) fill(draft.recommended);
    $("rcGrid").textContent = `原图 ${draft.station.input_width} px · 相位一圈 ${draft.station.reference_width} px`;
    $("rcCaptureHint").dataset.running = String(!!draft.remaining);
    $("rcCaptureHint").textContent = draft.remaining ? `等待样管过线，还需触发 ${draft.remaining} 次。可随时停止。` :
      draft.rows.length && !draft.used ? "没有一致组，请补采同规格样管或移除异常组。" :
      `用已有样管，请点「加入本轮」。新采集每根触发一次，最多 ${draft.limit} 组。`;
    tray.scrollTop = tray.scrollHeight;
  }
  function renderProfiles() {
    const box = $("rcProfiles");
    box.replaceChildren();
    $("rcTotal").textContent = draft.profiles.length;
    if (!draft.profiles.length) box.append(text("p", "尚未保存命名方案。随模板记录的单次测量不在此列。", "rc-caption"));
    for (const profile of draft.profiles) {
      const row = text("div", "", "rc-profile"), title = text("div", profile.name);
      const ref = profile.reference, spec = profile.diameter_mm ? `Φ${profile.diameter_mm} mm · ` : "";
      row.dataset.id = profile.id;
      const station = profile.method === "station";
      const method = station ? `工位基准存档 · 原图 ${ref.input_width} px` : profile.method === "manual" ? "手动输入" : `${profile.sample_ids.length} 组中位数`;
      title.append(text("small", `${spec}${method} · ${ref.raw_surface ? "原始灰度" : "按配方调整"} · ${profile.templates.length ? "关联：" + profile.templates.join("、") : "未关联模板"}`),
        text("small", `宽度 ${ref.diameters.map(x => x.toFixed(2)).join(" / ")} px　相位 ${ref.phases.map(x => x.toFixed(2)).join(" / ")} px　透视 ${ref.perspective.toFixed(6)}`));
      const copy = button("复制参数", () => {
        form.elements.method.value = "manual";
        $("rcName").value = profile.name.slice(0, 55) + " 副本";
        $("rcDiameter").value = profile.diameter_mm || "";
        fill(ref); panel(false);
        help("已复制到手动输入。保存后将建立新方案，不修改原方案。");
      });
      const remove = button("删除", () => {
        const hint = station ? "仅移除库内存档，工位配方仍然生效。" : "删除后该方案不再参与计算。";
        if (window.confirm(`删除标定「${profile.name}」？${hint}`)) request("delete", { id: profile.id });
      }, "rc-delete");
      if (profile.templates.length) {
        remove.dataset.bound = "true"; remove.disabled = true; remove.title = "已被模板引用";
      }
      row.append(title);
      if (profile.sample_ids?.length) row.append(button("查看样管", () => {
        showProfile(profile);
        form.querySelector(".rc-scroll").scrollTop = 0;
      }));
      row.append(copy, remove); box.append(row);
    }
  }
  function schedule() {
    clearTimeout(polling);
    if (dialog.open && draft?.remaining) polling = setTimeout(() => request("status"), 750);
  }
  async function request(action, fields = {}) {
    if (pending || !isAdmin()) return;
    const poll = action === "status" && draft != null;
    const id = ++serial;
    if (!poll) {
      pending = true;
      controls();
      help(action === "save" ? "正在验证并保存…" : action === "add"
        ? "正在核验样管，旧批次会用四路原图重新展开…" : "正在处理…");
    }
    try {
      const reply = await api("/round-calibration", { action, revision: draft?.revision, ...fields });
      if (id !== serial || !isAdmin() || !dialog.open) return;
      const oldLast = draft?.rows.at(-1)?.pipe_id;
      const changed = draft?.revision !== reply.calibration.revision || draft?.remaining !== reply.calibration.remaining;
      draft = reply.calibration;
      if (draft.captures) {
        captures = draft.captures.map(src => ({ ...src, label: `仅采集 · ${src.pipe_id}` }));
      }
      if (!poll || changed) {
        sync(reply);
        renderSamples(); renderProfiles(); help();
        if (action !== "save") {
          const last = draft.rows.at(-1)?.pipe_id;
          if (library) showProfile(draft.profiles[0]);
          else if (action === "start" || (!poll && draft.remaining)) preview(last ? { scope: "sample", pipe_id: last } : null, "live");
          else if (last && (last !== oldLast || action === "add")) showSample(last);
          else if (!poll || !draft.remaining) showLastOrSource();
        }
      }
      if (action === "save") {
        form.reset(); dialog.close(); saved(fields.mode === "both");
      } else if (action === "delete") help("标定已删除。");
    } catch (err) {
      if (id === serial) help(err.message, true);
    } finally {
      if (id === serial) { pending = false; controls(); schedule(); }
    }
  }
  $("roundOpen").addEventListener("click", () => {
    if (!isAdmin() || dialog.open) return;
    draft = null; captures = []; pending = false; panel(false); dialog.showModal();
    preview(null);
    request("status", { include_sources: true });
  });
  $("rcNew").onclick = () => panel(false);
  $("rcSaved").onclick = () => panel(true);
  $("rcSeed").onclick = () => fill(draft.station);
  $("rcClose").onclick = $("rcCancel").onclick = () => dialog.close();
  $("rcStart").onclick = () => {
    if (draft.remaining) return request("stop");
    if ($("rcBatch").reportValidity()) request("start", { count: $("rcBatch").valueAsNumber });
  };
  $("rcReset").onclick = () => request("reset");
  $("rcAdd").onclick = () => {
    const source = sourceList[$("rcSource").selectedIndex];
    if (source) request("add", { pipe_id: source.pipe_id, folder_name: source.folder_name });
  };
  form.addEventListener("change", e => {
    if (e.target.name === "method" && !manual()) fill(draft.recommended);
    if (e.target.name === "mode" && linked() && $("rcTemplateSource").value) showSample($("rcTemplateSource").value);
    controls(); help();
  });
  form.onsubmit = event => {
    event.preventDefault();
    if ($("rcSubmit").disabled || library) return;
    request("save", { mode: form.elements.mode.value, name: $("rcName").value,
      diameter_mm: $("rcDiameter").value ? $("rcDiameter").valueAsNumber : null,
      method: form.elements.method.value, values: manual() ? manualValues() : undefined,
      template_name: $("rcTemplateName").value, template_source: $("rcTemplateSource").value,
      accept_exclusions: $("rcExclude").checked });
  };
  dialog.oncancel = e => {
    if (zoomed) { e.preventDefault(); zoom(); }
    else if (pending || draft?.remaining) e.preventDefault();
  };
  dialog.onclose = () => { serial++; clearTimeout(polling); clearFilm(); target = null; };
  window.addEventListener("console:accesschange", () => {
    if (!isAdmin()) { clearFilm(); dialog.close(); form.reset(); draft = null; }
  });
};
