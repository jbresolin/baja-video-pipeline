"""The studio takes a discarded video's clip out of its folder (LIVESTACK-90, design §51).

What this is for: a reviewer discarded a video whose clip was already in
the studio. The orchestrator tells the studio which clip: the names it
was delivered under and the SHA-256 of each version (the "fingerprint" of
a file's content: two files have the same hash only when they are the
same bytes). `StudioLibrary.withdraw_clip` does the work on the disk.

What these tests prove:

* the clip leaves latest.m3u and its file is deleted, and nothing else is
  touched;
* **the safety rule**: a file is deleted only when its content is the
  discarded clip's. When the same name now holds another video's clip
  (the reviewer discarded the wrong video and gave its passagem to the
  right one), that clip and its playlist line stay;
* a file that is on air (held open) leaves the playlist at once, is not
  deleted, and is deleted on a later try;
* "-v2" versions go too, including one the orchestrator did not name;
* a general video in "geral/" is withdrawn by its content too;
* odd cases do no harm: nothing there, a file that cannot be read, an
  unsafe path, no hash at all.

What they do not cover: how the request reaches the studio and how it
confirms (test_studio_withdrawal_heartbeat.py), and the orchestrator's
side (tests/orchestrator/test_clip_withdrawal.py).
"""

from shared.hashing import sha256_of_bytes
from tests.worker.studio_withdrawal_helpers import (
    CAR_7_CLIP,
    CAR_7_PATH,
    CAR_42_PATH,
    CAR_42_V2_PATH,
    DISCARDED_CLIP,
    DISCARDED_CLIP_V2,
    INTERVIEW_CLIP,
    INTERVIEW_PATH,
    RIGHT_VIDEO_CLIP,
    FilesOnAir,
    UnreadableFiles,
    car_job,
    deliver,
    general_job,
    playlist_paths,
    studio_folder,
)

DISCARDED_HASH = sha256_of_bytes(DISCARDED_CLIP)
DISCARDED_V2_HASH = sha256_of_bytes(DISCARDED_CLIP_V2)


def test_the_clip_leaves_the_playlist_and_its_file_is_deleted(tmp_path):
    # Arrange: the studio has car 7's clip and car 42's; car 42's video
    # was then discarded.
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    car_7_file = deliver(library, CAR_7_PATH, CAR_7_CLIP, car_job("job-car-7", 7, 1))
    car_42_file = deliver(library, CAR_42_PATH, DISCARDED_CLIP, car_job("job-car-42", 42, 3))

    # Act: withdraw car 42's clip, by its name and its hash.
    outcome = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: car 42's clip is gone from the playlist and the disk; car 7's
    # is untouched; and the studio may report it is done.
    assert playlist_paths(library) == [CAR_7_PATH], "only the discarded clip leaves the playlist"
    assert not car_42_file.exists(), "the discarded clip's file must be deleted"
    assert car_7_file.exists(), "another car's clip must not be touched"
    assert outcome.deleted == [CAR_42_PATH], "the outcome must name the deleted file"
    assert outcome.is_finished, "nothing is left, so the studio may confirm"


def test_a_path_that_now_holds_another_videos_clip_is_left_alone(tmp_path):
    # Arrange: the story the safety rule exists for. The wrong video was
    # delivered as car 42's passagem 3. The reviewer discarded it and gave
    # passagem 3 to the right video, which was delivered to the SAME name,
    # replacing the file. Only now does the studio hear about the discard.
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    deliver(library, CAR_42_PATH, DISCARDED_CLIP, car_job("job-wrong-video", 42, 3))
    right_file = deliver(library, CAR_42_PATH, RIGHT_VIDEO_CLIP, car_job("job-right-video", 42, 3))

    # Act: withdraw the discarded clip: same name, but the old content's hash.
    outcome = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: the file there is the right video's, so it stays, and so
    # does its line in the playlist. The discarded clip is nowhere, so the
    # studio may confirm.
    assert right_file.read_bytes() == RIGHT_VIDEO_CLIP, "the right video's clip must not be deleted"
    assert playlist_paths(library) == [CAR_42_PATH], "the right video must stay in the playlist"
    assert outcome.deleted == [], "nothing may be deleted when the content is another video's"
    assert outcome.left_alone == [CAR_42_PATH], "the outcome must say the file was left alone"
    assert outcome.is_finished, "the discarded clip is not in the folder: done"


