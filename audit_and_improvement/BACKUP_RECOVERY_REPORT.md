# Recovery verification

The automated drill created a synthetic SQLite database in a temporary directory, used the backup engine to copy it, restored to another path and verified the expected row and SQLite integrity. A separate media tree was archived and restored with byte-for-byte equality. Missing database and media components raised errors.

The restore engine now rejects missing manifest components and unsuccessful PostgreSQL restore exits. Required validation failures prevent a completed result. These job-level branches still require integration tests. The component drill excludes encrypted remote transfers, PostgreSQL, live connections and scheduler behavior.

Before release restore a representative encrypted backup to an isolated host using separate credentials, storage and disabled outbound delivery. Compare schema, row counts, foreign keys, file hashes and role-based smoke tests. Record recovery time and backup age. Preserve the source and pre-restore snapshots.
