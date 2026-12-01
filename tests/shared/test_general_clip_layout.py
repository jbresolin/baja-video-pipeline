"""Where a general video's clip goes, and its playlist title (shared.layout, LIVESTACK-74).

What this module is for: a "vídeo geral" (an interview, several cars on the
track) has no car and no passagem, so the usual
"<prova>/<car>/<prova>-<car>-p<passagem>.mp4" name cannot be built. Such a
clip goes to "geral/<YYYYMMDD-HHMM>-<title slug>.mp4": when it was filmed
(São Paulo time) and its title.

What these tests prove:
* the name format, including a title with accents and a clip "Sem tarja"
  with no title at all ("sem-titulo");
* two different clips never get the same name: the second one filmed in the
  same minute with the same title gets "-v2", the next "-v3";
* a general clip's name is never shortened back to a "first version" name,
  and its archive and download names are its own name;
* the playlist title is the title, then the prova when there is one.

What they deliberately do not cover: which names the orchestrator counts as
taken (tests/orchestrator/test_general_video_clip_path.py) and the studio's
playlist file (tests/worker/test_general_video_studio.py).
"""

from datetime import UTC, datetime

import pytest

from shared.layout import (
    PlaylistEntry,
    archive_relative_path,
    clip_version_relative_path,
    general_clip_file_stem,
    general_clip_relative_path,
    general_playlist_title,
    is_general_clip_path,
    render_latest_playlist,
    unversioned_clip_relative_path,
)

# 17:05 UTC is 14:05 in São Paulo (UTC−3): the time people at the event read.
FILMED_AT = datetime(2026, 12, 1, 17, 5, 42, tzinfo=UTC)


@pytest.mark.parametrize(
    ("title", "expected_stem"),
    [
        # The everyday case: the title as words joined by dashes.
        ("Entrevista · Diretor de prova", "20261201-1405-entrevista-diretor-de-prova"),
        # Accents and capitals go, like a prova's folder name.
        ("Largada do Enduro — Visão Geral", "20261201-1405-largada-do-enduro-visao-geral"),
        # "Sem tarja" needs no title: the file still needs a name.
        (None, "20261201-1405-sem-titulo"),
        # A title of only symbols leaves nothing usable either.
        ("!!!", "20261201-1405-sem-titulo"),
    ],
    ids=["plain-title", "accents", "no-title", "only-symbols"],
)
def test_the_stem_is_the_filming_minute_in_sao_paulo_then_the_title(title, expected_stem):
    # Arrange: a clip filmed at 14:05 São Paulo time (FILMED_AT), with `title`.

    # Act: build the file name's stem.
    stem = general_clip_file_stem(FILMED_AT, title)

    # Assert: the date and minute come first, so the folder sorts by time.
    assert stem == expected_stem, f"the stem for {title!r} must be {expected_stem!r}"


def test_a_very_long_title_is_cut_so_windows_paths_stay_short():
    # Arrange: a 60-character title of long words.
    title = "Entrevista com a coordenação geral da competição nacional XX"

    # Act: build the stem.
    stem = general_clip_file_stem(FILMED_AT, title)

    # Assert: the title part is at most 60 characters and never ends in a dash.
    title_part = stem.removeprefix("20261201-1405-")
    assert len(title_part) <= 60, "the title part of the name must be cut at 60 characters"
    assert not title_part.endswith("-"), "a cut title must not end with a dash"


def test_the_first_clip_gets_the_plain_name_in_the_geral_folder():
    # Arrange: no other clip has any name yet.
    names_taken: set[str] = set()

    # Act: ask for the clip's name.
    path = general_clip_relative_path(FILMED_AT, "Entrevista · Diretor de prova", names_taken)

    # Assert: the plain name, in "geral/".
    assert path == "geral/20261201-1405-entrevista-diretor-de-prova.mp4", (
        "a general clip goes to geral/<YYYYMMDD-HHMM>-<title>.mp4"
    )


def test_a_second_clip_with_the_same_minute_and_title_gets_v2_then_v3():
    # Arrange: one interview already has the plain name.
    first = "geral/20261201-1405-entrevista.mp4"

    # Act: a second and then a third different clip ask for a name.
    second = general_clip_relative_path(FILMED_AT, "Entrevista", {first})
    third = general_clip_relative_path(FILMED_AT, "Entrevista", {first, second})

    # Assert: each one beside the others, never over them.
    assert second == "geral/20261201-1405-entrevista-v2.mp4", "the second clip must get -v2"
    assert third == "geral/20261201-1405-entrevista-v3.mp4", "the third clip must get -v3"