def test_a_clip_on_air_leaves_the_playlist_now_and_is_deleted_later(tmp_path):
    # Arrange: car 42's clip is playing: the playout program holds the
    # file open, so Windows will not let it be deleted.
    files = FilesOnAir()
    library = studio_folder(tmp_path / "BajaClips", files)
    car_42_file = deliver(library, CAR_42_PATH, DISCARDED_CLIP, car_job("job-car-42", 42, 3))
    files.open_files.add(car_42_file)

    # Act: the first try, while it is on air.
    first_try = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: it left the playlist at once (it will not be picked again),
    # but the file is still there and the studio must not confirm yet.
    assert playlist_paths(library) == [], "a clip on air must leave the playlist at once"
    assert car_42_file.exists(), "a file held open cannot be deleted yet"
    assert first_try.still_waiting == [CAR_42_PATH], "the outcome must say what is still waiting"
    assert not first_try.is_finished, "the studio must not confirm while the file is there"

    # Act again: the clip finished playing; the next heartbeat tries again.
    files.open_files.clear()
    second_try = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: now it is deleted, and the studio may confirm.
    assert not car_42_file.exists(), "the file must be deleted once nothing holds it"
    assert second_try.deleted == [CAR_42_PATH]
    assert second_try.is_finished, "after the deletion the studio may confirm"


def test_every_version_of_the_clip_is_withdrawn(tmp_path):
    # Arrange: car 42's video was delivered, reprocessed and delivered
    # again as "-v2" while the first was on air, so both files are there.
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    job = car_job("job-car-42", 42, 3)
    first_file = deliver(library, CAR_42_PATH, DISCARDED_CLIP, job)
    second_file = deliver(library, CAR_42_V2_PATH, DISCARDED_CLIP_V2, job)
    first_file.write_bytes(DISCARDED_CLIP)  # still there: it was on air when v2 arrived

    # Act: withdraw both names with both hashes.
    outcome = library.withdraw_clip(
        [CAR_42_PATH, CAR_42_V2_PATH], [DISCARDED_HASH, DISCARDED_V2_HASH]
    )

    # Assert: both files are gone and the playlist is empty.
    assert not first_file.exists() and not second_file.exists(), "both versions must be deleted"
    assert playlist_paths(library) == [], "no version may stay in the playlist"
    assert outcome.deleted == [CAR_42_PATH, CAR_42_V2_PATH]


def test_a_version_stored_under_a_name_the_orchestrator_did_not_list_is_found(tmp_path):
    # Arrange: when a clip's name is locked, the studio stores the new
    # clip beside it under the next free "-v2" name, which the
    # orchestrator may not know. Here the discarded clip sits at "-v2".
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    stored_beside = deliver(library, CAR_42_V2_PATH, DISCARDED_CLIP, car_job("job-car-42", 42, 3))

    # Act: the orchestrator lists only the first name.
    outcome = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: the studio also looked at the "-v2" beside it and found the clip.
    assert not stored_beside.exists(), "the clip must be found under its -v2 name"
    assert outcome.deleted == [CAR_42_V2_PATH]


