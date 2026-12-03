// The pass-results form's calls to the review UI (LIVESTACK-77).
//
// Four JSON endpoints (routes_admin_pass_results_api.py), each relaying
// an orchestrator route as the signed-in admin:
//   GET  …/tables            the event's results tables, with their labels
//   GET  …/tables/{id}       one table's columns, with their labels
//   POST …/check             the save's own check, one pt-BR sentence per problem
//   POST …/preview           "Testar" for one prova, car and passagem, unsaved text
// The check and the previews wait for a pause in the typing (a debounce),
// and an answer that arrives after a newer question was asked is dropped,
// so a slow answer never overwrites a newer one.
import { errorMessage, sendJson } from "./common.js";

const BASE = "/review/api/admin/pass-results";
// How long the typing must pause before the check and the previews are asked.
export const CHECK_DELAY_MS = 400;
export const PREVIEW_DELAY_MS = 600;
// What a table id looks like (1 to 3 letters or digits): others are not asked.
const TABLE_ID = /^[A-Za-z0-9]{1,3}$/;

export function isTableId(value) {
  return TABLE_ID.test(value ?? "");
}

// {ok: true, data} or {ok: false, message} (the sentence to show, pt-BR).
async function ask(url, method, body) {
  const result = await sendJson(url, method, body);
  return result.ok ? { ok: true, data: result.data } : { ok: false, message: errorMessage(result) };
}

export function fetchTables() {
  return ask(`${BASE}/tables`, "GET");
}

export function fetchColumns(shortId) {
  return ask(`${BASE}/tables/${encodeURIComponent(shortId)}`, "GET");
}

export function fetchCheck(configText) {
  return ask(`${BASE}/check`, "POST", { config_text: configText });
}

export function fetchPreview({ configText, provaId, carNumber, passagem }) {
  return ask(`${BASE}/preview`, "POST", {
    config_text: configText,
    prova_id: provaId,
    car_number: carNumber,
    passagem,
  });
}

// A call made at most once per pause: `run()` waits `delay` ms after the
// last `soon()`, then calls `request()`; `answered(answer)` gets only the
// answer of the newest request.
export function pausedCaller(delay, request, answered) {
  let timer = null;
  let newest = 0;
  async function run() {
    newest += 1;
    const mine = newest;
    const answer = await request();
    if (mine === newest) answered(answer);
  }
  return {
    soon() {
      clearTimeout(timer);
      timer = setTimeout(run, delay);
    },
    now() {
      clearTimeout(timer);
      return run();
    },
  };
}
