# LoadSheet

A reusable GenLayer Intelligent Contract for **weight and balance**: the calculation an
aircraft, a vehicle or a container needs before it moves. The station table, the arms,
the empty mass and the envelope all live in the contract, and the model only reports
where a described load sits.

The output is not a verdict on a note. It is a computed sheet: total mass, total moment,
the centre of gravity in whole millimetres, the remainder of the division that produced
it, and the margin to every limit. Nothing is rounded away, nothing is clamped and
nothing is estimated.

```
file_load("flt-1", "NARROW", …)   → 44.8 t, cog 8 914 mm, 12.8e6 g·mm remainder, in envelope
amend_load("flt-1", …)            → 47.8 t, cog 9 220 mm, station overload 1.2 t, 20 mm aft
amend_load("flt-1", …)            → 49.8 t, zero fuel mass 47.8 t, over by 0.8 t
amend_load("flt-1", …)            → 51.4 t, cog 9 108 mm, three problems with exact overruns
seal_load("flt-1")                → frozen at 51.4 t and 9 108 mm with three open problems
```

## What the code owns and what the model does

| Owned by code | Owned by the model |
|---|---|
| five stations, their arms in millimetres and their structural limits | which stations a loading instruction mentions |
| the type table: empty mass, empty arm, takeoff limit, zero fuel limit, cog band | how many grams go to each station |
| grams, moments, the division and its remainder | nothing else |
| the problem list and the exact size of every overrun | |

The model never sees a limit. It cannot invent a station, move one, or change an arm, and
it cannot introduce a mass the instruction does not state.

## The two tables

Stations, with the arm measured from the datum:

| station | arm (mm) | limit (g) | counts towards zero fuel |
|---|---|---|---|
| `FWD_HOLD` | 4 200 | 1 200 000 | yes |
| `CABIN_FWD` | 6 500 | 2 000 000 | yes |
| `FUEL` | 9 000 | 3 600 000 | no |
| `CABIN_AFT` | 11 500 | 2 000 000 | yes |
| `AFT_HOLD` | 13 800 | 1 800 000 | yes |

Aircraft types:

| type | empty mass | empty arm | max takeoff | max zero fuel | cog band |
|---|---|---|---|---|---|
| `NARROW` | 42 000 000 g | 9 000 mm | 50 000 000 g | 47 000 000 g | 8 800 to 9 200 mm |
| `WIDE` | 118 000 000 g | 24 000 mm | 230 000 000 g | 190 000 000 g | 21 000 to 27 000 mm |

The `FUEL` row carries a flag in the table, and that flag, not the model, decides what
stays out of the zero fuel mass.

## The four problems

Every problem carries the exact size of the overrun, as a positive number:

| problem | meaning | field |
|---|---|---|
| `STATION_OVERLOAD` | a station is above its own structural limit | `station`, `over_g` |
| `OVER_MAX_TAKEOFF` | total mass is above the takeoff limit | `over_g` |
| `OVER_MAX_ZERO_FUEL` | mass without fuel is above the zero fuel limit | `over_g` |
| `COG_FORWARD_OF_BAND` | centre of gravity ahead of the band | `over_mm` |
| `COG_AFT_OF_BAND` | centre of gravity behind the band | `over_mm` |

Margins are reported alongside as signed numbers, so a margin of `-1400000` says the same
thing as an `over_g` of `1400000` from the other side.

## Worked run, read back from the chain

One `NARROW` flight, four revisions and a seal. Every number below is what the contract
returned, and every one of them was predicted from the tests before the transactions ran.

| revision | mass (g) | zero fuel (g) | cog (mm) | remainder | problems |
|---|---|---|---|---|---|
| 1 | 44 800 000 | 42 800 000 | 8 914 | 12 800 000 | none, in envelope |
| 2 | 47 800 000 | 45 800 000 | 9 220 | 44 000 000 | station overload 1 200 000, cog aft 20 mm |
| 3 | 49 800 000 | 47 800 000 | 9 111 | 32 200 000 | station overload 1 200 000, zero fuel 800 000 |
| 4 | 51 400 000 | 47 800 000 | 9 108 | 8 800 000 | station 1 200 000, takeoff 1 400 000, zero fuel 800 000 |

Revision 3 is the interesting one: the centre of gravity came back inside the band while
the zero fuel mass went out of its limit. The sheet is recomputed in full every time, so
fixing one limit can break another and the contract says so in the same answer.

## Deterministic layer vs consensus layer

Deterministic, with no model involved:

- the two tables and every lookup in them;
- the merge of a revision into the running load, station by station;
- mass, moment, centre of gravity and the remainder of the division;
- zero fuel mass, decided by the `fuel` flag;
- the problem list, with the exact overrun in grams or millimetres;
- every guard: unknown type, reused flight id, note length and word caps, revision cap of
  four, filer only, sealed sheets take nothing.

Consensus, through `gl.vm.run_nondet_unsafe` with a leader and a validator:

