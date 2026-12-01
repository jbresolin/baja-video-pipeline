"""Where a general video's clip goes, and how it is listed (LIVESTACK-74).

What this module is for: a car's clip is filed by prova, car and passagem
("enduro/42/enduro-042-p3.mp4"). A general video has no car and no
passagem, so its clip goes to "geral/<YYYYMMDD-HHMM>-<title>.mp4": when it
was filmed (São Paulo time) and its title. The orchestrator picks the name
when a worker claims the render and hands it out with the task.

What these tests prove:
* the name is built from the recording time and the title;
* two general videos filmed in the same minute with the same title never
  get the same name, even when the second is claimed before the first is
  delivered ("-v2");
* a reprocessed general video gets a new name, so the version on air is
  never written over; the archive and download names are each version's own;
* a claim that was lost before delivery gets its name back;
* a clip uploaded to the outbox (no studio online) is filed under the name
  the worker was given, and the studio is told that name;
* the clip manifest (the "Clipes" page) lists general clips with their title,
  and filtering by prova leaves out general videos without one.

What they deliberately do not cover: the name format's own corner cases
(tests/shared/test_general_clip_layout.py) and the studio's playlist
(tests/worker/test_general_video_studio.py).
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from orchestrator.background.sweepers import expire_leases_once
from orchestrator.testing.scenarios import ask_next, claim_ok
from shared.models import TaskKind
from tests.orchestrator.general_video_data import (
    FEATURES_0_9_0,
    INTERVIEW_TITLE,
    edit_review_ok,
    enroll_master,
    enroll_studio,
    job_in_review,
    make_general_ready,
    render_and_push,
    render_to_outbox,
)

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
SECOND_CLIP = b"final-clip-second-version-" * 300


def filming_minute(harness, job_id) -> str:
    """The job's recording time as the file name writes it: "20261025-0915"."""
    recorded_at = datetime.fromisoformat(harness.job(job_id)["recorded_at"])
    return recorded_at.astimezone(SAO_PAULO).strftime("%Y%m%d-%H%M")


def test_the_clip_goes_to_geral_named_after_the_filming_minute_and_the_title(harness):
    # Arrange: an interview made ready with its title.
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title=INTERVIEW_TITLE)

    # Act: the master claims the render.
    _, task = claim_ok(harness, master, job_id, TaskKind.PROCESS)

    # Assert: "geral/<minute>-<title as a slug>.mp4".
    minute = filming_minute(harness, job_id)
    assert task["clip_relative_path"] == f"geral/{minute}-entrevista-diretor-de-prova.mp4", (
        "a general clip is named after its filming minute and its title"
    )


def test_two_videos_of_the_same_minute_and_title_never_share_a_name(harness):
    # Arrange: two interviews received in the same minute, both titled the
    # same. Neither has been rendered yet.
    master = enroll_master(harness)
    first = job_in_review(harness, master)
    second = job_in_review(harness, master)
    make_general_ready(harness, first, title="Entrevista")
    make_general_ready(harness, second, title="Entrevista")
    assert filming_minute(harness, first) == filming_minute(harness, second), "same minute"

    # Act: the first is claimed (not delivered yet), then the second.
    _, first_task = claim_ok(harness, master, first, TaskKind.PROCESS)
    _, second_task = claim_ok(harness, master, second, TaskKind.PROCESS)

    # Assert: the second one goes beside the first, never over it.
    minute = filming_minute(harness, first)
    assert first_task["clip_relative_path"] == f"geral/{minute}-entrevista.mp4", "plain name"
    assert second_task["clip_relative_path"] == f"geral/{minute}-entrevista-v2.mp4", (
        "a different clip with the same name must get -v2"
    )


