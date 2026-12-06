"""Deterministic layer: stations, moments, centre of gravity, envelope.

Every model answer here is mocked, so what is under test is the arithmetic the
contract does after the answer arrives: which stations survive the filter, how the
masses and moments add up, how the division that produces the centre of gravity
behaves, and which problems the envelope reports.
"""

import json

import pytest


NARROW_EMPTY_G = 42_000_000
NARROW_EMPTY_MOMENT = 42_000_000 * 9_000


@pytest.fixture()
def sheet(direct_deploy):
    return direct_deploy("contracts/load_sheet.py")


def mock_items(direct_vm, items):
    direct_vm.clear_mocks()
    direct_vm.mock_llm(r"LOAD_SHEET", json.dumps({"i": items}))


def file_flight(sheet, flight_id="flt-1", aircraft_type="NARROW"):
    return json.loads(
        sheet.file_load(flight_id, aircraft_type, "load as described in the instruction")
    )


def amend(sheet, flight_id="flt-1"):
    return json.loads(sheet.amend_load(flight_id, "load as described in the instruction"))


# ---------------------------------------------------------------------------
# the tables, readable without any sheet
# ---------------------------------------------------------------------------


def test_the_station_table_is_readable_without_a_flight(sheet):
    payload = json.loads(sheet.get_station_table())
    rows = {row["station"]: row for row in payload["stations"]}
    assert rows["FWD_HOLD"]["arm_mm"] == 4_200
    assert rows["AFT_HOLD"]["arm_mm"] == 13_800
    assert rows["FUEL"]["counts_towards_zero_fuel"] is False
    assert rows["CABIN_FWD"]["counts_towards_zero_fuel"] is True
    assert len(rows) == 5


def test_the_type_view_carries_the_envelope_and_the_empty_moment(sheet):
    payload = json.loads(sheet.get_aircraft_type("narrow"))
    assert payload["empty_g"] == NARROW_EMPTY_G
    assert payload["empty_moment_gmm"] == NARROW_EMPTY_MOMENT
    assert payload["max_takeoff_g"] == 50_000_000
    assert payload["max_zero_fuel_g"] == 47_000_000
    assert payload["cog_min_mm"] == 8_800
    assert payload["cog_max_mm"] == 9_200


# ---------------------------------------------------------------------------
# the arithmetic
# ---------------------------------------------------------------------------


def test_a_load_is_summed_into_mass_moment_and_centre_of_gravity(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "FUEL", "g": 2_000_000}])
    record = file_flight(sheet)

    assert record["mass_g"] == 44_800_000
    assert record["moment_gmm"] == 399_360_000_000
    assert record["cog_mm"] == 8_914
    assert record["cog_remainder_gmm"] == 12_800_000
    assert record["sheet"] == "IN_ENVELOPE"
    assert record["problems"] == []
    assert record["mass_margin_g"] == 5_200_000
    assert record["cog_margin_forward_mm"] == 114
    assert record["cog_margin_aft_mm"] == 286


def test_fuel_is_carried_but_kept_out_of_the_zero_fuel_mass(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "FUEL", "g": 2_000_000}])
    record = file_flight(sheet)

    assert record["mass_g"] == 44_800_000
    assert record["zero_fuel_g"] == 42_800_000
    assert record["zero_fuel_margin_g"] == 4_200_000


def test_each_row_carries_its_own_moment_and_station_margin(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 600_000}])
    record = file_flight(sheet)

    row = record["rows"][0]
    assert row["station"] == "AFT_HOLD"
    assert row["moment_gmm"] == 600_000 * 13_800
    assert row["station_margin_g"] == 1_200_000
    assert record["cog_mm"] == 9_067


def test_the_wide_type_uses_its_own_geometry(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "CABIN_FWD", "g": 1_000_000}])
    record = file_flight(sheet, "flt-wide", "WIDE")

    assert record["mass_g"] == 119_000_000
    assert record["cog_mm"] == 23_852
    assert record["sheet"] == "IN_ENVELOPE"


