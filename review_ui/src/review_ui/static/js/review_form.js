// The review form: fields, team lookup and the save/ready/... actions.
//
// Every action sends the job version this page was loaded with
// (expected_version). If someone else changed the job in between, the
// orchestrator answers 409; we then reload the page and tell the reviewer,
// listing the values they had typed so nothing is silently lost.
import { errorMessage, flashAfterReload, sendJson, showFlash } from "./common.js";
import { t } from "./text.js";

// The action Ctrl+Enter triggers: whichever "move it forward" button exists.
const PRIMARY_ACTIONS = ["ready", "reprocess", "retry"];
// Actions that send the passagem on to a clip: the passagem warnings
// (LIVESTACK-45) are confirmed first.
const RENDERING_ACTIONS = ["ready", "reprocess"];

function numberOrNull(raw, parse) {
  const text = raw.trim();
  if (text === "") return null;
  const value = parse(text);
  return Number.isFinite(value) ? value : null;
}

// The body of PATCH …/review: only the fields that have a value
// (an empty field means "leave as is", like in the API). Exported so the
// tests can run it in Node on a stand-in form (test_pass_result_toggle_js.py).
export function collectReviewBody(form, version, action) {
  const body = { expected_version: version, action };
  const prova = form.elements.prova.value.trim();
  if (prova) body.prova = prova;
  // "Vídeo geral" (LIVESTACK-74): the box and its fields, and none of the
  // car's (the orchestrator stores car and passagem as empty; the result,
  // the clock and the wait never apply, so they are left as they are).
  if (form.elements.general_video) {
    body.general_video = form.elements.general_video.checked;
    if (body.general_video) {
      Object.assign(body, generalVideoFields(form));
      return body;
    }
  }
  return Object.assign(body, carVideoFields(form, action));
}

// The general video's fields as typed; an empty text is sent as "" (clear it),
// since a field left out means "keep".
function generalVideoFields(form) {
  return {
    general_title: form.elements.general_title.value.trim(),
    general_second_line: form.elements.general_second_line.value.trim(),
    no_lower_third: form.elements.no_lower_third.checked,
    ...pictureFields(form),
    ...cutFields(form),
  };
}

function cutFields(form) {
  const fields = {};
  const cutIn = numberOrNull(form.elements.cut_in_s.value, parseFloat);
  if (cutIn !== null) fields.cut_in_s = cutIn;
  const cutOut = numberOrNull(form.elements.cut_out_s.value, parseFloat);
  if (cutOut !== null) fields.cut_out_s = cutOut;
  return fields;
}

// "Imagem e som" (LIVESTACK-50): always sent, like show_pass.
function pictureFields(form) {
  const fields = { rotation: Number(form.elements.rotation.value) || 0 };
  const framing = form.elements.framing?.value;
  if (framing) fields.framing = framing;
  const cropPosition = Number(form.elements.crop_position?.value);
  if (Number.isFinite(cropPosition)) fields.crop_position = cropPosition;
  fields.no_audio = form.elements.no_audio.checked;
  // "Música de fundo" (LIVESTACK-87): keep, reduce or remove. The three
  // radio buttons share one name; left out (an older page), the saved
  // choice is kept.
  const music = form.elements.music?.value;
  if (music) fields.music = music;
  return fields;
}

