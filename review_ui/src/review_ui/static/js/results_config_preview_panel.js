// The live preview under each prova of the pass-results form (LIVESTACK-77).
//
// Each open prova has a car (from the synced teams) and a passagem; after
// any change of the form or of those two, and a short pause, the form's
// text (saved or not) is tried with "Testar" for them
// (js/results_config_requests.js) and the answer drawn with the overlay's
// theme (js/results_config_preview.js). The choices and the last answer of
// each prova are kept here, so the form can be rebuilt without losing them.
import { t } from "./text.js";
import { drawPreview } from "./results_config_preview.js";
import { element } from "./results_config_render.js";
import { PREVIEW_DELAY_MS, fetchPreview, pausedCaller } from "./results_config_requests.js";

// `root` holds the form, `textarea` the JSON box, `pageData` the synced provas and teams.
export function createPreviews({ root, textarea, pageData }) {
  // Per prova: {car, passagem} as picked, and the last answer.
  const choices = {};
  const answers = {};
  const callers = {};

  // Ask for the prova's preview after a pause (nothing until a car is picked).
  function soon(provaId) {
    const choice = choices[provaId];
    if (!choice?.car) return;
    callers[provaId] ??= pausedCaller(
      PREVIEW_DELAY_MS,
      () => fetchPreview({
        configText: textarea.value,
        provaId,
        carNumber: Number(choices[provaId].car),
        passagem: Number(choices[provaId].passagem) || 1,
      }),
      (answer) => {
        answers[provaId] = answer.ok ? answer.data : { refused_html: answer.message };
        draw(provaId);
      },
    );
    callers[provaId].soon();
  }

  // Draw the last answer into the prova's box, if both are there.
  function draw(provaId) {
    const box = root.querySelector(`[data-preview-for="${CSS.escape(provaId)}"]`);
    const answer = answers[provaId];
    if (!box || !answer) return;
    const synced = pageData.provas.find((prova) => prova.id === provaId);
    drawPreview(box, answer, {
      provaName: synced?.name ?? provaId,
      passagem: Number(choices[provaId]?.passagem) || 1,
      rowTitle: t("script.configurator.preview.row"),
    });
  }

  // "Prévia": the car and passagem pickers, and the box the answer is drawn in.
  function block(provaId) {
    const choice = (choices[provaId] ??= { car: "", passagem: "1" });
    const block = element("section", "configurator-preview");
    block.append(
      element("h4", "", t("script.configurator.preview")),
      element("p", "hint", t("script.configurator.preview.hint")),
    );
    const car = element("select");
    car.append(new Option(t("script.configurator.preview.choose_car"), ""));
    for (const team of pageData.teams) car.append(new Option(team.label, String(team.car_number)));
    car.value = choice.car;
    car.dataset.focus = `preview-car:${provaId}`;
    const passagem = element("input");
    passagem.type = "number";
    passagem.min = "1";
    passagem.max = "999";
    passagem.inputMode = "numeric";
    passagem.value = choice.passagem;
    passagem.dataset.focus = `preview-passagem:${provaId}`;
    const pick = () => {
      choice.car = car.value;
      choice.passagem = passagem.value;
      soon(provaId);
    };
    car.addEventListener("change", pick);
    passagem.addEventListener("input", pick);
    const carLabel = element("label", "", t("script.configurator.preview.car"));
    carLabel.append(car);
    const passagemLabel = element("label", "", t("script.configurator.preview.passagem"));
    passagemLabel.append(passagem);
    const pickers = element("div", "inline-fields");
    pickers.append(carLabel, passagemLabel);
    const box = element("div", "configurator-preview-box");
    box.dataset.previewFor = provaId;
    if (!choice.car) box.append(element("p", "hint", t("script.configurator.preview.pick_a_car")));
    block.append(pickers, box);
    return block;
  }

  return { soon, draw, block };
}