# ---------------------------------------------------------------------------
# the four problems the envelope can report
# ---------------------------------------------------------------------------


def test_an_overloaded_station_is_reported_with_the_exact_overrun(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    record = file_flight(sheet)

    problems = {p["problem"]: p for p in record["problems"]}
    assert problems["STATION_OVERLOAD"]["station"] == "AFT_HOLD"
    assert problems["STATION_OVERLOAD"]["over_g"] == 1_200_000
    assert problems["COG_AFT_OF_BAND"]["over_mm"] == 120
    assert record["sheet"] == "OUT_OF_ENVELOPE"


def test_a_forward_load_is_reported_against_the_band(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 1_200_000}, {"s": "CABIN_FWD", "g": 2_000_000}])
    record = file_flight(sheet)

    problems = {p["problem"]: p for p in record["problems"]}
    assert record["cog_mm"] == 8_761
    assert problems["COG_FORWARD_OF_BAND"]["over_mm"] == 39
    assert record["cog_margin_forward_mm"] == -39


def test_a_full_load_breaks_both_mass_limits(sheet, direct_vm):
    mock_items(
        direct_vm,
        [
            {"s": "FWD_HOLD", "g": 1_200_000},
            {"s": "AFT_HOLD", "g": 1_800_000},
            {"s": "CABIN_FWD", "g": 2_000_000},
            {"s": "CABIN_AFT", "g": 2_000_000},
            {"s": "FUEL", "g": 3_600_000},
        ],
    )
    record = file_flight(sheet)

    problems = {p["problem"]: p for p in record["problems"]}
    assert record["mass_g"] == 52_600_000
    assert record["zero_fuel_g"] == 49_000_000
    assert problems["OVER_MAX_TAKEOFF"]["over_g"] == 2_600_000
    assert problems["OVER_MAX_ZERO_FUEL"]["over_g"] == 2_000_000
    assert record["mass_margin_g"] == -2_600_000


def test_a_heavy_but_legal_load_stays_inside(sheet, direct_vm):
    mock_items(
        direct_vm,
        [
            {"s": "AFT_HOLD", "g": 1_500_000},
            {"s": "CABIN_AFT", "g": 500_000},
            {"s": "FUEL", "g": 1_500_000},
        ],
    )
    record = file_flight(sheet)
    assert record["problems"] == []
    assert record["sheet"] == "IN_ENVELOPE"


# ---------------------------------------------------------------------------
# the answer space belongs to the code
# ---------------------------------------------------------------------------


def test_an_unknown_station_resolves_to_nothing(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "WING_ROOT", "g": 500_000}])
    with pytest.raises(Exception, match="no usable load"):
        file_flight(sheet)

    with pytest.raises(Exception, match="not found"):
        sheet.get_load("flt-1")


def test_an_unknown_station_during_an_amendment_leaves_the_sheet_alone(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "TAIL", "g": 500_000}])
    with pytest.raises(Exception, match="no usable load"):
        amend(sheet)

    record = json.loads(sheet.get_load("flt-1"))
    assert record["revision_count"] == 1
    assert record["mass_g"] == 42_800_000


def test_a_mass_above_the_item_cap_is_dropped(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 700_000}, {"s": "AFT_HOLD", "g": 7_000_000}])
    record = file_flight(sheet)
    assert record["mass_g"] == 42_700_000
    assert [row["station"] for row in record["rows"]] == ["FWD_HOLD"]


def test_bad_masses_are_dropped_not_counted(sheet, direct_vm):
    mock_items(
        direct_vm,
        [
            {"s": "FWD_HOLD", "g": 500_000},
            {"s": "AFT_HOLD", "g": 0},
            {"s": "CABIN_FWD", "g": -400},
            {"s": "CABIN_AFT", "g": "abc"},
        ],
    )
    record = file_flight(sheet)
    assert record["mass_g"] == 42_500_000
    assert [row["station"] for row in record["rows"]] == ["FWD_HOLD"]


