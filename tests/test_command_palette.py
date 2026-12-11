from ui.command_palette import fuzzy_score


def test_fuzzy_matches_and_ranks():
    assert fuzzy_score("merge", "Merge Down Layer") > fuzzy_score("merge", "Copy Merged Edit")
    assert fuzzy_score("mrg dwn", "Merge Down Layer") is not None
    assert fuzzy_score("zzz", "Merge Down") is None
    assert fuzzy_score("down merge", "Merge Down") is not None
