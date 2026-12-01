// "Vídeo geral (entrevista, vários carros…)" on the job page (LIVESTACK-74).
//
// A general video is about no one car. Ticking the box hides what only a
// car's video has (car number, passagem, team, "Mostrar o número da
// passagem", the result and clock blocks, "Outros vídeos deste carro" and
// the wait for the official result: every [data-car-only] part) and shows
// the title, the second line and "Sem tarja". Unticking brings them back.
// Nothing is reloaded and nothing typed is lost; the orchestrator stores
// car and passagem as empty when the box is saved ticked.
//
// The page also tells the overlay preview, which draws the title's lower
// third (or none, "Sem tarja") while the box is ticked.

// True when the job page's "Vídeo geral" box is ticked (false without the box).
export function isGeneralVideo(form) {
  return Boolean(form.elements.general_video?.checked);
}

// Which parts show for a box ticked (`general`) or not, as plain data so it
// is tested in Node: the car's parts, the general fields, the "prova is
// optional" hint.
export function visibleParts(general) {
  return { carParts: !general, generalFields: general, provaOptionalHint: general };
}

export function setupGeneralVideo({ form }) {
  const box = form.elements.general_video;
  if (!box) return;
  const generalFields = document.getElementById("general-fields");
  const provaOptionalHint = document.getElementById("prova-optional");

  function show() {
    const parts = visibleParts(box.checked);
    for (const element of form.querySelectorAll("[data-car-only]")) element.hidden = !parts.carParts;
    if (generalFields) generalFields.hidden = !parts.generalFields;
    if (provaOptionalHint) provaOptionalHint.hidden = !parts.provaOptionalHint;
    form.dispatchEvent(new CustomEvent("general-video-changed", { detail: { general: box.checked } }));
  }

  box.addEventListener("change", show);
}
