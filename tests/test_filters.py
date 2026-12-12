from ct_agent import filters


def test_resolve_simple_path(sample_study):
    vals = filters.resolve(sample_study, "protocolSection.statusModule.overallStatus")
    assert vals == ["RECRUITING"]


def test_resolve_list_star(sample_study):
    vals = filters.resolve(
        sample_study, "protocolSection.armsInterventionsModule.armGroups[*].type"
    )
    assert vals == ["EXPERIMENTAL", "EXPERIMENTAL"]


def test_resolve_missing_returns_empty(sample_study):
    assert filters.resolve(sample_study, "does.not.exist") == []


def test_resolve_indexed(sample_study):
    vals = filters.resolve(
        sample_study, "protocolSection.armsInterventionsModule.armGroups[0].label"
    )
    assert vals == ["Early Eating Window"]


def test_match_equals_status(sample_study):
    assert filters.match_doc(
        sample_study, "protocolSection.statusModule.overallStatus", "equals", "RECRUITING"
    )
    assert not filters.match_doc(
        sample_study, "protocolSection.statusModule.overallStatus", "equals", "COMPLETED"
    )


def test_match_any_all_semantics(sample_study):
    # both arms are EXPERIMENTAL -> any and all true for equals
    path = "protocolSection.armsInterventionsModule.armGroups[*].type"
    assert filters.match_doc(sample_study, path, "equals", "EXPERIMENTAL", match="any")
    assert filters.match_doc(sample_study, path, "equals", "EXPERIMENTAL", match="all")
    # no placebo arm -> any=false
    assert not filters.match_doc(sample_study, path, "equals", "PLACEBO_COMPARATOR", match="any")


def test_match_has_on_list(sample_study):
    # phases is a list ['NA']
    path = "protocolSection.designModule.phases"
    assert filters.match_doc(sample_study, path, "has", "NA")
    assert not filters.match_doc(sample_study, path, "has", "PHASE3")


def test_match_contains_ci(sample_study):
    # conditions include 'Prediabetes' and 'Type 2 Diabetes' (capital D)
    path = "protocolSection.conditionsModule.conditions[*]"
    assert filters.match_doc(sample_study, path, "contains", "Diabetes", ci=False)
    assert filters.match_doc(sample_study, path, "contains", "DIABETES", ci=True)
    # lowercase 'diabetes' only matches with ci=True (since 'Prediabetes' contains lowercase 'diabetes')
    assert filters.match_doc(sample_study, path, "contains", "ediabetes", ci=False)


def test_match_exists(sample_study):
    assert filters.match_doc(sample_study, "protocolSection.identificationModule.nctId", "exists")
    assert not filters.match_doc(sample_study, "no.such.path", "exists")


def test_filter_studies_returns_nct_ids(sample_response):
    matched = filters.filter_studies(
        sample_response["studies"],
        path="protocolSection.statusModule.overallStatus",
        op="equals",
        value="RECRUITING",
    )
    # All three sample studies happen to be RECRUITING
    assert set(matched) == {"NCT90000001", "NCT90000002", "NCT90000003"}


def test_filter_studies_placebo(sample_response):
    # Only NCT90000002 has a PLACEBO_COMPARATOR arm in the fixture
    matched = filters.filter_studies(
        sample_response["studies"],
        path="protocolSection.armsInterventionsModule.armGroups[*].type",
        op="equals",
        value="PLACEBO_COMPARATOR",
    )
    assert matched == ["NCT90000002"]


def test_match_in_operator(sample_study):
    assert filters.match_doc(
        sample_study,
        "protocolSection.statusModule.overallStatus",
        "in",
        ["RECRUITING", "COMPLETED"],
    )
    assert not filters.match_doc(
        sample_study,
        "protocolSection.statusModule.overallStatus",
        "in",
        ["COMPLETED", "TERMINATED"],
    )
