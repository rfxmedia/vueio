"""Private reviews, versioned rounds and isolated feedback."""
from alembic import op
import sqlalchemy as sa

revision = '20261214_0032'
down_revision = '20261120_0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if 'reviews' not in tables:
        op.create_table(
            'reviews',
            sa.Column('id', sa.String(), primary_key=True),
            sa.Column('owner', sa.String(), nullable=False),
            sa.Column('title', sa.String(), nullable=False),
            sa.Column('project_id', sa.String()),
            sa.Column('latest_round', sa.Integer(), nullable=False),
            sa.Column('updated_at', sa.Float(), nullable=False),
            sa.Column('archived', sa.Boolean(), nullable=False),
        )
        op.create_index('ix_reviews_owner', 'reviews', ['owner'])
    if 'review_versions' not in tables:
        op.create_table(
            'review_versions',
            sa.Column('id', sa.String(), primary_key=True),
            sa.Column('review_id', sa.String(), nullable=False),
            sa.Column('round_number', sa.Integer(), nullable=False),
            sa.Column('position', sa.Integer(), nullable=False),
            sa.Column('item_id', sa.String(), nullable=False),
            sa.Column('number', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(), nullable=False),
            sa.Column('media_asset_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.Float(), nullable=False),
            sa.UniqueConstraint('review_id', 'item_id', 'number', name='uq_review_item_version'),
            sa.UniqueConstraint('review_id', 'round_number', 'position', name='uq_review_round_position'),
        )
        op.create_index('ix_review_versions_media_asset_id', 'review_versions', ['media_asset_id'])
    if 'review_notes' not in tables:
        op.create_table(
            'review_notes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('version_id', sa.String(), nullable=False),
            sa.Column('user_name', sa.String()),
            sa.Column('author_user_id', sa.String()),
            sa.Column('timestamp', sa.Float()),
            sa.Column('text', sa.Text()),
            sa.Column('resolved', sa.Boolean()),
            sa.Column('created_at', sa.Float()),
            sa.Column('edited_at', sa.Float()),
            sa.Column('parent_comment_id', sa.Integer()),
            sa.Column('root_comment_id', sa.Integer()),
            sa.Column('annotation_data', sa.Text()),
            sa.Column('annotation_target', sa.Text()),
            sa.Column('attachments_data', sa.Text()),
        )
        op.create_index('ix_review_notes_author_user_id', 'review_notes', ['author_user_id'])
        op.create_index('ix_review_notes_parent_comment_id', 'review_notes', ['parent_comment_id'])
        op.create_index('ix_review_notes_root_comment_id', 'review_notes', ['root_comment_id'])
        op.create_index('ix_review_notes_version_id', 'review_notes', ['version_id'])


def downgrade() -> None:
    for table in ('review_notes', 'review_versions', 'reviews'):
        op.drop_table(table)
