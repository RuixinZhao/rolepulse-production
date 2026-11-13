from migrations.postgresql_runner import (
    POSTGRESQL_SQL_FILES,
    normalize_sql,
    read_postgresql_sql,
)


def test_postgresql_storage_sql_files_are_centrally_registered() -> None:
    assert POSTGRESQL_SQL_FILES[0] == "001_init_jobgraph_storage.sql"
    assert POSTGRESQL_SQL_FILES[-1] == "008_role_normalization.sql"
    assert all(read_postgresql_sql(filename) for filename in POSTGRESQL_SQL_FILES)


def test_postgresql_storage_sql_defers_transactions_to_alembic() -> None:
    assert normalize_sql("BEGIN;\nCREATE TABLE example (id INT);\nCOMMIT;") == (
        "CREATE TABLE example (id INT);"
    )