def test_a_reprocessed_general_video_gets_a_new_name_and_keeps_the_old_one_on_air(harness):
    # Arrange: an interview delivered to the studio.
    master = enroll_master(harness)
    studio = enroll_studio(harness)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title="Entrevista")
    first_task = render_and_push(harness, master, studio, job_id)

    # Act: "Salvar e reprocessar" with a new cut, rendered and delivered again.
    edit_review_ok(harness, job_id, "reprocess", cut_in_s=2.0)
    second_task = render_and_push(harness, master, studio, job_id, clip=SECOND_CLIP)

    # Assert: two names, each version archived and downloadable under its own.
    minute = filming_minute(harness, job_id)
    assert first_task["clip_relative_path"] == f"geral/{minute}-entrevista.mp4", "version 1"
    assert second_task["clip_relative_path"] == f"geral/{minute}-entrevista-v2.mp4", (
        "version 2 must not be written over version 1, which may be on air"
    )
    job = harness.job(job_id)
    assert [version["archive_relative_path"] for version in job["clip_versions"]] == [
        f"geral/{minute}-entrevista.mp4",
        f"geral/{minute}-entrevista-v2.mp4",
    ], "the master archives each version under its own name"
    assert job["clip"]["download_file_name"] == f"{minute}-entrevista-v2.mp4", (
        "the newest clip downloads under its own name, with no extra -v2"
    )


def test_a_claim_lost_before_delivery_gets_its_name_back(harness):
    # Arrange: an interview claimed by the master, whose lease is then lost
    # (it went offline before delivering).
    master = enroll_master(harness)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, job_id, title="Entrevista")
    _, first_task = claim_ok(harness, master, job_id, TaskKind.PROCESS)
    harness.clock.advance(46)  # past the 45 s lease
    expire_leases_once(harness.context)  # the sweeper ends the lease
    # The master comes back (its beat says what it can render and holds).
    harness.heartbeat(master, render_features=FEATURES_0_9_0, held_job_ids=[job_id])

    # Act: it is offered the render again.
    again = ask_next(harness, master, [TaskKind.PROCESS])

    # Assert: the same name: nothing was delivered under it.
    assert again is not None, "the render must be offered again"
    assert again["clip_relative_path"] == first_task["clip_relative_path"], (
        "a name that was never delivered is still this job's"
    )


def test_an_outbox_clip_is_filed_under_the_name_the_worker_was_given(harness):
    # Arrange: no studio online, and another interview of the same minute
    # and title was already claimed, so this one is promised "-v2".
    master = enroll_master(harness)
    other = job_in_review(harness, master)
    job_id = job_in_review(harness, master)
    make_general_ready(harness, other, title="Entrevista")
    make_general_ready(harness, job_id, title="Entrevista")
    claim_ok(harness, master, other, TaskKind.PROCESS)

    # Act: this one is rendered and uploaded to the outbox.
    task = render_to_outbox(harness, master, job_id)

    # Assert: the job's clip (what the studio will be told) has that name.
    minute = filming_minute(harness, job_id)
    assert task["clip_relative_path"] == f"geral/{minute}-entrevista-v2.mp4", "promised -v2"
    job = harness.job(job_id)
    assert job["clip"]["relative_path"] == task["clip_relative_path"], (
        "the outbox clip must be filed under the name handed out"
    )


def test_the_clips_page_lists_a_general_clip_by_its_title(harness):
    # Arrange: two delivered general clips (one of the Enduro, one of no
    # prova) and car 42's Enduro clip.
    master = enroll_master(harness)
    studio = enroll_studio(harness)
    interview = job_in_review(harness, master)
    make_general_ready(harness, interview, title=INTERVIEW_TITLE)
    render_and_push(harness, master, studio, interview)
    start = job_in_review(harness, master)
    make_general_ready(harness, start, title="Largada", prova="Enduro")
    render_and_push(harness, master, studio, start, clip=SECOND_CLIP)

    # Act: the whole manifest, and the manifest of the Enduro only.
    everything = harness.client.get("/manifest", auth=harness.reviewer_auth).json()["clips"]
    enduro = harness.client.get(
        "/manifest", params={"prova": "Enduro"}, auth=harness.reviewer_auth
    ).json()["clips"]

    # Assert: both general clips listed by title, no car; the filter keeps
    # only the one of the Enduro.
    by_job = {clip["job_id"]: clip for clip in everything}
    assert by_job[interview]["general_video"] is True, "the clip says it is general"
    assert by_job[interview]["general_title"] == INTERVIEW_TITLE, "listed by its title"
    assert (by_job[interview]["prova"], by_job[interview]["car_number"]) == (None, None), (
        "an interview of no prova has no prova and no car"
    )
    assert [clip["job_id"] for clip in enduro] == [start], "the Enduro filter keeps its clip"