def test_a_general_video_is_withdrawn_by_its_content(tmp_path):
    # Arrange: two general videos in "geral/": the interview (discarded)
    # and another one filmed in the same minute with the same title, which
    # the orchestrator named "-v2". It belongs to another job.
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    other_path = INTERVIEW_PATH.replace(".mp4", "-v2.mp4")
    interview_file = deliver(
        library, INTERVIEW_PATH, INTERVIEW_CLIP, general_job("job-interview", "Entrevista")
    )
    other_file = deliver(
        library, other_path, b"another interview " * 100, general_job("job-other", "Entrevista")
    )

    # Act: withdraw the discarded interview.
    outcome = library.withdraw_clip([INTERVIEW_PATH], [sha256_of_bytes(INTERVIEW_CLIP)])

    # Assert: the interview is gone; the other general video, although its
    # name looks like a version of it, has other content and stays.
    assert not interview_file.exists(), "the discarded general video must be deleted"
    assert other_file.exists(), "another job's general video must not be deleted"
    assert playlist_paths(library) == [other_path], "only the discarded one leaves the playlist"
    assert outcome.deleted == [INTERVIEW_PATH]
    assert outcome.left_alone == [other_path]


def test_a_clip_that_never_arrived_is_simply_done(tmp_path):
    # Arrange: the studio never received car 42's clip (it was discarded
    # while still in the outbox). Car 7's clip is there.
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    deliver(library, CAR_7_PATH, CAR_7_CLIP, car_job("job-car-7", 7, 1))

    # Act: withdraw car 42's clip anyway.
    outcome = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: nothing to do, nothing touched, and the studio may confirm.
    assert outcome.deleted == [] and outcome.is_finished, "nothing there means done"
    assert playlist_paths(library) == [CAR_7_PATH], "the playlist must be untouched"


def test_a_file_that_cannot_be_read_is_kept_and_tried_again(tmp_path):
    # Arrange: car 42's file is held so tightly that it cannot even be
    # read, so the studio cannot tell whose clip it is.
    hashing = UnreadableFiles()
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir(), hashing)
    car_42_file = deliver(library, CAR_42_PATH, DISCARDED_CLIP, car_job("job-car-42", 42, 3))
    hashing.unreadable.add(car_42_file)

    # Act: try to withdraw it.
    outcome = library.withdraw_clip([CAR_42_PATH], [DISCARDED_HASH])

    # Assert: unknown content is never deleted and never unlisted; it is
    # tried again later.
    assert car_42_file.exists(), "a file of unknown content must not be deleted"
    assert playlist_paths(library) == [CAR_42_PATH], "nor taken out of the playlist"
    assert outcome.still_waiting == [CAR_42_PATH] and not outcome.is_finished


def test_a_path_outside_the_clip_folder_is_ignored(tmp_path):
    # Arrange: a file outside the clip folder whose content is the
    # discarded clip's, and a (never expected) request naming a path that
    # climbs out of the folder to it.
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    outside = tmp_path / "elsewhere.mp4"
    outside.write_bytes(DISCARDED_CLIP)

    # Act: withdraw with that unsafe path.
    outcome = library.withdraw_clip(["../elsewhere.mp4"], [DISCARDED_HASH])

    # Assert: the studio did not even look there.
    assert outside.exists(), "nothing outside the clip folder may ever be deleted"
    assert outcome.deleted == [] and outcome.is_finished


def test_without_a_hash_nothing_is_deleted(tmp_path):
    # Arrange: the orchestrator listed the name but no hash (the clip's
    # bytes are also another, kept video's clip: see the orchestrator tests).
    library = studio_folder(tmp_path / "BajaClips", FilesOnAir())
    car_42_file = deliver(library, CAR_42_PATH, DISCARDED_CLIP, car_job("job-car-42", 42, 3))

    # Act: withdraw by name alone.
    outcome = library.withdraw_clip([CAR_42_PATH], [])

    # Assert: a name is never enough to delete a file.
    assert car_42_file.exists(), "a path alone must never get a file deleted"
    assert playlist_paths(library) == [CAR_42_PATH]
    assert outcome.left_alone == [CAR_42_PATH]
