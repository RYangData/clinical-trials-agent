"""Provider-neutral tool definitions (name, description, input_schema) for both agents."""

SEARCH_CLINICAL_TRIALS = {
    "name": "search_clinical_trials",
    "description": (
        "Search ClinicalTrials.gov for studies matching structured criteria, "
        "download each matching study, and save it to the run directory. "
        "Returns a compact manifest (nctId, briefTitle, overallStatus, phase, "
        "conditions) for each study — NOT the full payload. Prefer specific "
        "structured args (condition, intervention, phase, status, location) "
        "over free-text 'other_terms'. Call at most 3 times per user query."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "condition": {
                "type": "string",
                "description": "Disease / condition. Essie syntax ok. Example: 'lung cancer' or '(head OR neck) AND pain'.",
            },
            "intervention": {
                "type": "string",
                "description": "Treatment / drug / device. Example: 'pembrolizumab'.",
            },
            "sponsor": {
                "type": "string",
                "description": "Sponsor or collaborator organization name.",
            },
            "location": {
                "type": "string",
                "description": "Free-text location (city/state/country). Example: 'California'.",
            },
            "other_terms": {
                "type": "string",
                "description": "Free-text keywords. Use sparingly — prefer structured fields.",
            },
            "status": {
                "type": "array",
                "description": "Overall recruitment status filter.",
                "items": {
                    "type": "string",
                    "enum": [
                        "ACTIVE_NOT_RECRUITING",
                        "COMPLETED",
                        "ENROLLING_BY_INVITATION",
                        "NOT_YET_RECRUITING",
                        "RECRUITING",
                        "SUSPENDED",
                        "TERMINATED",
                        "WITHDRAWN",
                        "AVAILABLE",
                        "NO_LONGER_AVAILABLE",
                        "TEMPORARILY_NOT_AVAILABLE",
                        "APPROVED_FOR_MARKETING",
                        "WITHHELD",
                        "UNKNOWN",
                    ],
                },
            },
            "advanced": {
                "type": "string",
                "description": "Essie expression for fields without a dedicated arg. Example: 'AREA[Phase](\"PHASE2\" OR \"PHASE3\")' or 'AREA[StartDate]RANGE[2023-01-01,MAX]'.",
            },
            "max_results": {
                "type": "integer",
                "description": "Upper bound on studies to fetch total (across pages). Default 50.",
                "minimum": 1,
                "maximum": 200,
            },
        },
        "additionalProperties": False,
    },
}

FILTER_STUDIES = {
    "name": "filter_studies",
    "description": (
        "Filter the retrieved studies by a dot-path expression against any "
        "field in the study JSON. Returns matching NCT IDs and a short preview. "
        "Path grammar: dotted keys, [*] iterates a list, [N] selects an index. "
        "Example paths: "
        "'protocolSection.armsInterventionsModule.armGroups[*].type', "
        "'protocolSection.designModule.phases[*]', "
        "'protocolSection.statusModule.overallStatus'."
    ),
    "input_schema": {
        "type": "object",
        "required": ["path", "op"],
        "properties": {
            "path": {
                "type": "string",
                "description": "Dot-path into study JSON, e.g. 'protocolSection.designModule.phases[*]'.",
            },
            "op": {
                "type": "string",
                "enum": [
                    "equals",
                    "not_equals",
                    "contains",
                    "starts_with",
                    "ends_with",
                    "in",
                    "has",
                    "gt",
                    "lt",
                    "between",
                    "exists",
                ],
                "description": "Predicate operator.",
            },
            "value": {
                "description": "Comparison value. For 'in' pass a list (value ∈ list). For 'has' pass a scalar (list contains scalar). For 'between' pass [lo, hi]. Omit for 'exists'.",
            },
            "match": {
                "type": "string",
                "enum": ["any", "all"],
                "description": "When [*] resolves multiple values: 'any' = at least one passes (default), 'all' = every value passes.",
            },
            "case_insensitive": {
                "type": "boolean",
                "description": "Case-insensitive string ops. Default false.",
            },
        },
        "additionalProperties": False,
    },
}

GET_STUDY = {
    "name": "get_study",
    "description": (
        "Load one retrieved study by NCT ID. Optionally project only specific "
        "dot-paths to keep the response small."
    ),
    "input_schema": {
        "type": "object",
        "required": ["nct_id"],
        "properties": {
            "nct_id": {
                "type": "string",
                "pattern": "^NCT[0-9]+$",
                "description": "NCT identifier, e.g. NCT05796973.",
            },
            "fields": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional list of dot-paths to project. If omitted, returns the full study.",
            },
        },
        "additionalProperties": False,
    },
}

SEARCHER_TOOLS = [SEARCH_CLINICAL_TRIALS]
ANALYST_TOOLS = [FILTER_STUDIES, GET_STUDY]
