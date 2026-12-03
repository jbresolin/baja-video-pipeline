"""The event's results tables and a table's columns, for the Settings form (LIVESTACK-77).

What this module is for: the pass-results form offers "Tabela de
resultados" as a list of the event's tables, and every column picker the
chosen table's real columns. Two admin routes give them:

    GET /admin/pass-results/tables              evento.php's `resultados`
    GET /admin/pass-results/tables/{resultado}  one table's columns (header, kind)

What these tests prove: the list comes from the results API with each
table's short id, name and provas; it is asked at most once a minute and
a failure keeps the last good list (with the failure said); a table's
columns come from fetching it the way "Testar" does, stored like any
fetched table; no event, an unknown table, a bad id and a reviewer each
get the answer they should.

What they do not cover: how the form shows them
(tests/review_ui/test_results_configurator_page.py).
"""

from orchestrator.clients.results_api import ResultsApiClient
from tests.orchestrator.configurator_data import set_up_event_with_four_tables

TABLES = "/admin/pass-results/tables"
EVENT_PATH = "/resultados/evento.php"
TABLE_PATH = "/resultados/resultado.php"


def get_as_admin(harness, path: str) -> dict:
    response = harness.client.get(path, auth=harness.admin_auth)
    assert response.status_code == 200, response.text
    return response.json()


def requests_to(harness, path: str) -> int:
    """How many requests the fake results API received at `path`."""
    return sum(1 for asked, _ in harness.results_api.requests if asked == path)


# --- The list of tables ---


def test_the_events_tables_are_listed_with_their_short_id_name_and_provas(harness):
    # Arrange: event 26BR whose results API lists four tables.
    set_up_event_with_four_tables(harness)

    # Act: ask for the list.
    answer = get_as_admin(harness, TABLES)

    # Assert: the four tables in the API's order, each with the id the
    # configuration's "resultado" holds ("MAN"), its name and its provas.
    assert answer["event_id"] == "26BR", "the Settings' event"
    assert answer["error"] is None, "the API answered"
    assert [table["short_id"] for table in answer["tables"]] == ["MAN", "ACE", "VEL", "SUS"]
    assert answer["tables"][3] == {
        "resultado_id": "26BR_SUS",
        "short_id": "SUS",
        "name": "Suspensão",
        "provas": ["ST1", "ST2", "ST3", "PRS"],
    }, "Suspensão's table is shared by its three obstacle provas (and PRS)"


def test_without_an_event_nothing_is_listed_and_the_api_is_not_asked(harness):
    # Arrange: no event set on Settings.
    asked_before = requests_to(harness, EVENT_PATH)

    # Act: ask for the list.
    answer = get_as_admin(harness, TABLES)

    # Assert: empty, no error, and no request to the API.
    assert answer == {"event_id": None, "tables": [], "error": None, "error_code": None}
    assert requests_to(harness, EVENT_PATH) == asked_before, "nothing to ask without an event"


def test_the_list_is_asked_of_the_api_at_most_once_a_minute(harness):
    # Arrange: the event set (its sync asked evento.php already) and the list asked once.
    set_up_event_with_four_tables(harness)
    get_as_admin(harness, TABLES)
    asked_once = requests_to(harness, EVENT_PATH)

    # Act: ask again 59 s later, then 61 s after the first answer.
    harness.clock.advance(59)
    get_as_admin(harness, TABLES)
    asked_within_the_minute = requests_to(harness, EVENT_PATH)
    harness.clock.advance(2)
    get_as_admin(harness, TABLES)

    # Assert: the second answer came from memory, the third from the API.
    assert asked_within_the_minute == asked_once, "within a minute the last list is reused"
    assert requests_to(harness, EVENT_PATH) == asked_once + 1, "after a minute it is asked again"


def test_a_failure_keeps_the_last_good_list_and_says_why(harness):
    # Arrange: the list read once, then the API goes down for over a minute.
    set_up_event_with_four_tables(harness)
    get_as_admin(harness, TABLES)
    harness.results_api.unreachable = True
    harness.clock.advance(61)

    # Act: ask again.
    answer = get_as_admin(harness, TABLES)

    # Assert: the four tables still, with the failure beside them.
    assert len(answer["tables"]) == 4, "a failure never takes the last good list away"
    assert answer["error_code"] == "unreachable", "the failure is said (English, shown as such)"


def test_a_failure_without_a_good_list_gives_an_empty_list_and_the_error(harness):
    # Arrange: the event set, then the API down before the list was ever read.
    set_up_event_with_four_tables(harness)
    harness.results_api.unreachable = True

    # Act: ask for the list.
    answer = get_as_admin(harness, TABLES)

    # Assert: nothing to offer (the form falls back to a text field), and why.
    assert answer["tables"] == [], "no list was ever read"
    assert answer["error_code"] == "unreachable", "the form says the API is unreachable"