def test_the_same_station_twice_is_merged(sheet, direct_vm):
    mock_items(
        direct_vm,
        [{"s": "fwd_hold", "g": 500_000}, {"s": "FWD_HOLD", "g": 300_000}],
    )
    record = file_flight(sheet)
    assert record["mass_g"] == 42_800_000
    assert len(record["rows"]) == 1
    assert record["rows"][0]["grams"] == 800_000


# ---------------------------------------------------------------------------
# amendments and sealing
# ---------------------------------------------------------------------------


def test_an_amendment_adds_mass_and_recomputes_the_whole_sheet(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 500_000}])
    first = file_flight(sheet)
    assert first["mass_g"] == 42_500_000
    assert first["cog_mm"] == 8_943

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 300_000}, {"s": "FUEL", "g": 1_000_000}])
    second = amend(sheet)

    assert second["revision_count"] == 2
    assert second["items"] == [
        {"station": "FUEL", "grams": 1_000_000},
        {"station": "FWD_HOLD", "grams": 800_000},
    ]
    assert second["mass_g"] == 43_800_000
    assert second["cog_mm"] == 8_912
    assert len(second["revisions"]) == 2
    assert second["revisions"][1]["mass_added_g"] == 1_300_000


def test_the_revision_limit_is_enforced(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 100_000}])
    file_flight(sheet)
    for _ in range(3):
        mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 100_000}])
        amend(sheet)

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 100_000}])
    with pytest.raises(Exception, match="revision limit"):
        amend(sheet)


def test_only_the_filer_can_amend_or_seal(sheet, direct_vm, direct_alice):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 500_000}])
    file_flight(sheet)

    direct_vm.sender = direct_alice
    with pytest.raises(Exception, match="only the filer"):
        amend(sheet)
    with pytest.raises(Exception, match="only the filer"):
        sheet.seal_load("flt-1")


def test_sealing_freezes_the_sheet(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 500_000}])
    file_flight(sheet)

    sealed = json.loads(sheet.seal_load("flt-1"))
    assert sealed["status"] == "SEALED"
    assert sealed["sealed_at_mass_g"] == 42_500_000
    assert sealed["sealed_at_cog_mm"] == 8_943
    assert sealed["sealed_with_problems"] == 0

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 100_000}])
    with pytest.raises(Exception, match="sealed"):
        amend(sheet)


def test_sealing_twice_is_rejected(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 500_000}])
    file_flight(sheet)
    sheet.seal_load("flt-1")
    with pytest.raises(Exception, match="sealed"):
        sheet.seal_load("flt-1")


def test_sealing_records_the_problems_that_were_open(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    file_flight(sheet)
    sealed = json.loads(sheet.seal_load("flt-1"))
    assert sealed["sealed_with_problems"] == 2


# ---------------------------------------------------------------------------
# filing guards and totals
# ---------------------------------------------------------------------------


def test_an_unknown_aircraft_type_is_rejected(sheet):
    with pytest.raises(Exception, match="unknown aircraft_type"):
        sheet.file_load("flt-1", "SUPERSONIC", "load as described in the instruction")


def test_a_reused_flight_id_is_rejected(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 500_000}])
    file_flight(sheet)
    with pytest.raises(Exception, match="already filed"):
        file_flight(sheet)


def test_a_short_instruction_is_rejected(sheet):
    with pytest.raises(Exception, match="8-600"):
        sheet.file_load("flt-1", "NARROW", "load")


def test_an_instruction_with_too_many_words_is_rejected(sheet):
    with pytest.raises(Exception, match="too many words"):
        sheet.file_load("flt-1", "NARROW", "word " * 90)


def test_totals_add_up_across_flights(sheet, direct_vm):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 500_000}])
    file_flight(sheet, "flt-1")
    sheet.seal_load("flt-1")

    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    file_flight(sheet, "flt-2")

    totals = json.loads(sheet.get_totals())
    assert totals["flights"] == 2
    assert totals["sealed"] == 1
    assert totals["open"] == 1
    assert totals["in_envelope"] == 1
    assert totals["out_of_envelope"] == 1
    assert totals["revisions"] == 2
