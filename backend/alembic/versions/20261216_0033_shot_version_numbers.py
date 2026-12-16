"""Number existing shot versions and keep descriptive labels in their changelogs."""
from itertools import groupby
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from app.services.naming import number_legacy_versions

revision = '20261216_0033'
down_revision = '20261214_0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    rows = db.execute(sa.text("""
        SELECT v.shot_id, v.id, v.label, v.notes, s.latest_version_label
        FROM horizons_shot_versions v JOIN horizons_shots s ON s.id = v.shot_id
        ORDER BY v.shot_id, v.created_at, v.id
    """)).mappings()
    for shot_id, group in groupby(rows, key=lambda row: row['shot_id']):
        versions = [dict(row) for row in group]
        latest = versions[0]['latest_version_label']
        changed = number_legacy_versions(versions, latest)
        if not changed:
            continue
        # Release old (shot_id, label) slots before assigning overlapping numbers.
        db.execute(sa.text('UPDATE horizons_shot_versions SET label = :temp WHERE id = :id'),
                   [{'id': row['id'], 'temp': uuid4().hex} for row in changed])
        db.execute(sa.text('UPDATE horizons_shot_versions SET label = :label, notes = :notes WHERE id = :id'), changed)
        if latest is not None:
            db.execute(sa.text('UPDATE horizons_shots SET latest_version_label = :label WHERE id = :id'),
                       {'id': shot_id, 'label': str(len(versions))})


def downgrade() -> None:
    # Numeric labels and changelogs are valid in the previous release. Never
    # guess which part of a person's notes came from a former label.
    pass
