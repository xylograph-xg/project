"""Version 1 interchange contracts. Null explicitly denotes unavailable information."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QC = """functional basis_set ecp dispersion auxiliary_basis integration_grid scf_threshold geometry_method
charge multiplicity spin_treatment excited_state_method roots solvent excited_geometry nto soc ip_definition
ea_definition reorganization_energy excitation_definition embedding multireference ct_character
le_character state_mixing diradical_character""".split()
MD = """force_field force_field_version atom_types charge_model nonbonded mixing_rules components molecule_counts
dopant_fraction fraction_definition periodic_box initial_density temperature pressure ensemble thermostat
barostat integrator timestep constraints electrostatics cutoff minimization annealing equilibration_time
production_time trajectory_interval sampling initial_configuration replicates convergence""".split()
KINDS = [
    "electronic_structure",
    "excited_state",
    "md_amorphous_film",
    "md_vapor_deposition",
    "md_orientation",
    "md_host_guest",
    "md_interface",
    "md_parameterization",
]
STATES = "EXTRACTED EVIDENCE_CHECKED INCOMPLETE EXECUTABLE_CANDIDATE REPRODUCED SCIENTIFICALLY_APPROVED REJECTED".split()
S = dict(type="string", minLength=1, pattern=r"\S")
N = dict(type="number")
NULL = {"type": "null"}


def maybe(schema):
    return {"anyOf": [schema, NULL]}


def enum(*items):
    return {"enum": list(items)}


def obj(**props):
    return dict(
        type="object",
        additionalProperties=False,
        required=list(props),
        properties=props,
    )


def arr(schema, minimum=0):
    return dict(type="array", items=schema, minItems=minimum, uniqueItems=True)


ID = dict(type="string", pattern="^[A-Za-z0-9_-]+$")
SHA = dict(type="string", pattern="^[a-f0-9]{64}$")
DOI = maybe(dict(type="string", pattern=r"^10\.[0-9]{4,9}/\S+$"))
E = obj(
    source_id=ID,
    doi=DOI,
    pdf_hash=SHA,
    page=dict(type="integer", minimum=1),
    section=maybe(S),
    locator=maybe(S),
    quote=dict(type="string", minLength=15),
    evidence_id=dict(type="string", pattern="^P[0-9]{3,}$"),
    evidence_item_id=ID,
    source_type=enum("main", "si"),
    status=enum("quoted"),
)
P = obj(
    value=maybe(S),
    status=enum("reported", "missing", "not_applicable"),
    evidence_refs=arr(ID),
    rationale=maybe(S),
)
P["allOf"] = [
    {
        "if": {"properties": {"status": enum("reported")}},
        "then": {"properties": {"value": S, "evidence_refs": arr(ID, 1)}},
    },
    {
        "if": {"properties": {"status": enum("missing", "not_applicable")}},
        "then": {"properties": {"value": NULL}},
    },
    {
        "if": {"properties": {"status": enum("not_applicable")}},
        "then": {"properties": {"rationale": S}},
    },
]
prop = obj(
    name=S, definition=maybe(S), unit=maybe(S), value=maybe(N), evidence_refs=arr(ID, 1)
)
CARD = obj(
    method_id=ID,
    schema_version=enum("1.0"),
    paper_id=ID,
    doi=DOI,
    title=S,
    method_category=enum(*KINDS),
    research_purpose=S,
    target_system=maybe(S),
    molecular_classes=arr(S),
    software=maybe(S),
    software_version=maybe(S),
    theoretical_method=maybe(S),
    input_requirements=arr(S),
    parameters={},
    workflow_steps=arr(S),
    calculated_properties=arr(prop),
    assumptions=arr(S),
    applicability=arr(S),
    limitations=arr(S),
    validation_evidence=arr(ID),
    reproducibility_status=enum(*STATES),
    evidence=arr(E),
    review_status=enum("pending", "approved", "rejected"),
    source_file_hash=maybe(SHA),
    provenance=enum("performed", "proposed", "cited"),
    method_sources=arr(S),
    inferences=arr(
        obj(parameter=S, value=S, software_version=S, documentation=S, uncertainty=S)
    ),
    field_evidence=dict(type="object", additionalProperties=arr(ID, 1)),
    formula_links=arr(obj(formula_id=S, parameter=S, definition=S, conditions=S)),
    resources=maybe(S),
    structure_hash=maybe(SHA),
    raw_data_hash=maybe(SHA),
)
CARD["properties"]["source_availability"] = obj(
    main=enum("available", "unavailable"),
    si=enum("available", "unavailable", "unknown", "not_applicable"),
    note=maybe(S),
)
CARD["required"].append("source_availability")
CARD["allOf"] = [
    {
        "if": {"properties": {"method_category": enum(*cs)}},
        "then": {
            "properties": {
                "parameters": obj(**{k: {"$ref": "#/$defs/parameter"} for k in keys})
            }
        },
    }
    for cs, keys in [(KINDS[:2], QC), (KINDS[2:], MD)]
]
CARD["$defs"] = {"parameter": P}
SOURCE = obj(
    source_id=ID, paper_id=ID, doi=DOI, source_type=enum("main", "si"), pdf_hash=SHA
)
BENCH = obj(
    schema_version=enum("1.0"),
    benchmark_id=ID,
    target_property=S,
    molecular_system=S,
    input_structure=maybe(SHA),
    method_id=ID,
    method_revision=dict(type="integer", minimum=1),
    reference_value=N,
    reference_unit=S,
    reference_source=obj(
        kind=enum("analytical", "official_test", "literature", "experiment"),
        citation=S,
        evidence_item_id=maybe(ID),
    ),
    reference_uncertainty=maybe(dict(type="number", minimum=0)),
    tolerance=dict(type="number", minimum=0),
    tolerance_basis=S,
    required_software=arr(S, 1),
    expected_outputs=arr(S, 1),
    actual_results=NULL,
    comparison_metrics=enum("absolute_error"),
    validation_status=enum("REGISTERED"),
)
PACK = obj(
    schema_version=enum("1.0"),
    method_id=ID,
    method_revision=dict(type="integer", minimum=1),
    consumer=enum("QuantumLab", "MDWorkbench"),
    engine=maybe(S),
    engine_version_constraints=maybe(S),
    task_type=enum(*KINDS),
    parameters=dict(type="object", additionalProperties=P),
    required_inputs=arr(S),
    scientific_assumptions=arr(S),
    evidence_refs=arr(E),
    validation_status=enum(*STATES),
    approval_status=enum("pending", "approved", "rejected"),
    release=enum("candidate", "production"),
    assessment=dict(type="object"),
    paper_id=ID,
    doi=DOI,
    target_system=maybe(S),
    theoretical_method=maybe(S),
    provenance=CARD["properties"]["provenance"],
    method_sources=arr(S),
    workflow_steps=arr(S),
    calculated_properties=arr(prop),
    applicability=arr(S),
    limitations=arr(S),
    structure_hash=maybe(SHA),
    formula_links=CARD["properties"]["formula_links"],
)
SPECS = {"card": CARD, "benchmark": BENCH, "source": SOURCE, "package": PACK}
for name, schema in SPECS.items():
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
if __name__ == "__main__":
    for name, schema in SPECS.items():
        (ROOT / "schemas" / f"{name}-1.0.json").write_text(
            json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        )