// A car's video: car, passagem, the toggles, the result, the clock and the wait.
function carVideoFields(form, action) {
  const body = {};
  const carNumber = numberOrNull(form.elements.car_number.value, (t) => parseInt(t, 10));
  if (carNumber !== null) body.car_number = carNumber;
  const passagem = numberOrNull(form.elements.passagem.value, (t) => parseInt(t, 10));
  if (passagem !== null) body.passagem = passagem;
  Object.assign(body, cutFields(form));
  body.show_pass = form.elements.show_pass.checked;
  Object.assign(body, pictureFields(form));
  // "Mostrar resultado da passagem" (LIVESTACK-47): the box is only on the
  // page for a prova with results configured; left out, the orchestrator
  // keeps the job's value (or the prova's default).
  const showPassResult = form.elements.show_pass_result;
  if (showPassResult) body.show_pass_result = showPassResult.checked;
  // "Cronômetro" (LIVESTACK-48): only on the page for a prova with a clock,
  // like the result's box. An empty largada field removes the mark (an
  // empty field means "keep" everywhere else, so removing is its own flag).
  const largada = form.elements.largada_s;
  if (largada) {
    const seconds = numberOrNull(largada.value, parseFloat);
    if (seconds === null) body.clear_largada = true;
    else body.largada_s = seconds;
  }
  const showClock = form.elements.show_clock;
  if (showClock) body.show_clock = showClock.checked;
  // The speed mark (LIVESTACK-67): only in the clock block of a prova with a
  // speed under its clock; like the largada, empty removes the mark.
  const speedMark = form.elements.speed_mark_s;
  if (speedMark) {
    const seconds = numberOrNull(speedMark.value, parseFloat);
    if (seconds === null) body.clear_speed_mark = true;
    else body.speed_mark_s = seconds;
  }
  // The "Resultado" mark (LIVESTACK-75): only in the result block of a prova
  // whose result appears from it; like the largada, empty removes the mark.
  const resultMark = form.elements.result_mark_s;
  if (resultMark) {
    const seconds = numberOrNull(resultMark.value, parseFloat);
    if (seconds === null) body.clear_result_mark = true;
    else body.result_mark_s = seconds;
  }
  // "Não concluiu" (LIVESTACK-91): only in its block, for a prova in the
  // pass-results configuration. Like the largada, an empty mark removes it.
  const runAborted = form.elements.run_aborted;
  if (runAborted) body.run_aborted = runAborted.checked;
  const abortMark = form.elements.abort_mark_s;
  if (abortMark) {
    const seconds = numberOrNull(abortMark.value, parseFloat);
    if (seconds === null) body.clear_abort_mark = true;
    else body.abort_mark_s = seconds;
  }
  // "Esperar o resultado oficial" (LIVESTACK-62): only with "Pronto" and
  // "Salvar e reprocessar", and only while the box is shown (js/result_wait.js
  // disables a hidden one). Left out, the clip is rendered at once.
  const waitForResult = form.elements.wait_for_result;
  if (RENDERING_ACTIONS.includes(action) && waitForResult && !waitForResult.disabled) {
    body.wait_for_result = waitForResult.checked;
  }
  return body;
}

// "Descartar" (LIVESTACK-90). `clipMayBeInStudio`: a clip of this video was
// delivered or is on its way (the page's data-clip-may-be-in-studio).
// The question the reviewer must confirm: the usual one, or the notice
// that the clip leaves the studio and that what already aired stays aired.
export function discardQuestion(clipMayBeInStudio) {
  return t(clipMayBeInStudio ? "script.confirm_discard_delivered" : "script.confirm_discard");
}

// What a confirmed discard sends. No fields: a half-typed one must not make
// it fail. The acknowledgement goes only after the notice above was
// confirmed; without it the orchestrator refuses to discard a delivered clip.
export function discardBody(version, clipMayBeInStudio) {
  const body = { expected_version: version, action: "discard" };
  if (clipMayBeInStudio) body.acknowledge_delivered_clip = true;
  return body;
}