1. the leader reads the instruction and returns canonical
   `{"flight", "revision", "prior_items", "items"}`;
2. the validator refuses a station outside its own table, a mass that is not a whole
   positive number of grams, a duplicated station, and any disagreement on the flight, the
   revision number or the previous sheet, so a revision cannot be replayed onto a
   different starting load;
3. the validator re-reads the instruction with its own prompt, recomputes the whole sheet
   and compares mass, moment, zero fuel mass, centre of gravity, remainder, problems and
   envelope.

Agreement is on the sheet, not on the wording. Moving the same 800 kg from one station to
another keeps the total mass identical and changes the moment, so the validator refuses
it. That case is a test.

## Refusal policy

A revision that resolves to no usable load aborts and stores nothing, so the sheet and the
revision number do not move on an instruction nobody could read. Everything else about a
bad call is rejected with `[EXPECTED]`: unknown aircraft type, unknown station, reused
flight id, sealed sheet, a fifth revision, someone other than the filer, a note under 8 or
over 600 characters, more than 80 words.

## Deployed evidence (Studionet)

```
contract   0x01feAdC3b7BCC213DE2A15A3913B4A30B91FB527
deploy     0x13276b91fb6044c25138a07ed9fca76a3ae56a0bf461ea27bd69b01a320cccd9
           FINALIZED · MAJORITY_AGREE · leader SUCCESS
code       identical to contracts/load_sheet.py on chain
```

| # | transaction | method | what the contract returned |
|---|---|---|---|
| 1 | `0x392ba0b1add5…21f7` | `file_load` | 44 800 000 g, cog 8 914, remainder 12 800 000, `IN_ENVELOPE` |
| 2 | `0x080df30b2a07…c0f4` | `amend_load` | cog 9 220, station overload 1 200 000, cog aft 20 |
| 3 | `0x1e098f11a0cb…1f27` | `amend_load` | cog 9 111, zero fuel 47 800 000, over by 800 000 |
| 4 | `0x4e8925b6facb…26b2` | `amend_load` | 51 400 000 g, cog 9 108, three problems |
| 5 | `0xf79bce507707…eb684` | `seal_load` | `SEALED` at 51 400 000 g and 9 108 mm, three problems |

## Tests

```
42 passed        direct mode suite, model mocked
 1 passed        integration deploy on a local simulator, five validators agree
```

The 42 split into 26 deterministic tests and 16 consensus tests. Among them:

| test | what it pins |
|---|---|
| `test_a_load_is_summed_into_mass_moment_and_centre_of_gravity` | 44 800 000 g, moment 399 360 000 000, cog 8 914, remainder 12 800 000 |
| `test_fuel_is_carried_but_kept_out_of_the_zero_fuel_mass` | the `fuel` flag decides, not the model |
| `test_each_row_carries_its_own_moment_and_station_margin` | per station moment and margin |
| `test_an_overloaded_station_is_reported_with_the_exact_overrun` | 1 200 000 g over, 20 mm aft |
| `test_a_forward_load_is_reported_against_the_band` | cog 8 761, 39 mm ahead |
| `test_a_full_load_breaks_both_mass_limits` | takeoff over 2 600 000, zero fuel over 2 000 000 |
| `test_an_amendment_adds_mass_and_recomputes_the_whole_sheet` | merge and full recompute |
| `test_the_revision_limit_is_enforced` | a fifth revision is rejected |
| `test_an_unknown_station_resolves_to_nothing` | abort, and no sheet is left behind |
| `test_validator_refuses_a_shifted_tonne_with_the_same_total_mass` | consequence, not parse |
| `test_validator_refuses_a_hidden_overload` | 3 000 000 cannot be reported as 1 500 000 |
| `test_validator_refuses_a_wrong_previous_sheet` | the prior load is pinned |
| `test_validator_agrees_when_the_same_load_is_named_in_another_order` | order is not meaning |

Run them:

```bash
genvm-lint check contracts/load_sheet.py
pytest tests/direct -q
glsim --host 0.0.0.0 --port 4000 --validators 5   # for the integration test
pytest tests/integration -q -s
```

## Methods

```
write   file_load(flight_id, aircraft_type, note)
write   amend_load(flight_id, note)
write   seal_load(flight_id)
view    get_load(flight_id)          the full record including every revision
view    get_sheet(flight_id)         the computed sheet only
view    get_station_table()          arms and limits, readable with no flight stored
view    get_aircraft_type(type)      envelope and empty moment for one type
view    get_totals()                 flights, open, sealed, in and out of envelope
```

State is a single `TreeMap[str, str]` of JSON records plus a `u256` counter. Nothing is
deleted, and a sealed sheet keeps every revision it was built from.

## Limitation

The stations, arms, masses and envelope in this file are an illustrative teaching table.
They do not describe any real aircraft, and this contract is not an approved load control
manual, not an airworthiness approval and not an operational document. It demonstrates a
shape: a computed sheet, priced by the code, with validators agreeing on the arithmetic
rather than on the wording.
