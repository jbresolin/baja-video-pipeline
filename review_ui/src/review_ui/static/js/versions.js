// The job page's version buttons (LIVESTACK-92): "Publicar" and "Descartar
// esta versão" on a version held for review, and "Voltar para a versão
// anterior" under "Versões do clipe".
//
// "Descartar esta versão" and "Voltar" ask first, with the browser's own
// confirm box (drawn over the page, so nothing on the page moves). Only
// after "Voltar" was confirmed does the request carry the acknowledgement
// the orchestrator requires: the version being removed was delivered.
import { errorMessage, flashAfterReload, sendJson, showFlash } from "./common.js";
import { t } from "./text.js";

// The question asked before each action, or null when none is asked.
export function versionActionQuestion(action) {
  if (action === "drop-held-version") return t("script.confirm_drop_held");
  if (action === "roll-back-version") return t("script.confirm_roll_back");
  return null;
}

// What a confirmed action sends to the review UI.
export function versionActionBody(action, version) {
  const body = { expected_version: version };
  if (action === "roll-back-version") body.acknowledge_delivered_clip = true;
  return body;
}

export function setupVersionActions({ jobElement, confirm = (question) => window.confirm(question) }) {
  document.addEventListener("click", async (event) => {
    const button = event.target.closest?.("[data-version-action]");
    if (!button) return;
    const action = button.dataset.versionAction;
    const question = versionActionQuestion(action);
    if (question !== null && !confirm(question)) return;
    button.disabled = true;
    const jobId = encodeURIComponent(jobElement.dataset.jobId);
    const body = versionActionBody(action, Number(jobElement.dataset.version));
    const result = await sendJson(`/review/api/jobs/${jobId}/versions/${action}`, "POST", body);
    if (result.ok) {
      // The state, the clip and the buttons all change: reload.
      flashAfterReload(result.data.message, "success");
      window.location.reload();
      return;
    }
    if (result.data?.reload) {
      flashAfterReload(t("script.no_longer_possible"), "warning");
      window.location.reload();
      return;
    }
    button.disabled = false;
    showFlash(errorMessage(result), "error");
  });
}