def test_the_client_skips_entries_that_are_not_results_tables(monkeypatch):
    # Arrange: an evento.php answer with one good table and three odd entries.
    body = {
        "resultados": [
            {"id": "26BR_MAN", "name": "Manobrabilidade ", "provas": ["MAN"]},
            {"id": "MAN", "name": "no event prefix"},
            {"name": "no id at all"},
            "not an object",
        ]
    }
    # The client's one call to the API answers that body.
    client = ResultsApiClient(http_client=None)
    monkeypatch.setattr(client, "_get", lambda base_url, script, event_id: body)

    # Act: read the tables.
    tables = client.event_results_tables("http://results.test", "26BR")

    # Assert: the one real table, its name cleaned of the trailing space.
    assert [(table.resultado_id, table.name, table.provas) for table in tables] == [
        ("26BR_MAN", "Manobrabilidade", ("MAN",))
    ], "only entries with a resultado id are tables"


# --- One table's columns ---


def test_a_tables_columns_come_with_their_kind(harness):
    # Arrange: event 26BR with Manobrabilidade's real table served.
    set_up_event_with_four_tables(harness)

    # Act: ask for table "MAN"'s columns.
    answer = get_as_admin(harness, f"{TABLES}/MAN")

    # Assert: the real columns in order, each with the API's kind.
    assert answer["resultado_id"] == "26BR_MAN", "the event's table"
    assert answer["name"] == "Manobrabilidade", "its name on the results site"
    assert [(column["header"], column["kind"]) for column in answer["columns"]] == [
        ("Pos", "position"),
        ("#", "team_number"),
        ("Equipe", "team"),
        ("Tempo", "list"),
        ("Tempo Corrigido", "list"),
        ("Pontos", "formula"),
    ], "the columns a column picker offers"
    assert answer["problem"] is None, "the table was fetched"


def test_the_columns_fetch_is_stored_like_testar_and_reused_for_five_seconds(harness):
    # Arrange: event 26BR; the table "VEL" asked once.
    set_up_event_with_four_tables(harness)
    get_as_admin(harness, f"{TABLES}/VEL")
    fetched_once = requests_to(harness, TABLE_PATH)

    # Act: ask again 4 s later.
    harness.clock.advance(4)
    answer = get_as_admin(harness, f"{TABLES}/VEL")

    # Assert: no new fetch, the stored answer's columns, and its fetch status.
    assert requests_to(harness, TABLE_PATH) == fetched_once, "an answer from the last 5 s is reused"
    assert [column["header"] for column in answer["columns"]][-2:] == ["Velocidade", "Pontos"]
    assert answer["fetch"]["last_attempt_ok"] is True, "the fetch is recorded like any other"


def test_an_unknown_table_says_it_was_not_fetched_and_why(harness):
    # Arrange: event 26BR, which has no table "XYZ".
    set_up_event_with_four_tables(harness)

    # Act: ask for its columns.
    answer = get_as_admin(harness, f"{TABLES}/XYZ")

    # Assert: no columns, "not fetched", and the API's 404 in the fetch status.
    assert answer["columns"] == [], "nothing to offer"
    assert answer["problem"] == "not_fetched", "the table has no answer"
    assert "not found" in answer["fetch"]["last_error"], "the API's own reason"


def test_without_an_event_the_columns_answer_says_so(harness):
    # Arrange: no event set.

    # Act: ask for table "MAN"'s columns.
    answer = get_as_admin(harness, f"{TABLES}/MAN")

    # Assert: the "no event" problem and no table id.
    assert (answer["problem"], answer["resultado_id"]) == ("no_event", None)


def test_a_table_id_that_cannot_be_one_is_refused(harness):
    # Arrange: event 26BR.
    set_up_event_with_four_tables(harness)

    # Act: ask for "MANO" (4 letters) and "M-N" (a dash).
    long_id = harness.client.get(f"{TABLES}/MANO", auth=harness.admin_auth)
    dashed = harness.client.get(f"{TABLES}/M-N", auth=harness.admin_auth)

    # Assert: both refused as a bad request (400 validation_error), before any fetch.
    assert (long_id.status_code, dashed.status_code) == (400, 400), "1 to 3 letters or digits"
    assert long_id.json()["error"]["code"] == "validation_error", "the API's error shape"


def test_a_reviewer_cannot_list_tables_or_columns(harness):
    # Arrange: event 26BR, and a reviewer's session.
    set_up_event_with_four_tables(harness)

    # Act: the reviewer asks for both.
    listing = harness.client.get(TABLES, auth=harness.reviewer_auth)
    columns = harness.client.get(f"{TABLES}/MAN", auth=harness.reviewer_auth)

    # Assert: forbidden, like every admin route.
    assert (listing.status_code, columns.status_code) == (403, 403), "admins only"
