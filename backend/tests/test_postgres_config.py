import pytest


def test_credentials_are_created_once_without_overwriting(tmp_path):
    from app.db.postgres_setup import create_credentials

    path = tmp_path / "postgres.env"
    create_credentials(path)
    original = path.read_text()
    fields = dict(line.split("=", 1) for line in original.splitlines())
    assert fields["POSTGRES_USER"] == "translate"
    assert fields["POSTGRES_DB"] == "translate"
    assert len(fields["POSTGRES_PASSWORD"]) >= 32
    assert fields["PGPASSWORD"] == fields["POSTGRES_PASSWORD"]
    with pytest.raises(FileExistsError):
        create_credentials(path)
    assert path.read_text() == original