// `confirmForward()` is asked before "Pronto" and "Salvar e reprocessar";
// false stops the action (js/passagem_help.js: the reviewer saw a warning).
export function setupReviewForm({ form, jobElement, confirmForward = () => true }) {
  const jobId = jobElement.dataset.jobId;
  const teamText = document.getElementById("team-name");
  let version = Number(jobElement.dataset.version);
  let unsavedChanges = false;
  let busy = false;

  function collect(action) {
    return collectReviewBody(form, version, action);
  }

  // "Os valores que você tinha digitado: prova Enduro, carro 42." (or nothing).
  function describeValues(body) {
    const parts = [];
    for (const key of ["prova", "car_number", "passagem", "general_title", "cut_in_s", "cut_out_s"]) {
      if (body[key] !== undefined) parts.push(t(`script.value.${key}`, { value: body[key] }));
    }
    return parts.length ? ` ${t("script.your_values", { values: parts.join(", ") })}` : "";
  }

  function markMissing(fields) {
    for (const element of form.querySelectorAll(".missing")) element.classList.remove("missing");
    for (const name of fields ?? []) form.elements[name]?.classList.add("missing");
  }

  function setBusy(value) {
    busy = value;
    for (const button of form.querySelectorAll("button")) button.disabled = value;
  }

  async function run(action) {
    // form.inert: someone else is on the video and this reviewer has not
    // chosen "Revisar mesmo assim" yet (js/presence.js); Ctrl+S waits too.
    if (busy || form.inert || !form.querySelector(`[data-action="${action}"]`)) return;
    const clipMayBeInStudio = jobElement.dataset.clipMayBeInStudio === "true";
    if (action === "discard" && !window.confirm(discardQuestion(clipMayBeInStudio))) return;
    if (RENDERING_ACTIONS.includes(action) && !confirmForward()) return;
    // Discard and restore need no fields; sending none keeps them from failing on a half-typed one.
    let body;
    if (action === "discard") body = discardBody(version, clipMayBeInStudio);
    else if (action === "restore") body = { expected_version: version, action };
    else body = collect(action);
    setBusy(true);
    const result = await sendJson(`/review/api/jobs/${encodeURIComponent(jobId)}/review`, "PATCH", body);
    setBusy(false);

    if (result.ok) {
      version = result.data.job.version;
      jobElement.dataset.version = String(version);
      unsavedChanges = false;
      markMissing([]);
      if (action === "save" && !result.data.refresh_page) {
        showFlash(t("script.saved_version", { message: result.data.message, version }), "success");
        // Saved without a reload: the overlay preview fetches its server
        // texts again (result line, official time, names).
        form.dispatchEvent(new CustomEvent("review-saved"));
      } else if (action === "save") {
        // A clip exists: reload so the warning about the clip on air shows now.
        flashAfterReload(t("script.saved_version", { message: result.data.message, version }), "warning");
        window.location.reload();
      } else {
        // The state changed, so the buttons and status do too: reload.
        flashAfterReload(result.data.message, "success");
        window.location.reload();
      }
      return;
    }
    if (result.data?.reload) {
      // 409: the page is out of date. Reload with the current job and say why.
      const current = result.data.error.details?.current_version;
      let why = t("script.no_longer_possible");
      if (result.data.error.code === "version_conflict") {
        why = current
          ? t("script.version_conflict_now", { version: current })
          : t("script.version_conflict");
      }
      flashAfterReload(why + describeValues(body), "warning");
      unsavedChanges = false;
      window.location.reload();
      return;
    }
    if (result.data?.error?.code === "missing_review_fields") {
      markMissing(result.data.error.details?.missing);
    }
    showFlash(errorMessage(result), "error");
  }

  // --- Team name from the car number (GET /teams/{car} via the UI). ---
  // Each answer is also sent to the page as a "team-looked-up" event, so the
  // overlay preview (js/overlay_preview.js) shows the typed car's team
  // without waiting for a save. `team` is the API's answer, or null.
  function announceTeam(carNumber, team) {
    form.dispatchEvent(new CustomEvent("team-looked-up", { detail: { carNumber, team } }));
  }
  let lookupTimer = null;
  async function lookUpTeam() {
    const carNumber = numberOrNull(form.elements.car_number.value, (t) => parseInt(t, 10));
    if (carNumber === null) {
      teamText.textContent = "";
      announceTeam(null, null);
      return;
    }
    teamText.textContent = t("script.team_looking_up");
    const result = await sendJson(`/review/api/teams/${carNumber}`, "GET");
    // Ignore a late answer for a number the reviewer already changed.
    if (numberOrNull(form.elements.car_number.value, (t) => parseInt(t, 10)) !== carNumber) return;
    teamText.replaceChildren();
    announceTeam(carNumber, result.ok ? result.data : null);
    if (result.ok) {
      // The names a clip shows, by the Settings page's choices (full or short).
      const schoolText = result.data.clip_school_name ?? result.data.school;
      const school = schoolText ? ` (${schoolText})` : "";
      const name = document.createElement("strong");
      name.textContent = result.data.clip_team_name ?? result.data.team_name;
      teamText.append(t("script.team"), name, school);
    } else if (result.status === 404) {
      teamText.textContent = t("script.team_not_found", { car: carNumber });
    } else {
      teamText.textContent = t("script.team_lookup_failed", { error: errorMessage(result) });
    }
  }
  form.elements.car_number.addEventListener("input", () => {
    clearTimeout(lookupTimer);
    lookupTimer = setTimeout(lookUpTeam, 350);
  });

  for (const button of form.querySelectorAll("[data-action]")) {
    button.addEventListener("click", () => run(button.dataset.action));
  }
  form.addEventListener("input", () => {
    unsavedChanges = true;
  });
  form.addEventListener("submit", (event) => event.preventDefault());
  window.addEventListener("beforeunload", (event) => {
    if (unsavedChanges) event.preventDefault();
  });

  return {
    run,
    runPrimary() {
      const action = PRIMARY_ACTIONS.find((name) => form.querySelector(`[data-action="${name}"]`));
      if (action) run(action);
    },
    version: () => version,
  };
}
