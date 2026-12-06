"""Consensus layer: the model says where the load sits, the network agrees on the sheet.

Agreement is defined on the computed sheet. A validator refuses a station outside
its own table, a mass that is not a whole positive number of grams, a duplicated
station, or a mismatch on the flight, the revision number or the previous items. It
re-reads the instruction itself, recomputes the whole sheet and compares mass,
moment, zero-fuel mass, centre of gravity, remainder, problems and envelope.

Two readings that name the same load in a different order are interchangeable. A
reading that moves a tonne from one station to another is refused even when the
total mass is identical, because the moment and therefore the centre of gravity
moves with it.
"""

import json

import pytest


INSTRUCTION = "the forward hold takes the pallets and the tanks are already filled"


@pytest.fixture()
def sheet(direct_deploy):
    return direct_deploy("contracts/load_sheet.py")


def mock_items(direct_vm, items):
    direct_vm.clear_mocks()
    direct_vm.mock_llm(r"LOAD_SHEET", json.dumps({"i": items}))


def file_flight(sheet, flight_id="flt-1", aircraft_type="NARROW"):
    return json.loads(sheet.file_load(flight_id, aircraft_type, INSTRUCTION))


def amend(sheet, flight_id="flt-1"):
    return json.loads(sheet.amend_load(flight_id, INSTRUCTION))


def payload(items, flight="flt-1", revision=1, prior_items=None):
    return json.dumps(
        {
            "flight": flight,
            "revision": revision,
            "prior_items": [] if prior_items is None else prior_items,
            "items": items,
        }
    )


# ---------------------------------------------------------------------------
# agreement
# ---------------------------------------------------------------------------


def test_validator_agrees_on_the_same_reading(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "FUEL", "g": 2_000_000}])
    record = file_flight(sheet)
    assert record["mass_g"] == 44_800_000

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "FUEL", "g": 2_000_000}])
    assert direct_vm.run_validator() is True


def test_validator_agrees_when_the_sheet_is_out_of_envelope(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    record = file_flight(sheet)
    assert record["sheet"] == "OUT_OF_ENVELOPE"

    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    assert direct_vm.run_validator() is True


def test_validator_agrees_when_the_same_load_is_named_in_another_order(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FUEL", "g": 2_000_000}, {"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "FUEL", "g": 2_000_000}])
    reversed_payload = payload(
        [{"station": "FUEL", "grams": 2_000_000}, {"station": "FWD_HOLD", "grams": 800_000}]
    )
    assert direct_vm.run_validator(leader_result=reversed_payload) is True


def test_validator_agrees_on_an_amendment(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "CABIN_AFT", "g": 400_000}])
    record = amend(sheet)
    assert record["mass_g"] == 43_200_000

    mock_items(direct_vm, [{"s": "CABIN_AFT", "g": 400_000}])
    assert direct_vm.run_validator() is True


# ---------------------------------------------------------------------------
# refusal on the answer space
# ---------------------------------------------------------------------------


def test_validator_refuses_a_station_outside_the_table(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)
    forged = payload([{"station": "WING_ROOT", "grams": 800_000}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_wrong_flight(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)
    forged = payload([{"station": "FWD_HOLD", "grams": 800_000}], flight="flt-other")
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_replay_of_an_earlier_revision(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "CABIN_AFT", "g": 400_000}])
    amend(sheet)

    forged = payload(
        [{"station": "CABIN_AFT", "grams": 400_000}], revision=1, prior_items=[]
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_wrong_previous_sheet(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "CABIN_AFT", "g": 400_000}])
    amend(sheet)

    forged = payload(
        [{"station": "CABIN_AFT", "grams": 400_000}],
        revision=2,
        prior_items=[{"station": "FWD_HOLD", "grams": 700_000}],
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_duplicated_station(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)
    forged = payload(
        [{"station": "FWD_HOLD", "grams": 400_000}, {"station": "FWD_HOLD", "grams": 400_000}]
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_zero_mass(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)
    forged = payload([{"station": "FWD_HOLD", "grams": 0}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_non_numeric_mass(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)
    forged = payload([{"station": "FWD_HOLD", "grams": "eight hundred kilos"}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_non_return_leader_result(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)
    assert direct_vm.run_validator(leader_error=RuntimeError("boom")) is False


# ---------------------------------------------------------------------------
# refusal on the consequence
# ---------------------------------------------------------------------------


def test_validator_refuses_a_shifted_tonne_with_the_same_total_mass(direct_vm, sheet):
    """Same 800 kg, same total mass, different arm. The centre of gravity moves."""
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    forged = payload([{"station": "CABIN_FWD", "grams": 800_000}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_hidden_overload(direct_vm, sheet):
    """The validator read three tonnes in the aft hold; the payload claims 1.5."""
    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "AFT_HOLD", "g": 3_000_000}])
    forged = payload([{"station": "AFT_HOLD", "grams": 1_500_000}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_an_invented_uplift(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}])
    forged = payload(
        [{"station": "FWD_HOLD", "grams": 800_000}, {"station": "FUEL", "grams": 1_000_000}]
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_dropped_station(direct_vm, sheet):
    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "CABIN_FWD", "g": 300_000}])
    file_flight(sheet)

    mock_items(direct_vm, [{"s": "FWD_HOLD", "g": 800_000}, {"s": "CABIN_FWD", "g": 300_000}])
    forged = payload([{"station": "FWD_HOLD", "grams": 800_000}])
    assert direct_vm.run_validator(leader_result=forged) is False