def test_a_free_name_between_taken_ones_is_used():
    # Arrange: the plain name and "-v3" are taken (say "-v2" was never delivered).
    taken = {"geral/20261201-1405-entrevista.mp4", "geral/20261201-1405-entrevista-v3.mp4"}

    # Act: ask for a name.
    path = general_clip_relative_path(FILMED_AT, "Entrevista", taken)

    # Assert: the first free one.
    assert path == "geral/20261201-1405-entrevista-v2.mp4", "the first free -vN must be used"


@pytest.mark.parametrize(
    ("path", "is_general"),
    [
        # The general folder with the file right in it.
        ("geral/20261201-1405-entrevista.mp4", True),
        # A prova really called "Geral" has the usual <car>/ folder inside: not general.
        ("geral/42/geral-042-p3.mp4", False),
        # A car's clip.
        ("enduro/42/enduro-042-p3.mp4", False),
    ],
    ids=["general", "prova-called-geral", "car-clip"],
)
def test_only_files_right_in_the_geral_folder_are_general_clips(path, is_general):
    # Act and assert: the folder decides.
    assert is_general_clip_path(path) is is_general, f"{path} general: {is_general}"


def test_a_general_name_is_never_shortened_to_a_first_version_name():
    # Arrange: a second clip's name ends in "-v2", like a reprocessed car clip.
    path = "geral/20261201-1405-volta-p3-v2.mp4"

    # Act: what the orchestrator stores for a clip version.
    stored = unversioned_clip_relative_path(path)

    # Assert: kept as it is: that name belongs to this clip, and "-v2"
    # here may mean "another video", not "version 2 of this one".
    assert stored == path, "a general clip keeps its own name"


def test_archive_and_version_names_of_a_general_clip_are_its_own_name():
    # Arrange: a general clip stored under "-v2" and rendered as version 2 of its job.
    path = "geral/20261201-1405-entrevista-v2.mp4"

    # Act: the master's archive path and the version's name.
    archived = archive_relative_path(path, 2)
    versioned = clip_version_relative_path(path, 2)

    # Assert: no extra "-v2": the name was chosen free already.
    assert archived == path, "the archive keeps a general clip under its own name"
    assert versioned == path, "a general clip version is called by its own name"
    # A car's clip still gets its version suffix, as before.
    assert clip_version_relative_path("enduro/42/enduro-042-p3.mp4", 2) == (
        "enduro/42/enduro-042-p3-v2.mp4"
    ), "a car clip's version 2 is still -v2"


@pytest.mark.parametrize(
    ("title", "prova", "expected"),
    [
        # Title and prova, as the brief's example.
        ("Entrevista · Diretor de prova", "Enduro", "Entrevista · Diretor de prova — Enduro"),
        # An interview that belongs to no prova: the title alone.
        ("Entrevista · Diretor de prova", None, "Entrevista · Diretor de prova"),
        # "Sem tarja" and no title: still a readable line in OBS.
        (None, "Enduro", "Vídeo geral — Enduro"),
        (None, None, "Vídeo geral"),
    ],
    ids=["title-and-prova", "title-only", "no-title-with-prova", "nothing"],
)
def test_the_playlist_title_is_the_title_then_the_prova(title, prova, expected):
    # Act: build the title line.
    line = general_playlist_title(title, prova)

    # Assert: what OBS lists.
    assert line == expected, f"the playlist title must read {expected!r}"


def test_latest_m3u_lists_a_general_clip_by_its_title_next_to_car_clips():
    # Arrange: a general clip on top of a car's clip.
    entries = [
        PlaylistEntry(
            "geral/20261201-1405-entrevista.mp4",
            "Enduro",
            None,
            None,
            title="Entrevista — Enduro",
            job_id="job-general",
        ),
        PlaylistEntry("enduro/42/enduro-042-p3.mp4", "Enduro", 42, 3, "Baja Exemplo"),
    ]

    # Act: write the playlist text.
    text = render_latest_playlist(entries)

    # Assert: the general clip by its title, the car clip as before.
    assert text.splitlines() == [
        "#EXTM3U",
        "#EXTINF:-1,Entrevista — Enduro",
        "geral/20261201-1405-entrevista.mp4",
        "#EXTINF:-1,Enduro - carro 42 Baja Exemplo - passagem 3",
        "enduro/42/enduro-042-p3.mp4",
    ], "latest.m3u must list the general clip by its title and the car clip as before"
