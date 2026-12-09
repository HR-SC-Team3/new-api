import check_migrations


def test_one_head_is_accepted():
    assert check_migrations.head_errors(["a3f9c21b7d40"]) == []


def test_two_heads_are_rejected():
    errors = check_migrations.head_errors(["0008", "b1c2d3e4f5a6"])

    assert len(errors) == 1
    assert "2 Alembic heads" in errors[0]


def test_old_numbered_revisions_are_accepted():
    revisions = ["0001", "0006", "0007"]

    assert check_migrations.numbered_revision_errors(revisions) == []


def test_new_numbered_revision_is_rejected():
    errors = check_migrations.numbered_revision_errors(["0007", "0008"])

    assert len(errors) == 1
    assert "'0008'" in errors[0]


def test_random_revision_is_accepted():
    errors = check_migrations.numbered_revision_errors(["a3f9c21b7d40"])

    assert errors == []


def test_current_history_passes():
    assert check_migrations.main() == 0


def test_generated_revision_made_only_of_digits_is_accepted():
    errors = check_migrations.numbered_revision_errors(["123456789012"])

    assert errors == []
