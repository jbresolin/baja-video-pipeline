# Results API samples

Real answers of the Baja results API (public data, `docs/results-api.md` of
tiagomartines11/baja-sae-brasil-online), for tests that read pass data.

* `26BR_MAN.json`: `/resultados/resultado.php?evt=26BR&id=26BR_MAN`
  (Manobrabilidade, 2026 national event): two runs per car in the list
  columns "Tempo" and "Tempo Corrigido"; "-" for a run not done.
* `26BR_MAN.display.json`: the same with `&display=1`. The display HTML
  carries the penalties: `66 (4<img class='cone'>)` = 4 cones,
  `58 (8<img class='cone'>/2<img class='gate'>)` = 8 cones and 2 gates.
  Runs are separated by `<br />`; the best one is in `<b>`.

Do not edit them by hand: replace them with a fresh answer from the API.

## Aceleração e Velocidade (LIVESTACK-67)

* `26BR_ACE.display.json` (column "Aceleração", seconds) and
  `26BR_VEL.display.json` (column "Velocidade", km/h): the two results
  tables of prova AVF, in the API's `&display=1` shape. **Derived, not
  fetched**: the API's answers for these tables were not captured, so they
  were built from the old results-page snapshots of the scoring repository
  (tiagomartines11/baja-sae-brasil-online,
  `baja-php/tests/results-snapshots/26BR/26BR_ACE.json`, `26BR_VEL.json`
  and `formulas.AVF.json`, where run n of ACE pairs with run n of VEL).
* Kept from the snapshots: cars 1, 2, 4 and 7, their positions, points
  and every run value as published ("4.354<br> <b>4.328</b>" became a
  list cell, raw `[4.354, 4.328]`, display `4.354<br /> <b>4.328</b>`; a
  run not done stays `"-"`). Car 2 did one run only: its second run has
  no acceleration and no speed.
* Changed: the team names, schools and states are **invented** (this
  repository is public), and the old pages' `<br>` is written `<br />` as
  the API writes it.

These two may be edited by rebuilding them from the snapshots; replace
them with real API answers once they can be captured.

## Suspensão, obstacle by obstacle (LIVESTACK-73)

* `26SU_SUS.json`: the results table `26SU_SUS` of the 2026 SU event,
  shared by the three obstacle provas ST1, ST2 and ST3 (and PRS, a
  tie-break the pipeline ignores). Each car has one list cell per
  obstacle, "Passou Obstáculo 1/2/3", one value per attempt:
  `"SIM (1 )"` = passed, touching 1 cone; `"NÃO (0 )"` = not passed,
  no cone; `null` = an attempt not run yet. The cells have `raw` only,
  no `display`, as the API sent them.
* **Derived, not fetched whole**: the column layout and the attempt
  values of three cars are the real ones (car 14's three obstacles, car
  11's first attempt at obstacle 1, car 1 with every slot empty), as
  quoted in the LIVESTACK-73 brief. Car 11's obstacles 2 and 3 are left
  empty.
* Changed: the team names, schools and states are **invented** (this
  repository is public), and the "Passagens" and "Pontos" values are made
  up (no test reads them).

## Manobrabilidade with empty attempts skipped in `display` (2026-12-03)

* `26SU_MAN.json`: the results table `26SU_MAN` of the 2026 SU event with
  `&display=1`, as João pasted it from the API. Six attempt slots per car
  in "Tempo" and "Tempo Corrigido"; `raw` keeps a `null` for each empty
  slot, but **`display` has lines only for the attempts that have a
  value** (car 14: raw `[34.58, null, "37.5 (4 )", …]`, display
  `34.58<br /> 37.5 (4<img class='gate'>)…`). Two kinds of penalty:
  `cone` and `gate`, sometimes both on one attempt (car 2:
  `45.67 (3<img class='cone'>/1<img class='gate'>)`).
* Kept: the columns, positions, points and every `raw`/`display` value.
* Changed: the team names, schools and states are **invented** (this
  repository is public).

## Tração: a distance or a time, run by run (LIVESTACK-89)

* `26SU_TRA.json`: the results table `26SU_TRA` of the 2026 SU event, for
  prova TRA. A run has either a distance (the car stopped on the way,
  column "Distância", metres) or a time (it completed the course, column
  "Tempo", seconds): one of the two list columns has a value for the run
  and the other has `null`.
* **Built by hand, not fetched: the API's real answer for this table was
  not seen.** The run values of cars 2 and 9 are the ones the 2026 SU
  results page shows, as quoted in the LIVESTACK-89 brief (car 2:
  Distância `15,81` then `–`, Tempo `–` then `23,03`; car 9: Distância
  `15,93` and `22,6`, Tempo `–` and `–`). The shape is assumed to be
  `26SU_MAN.json`'s: list columns with one slot per run, `raw` keeping a
  `null` for an empty slot and `display` skipping it. Two slots per car,
  the column order, the "Pontos" values and the positions are guesses (no
  test reads the last two).
* Car 11 is added with every slot empty, for "no result yet".
* The team names, schools and states are **invented** (this repository is
  public).

Replace it with the API's real answer once it can be captured; if the
real shape differs (a `"-"` instead of `null`, another column name), the
tests of `tests/orchestrator/test_result_alternatives_*.py` say what the
pipeline expects.
