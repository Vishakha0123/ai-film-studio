"""production budget and dashboard tables

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    # -- Production Budget --
    op.create_table('production_budgets',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=300), nullable=False, server_default='Production Budget'),
        sa.Column('currency', sa.String(length=10), nullable=False, server_default='INR'),
        sa.Column('total_budget', sa.Float(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='draft'),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('ai_analysis', JSON, nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_production_budgets_project_id', 'production_budgets', ['project_id'], unique=True)

    # -- Budget Categories --
    op.create_table('budget_categories',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('budget_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('allocated', sa.Float(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['budget_id'], ['production_budgets.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_budget_categories_budget_id', 'budget_categories', ['budget_id'])

    # -- Budget Items --
    op.create_table('budget_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('category_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('quantity', sa.Float(), nullable=False, server_default='1'),
        sa.Column('unit', sa.String(length=40), nullable=False, server_default='unit'),
        sa.Column('rate', sa.Float(), nullable=False, server_default='0'),
        sa.Column('estimated', sa.Float(), nullable=False, server_default='0'),
        sa.Column('actual', sa.Float(), nullable=False, server_default='0'),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['category_id'], ['budget_categories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_budget_items_category_id', 'budget_items', ['category_id'])

    # -- Production Expenses --
    op.create_table('production_expenses',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('item_id', sa.String(length=36), nullable=True),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False, server_default='0'),
        sa.Column('date', sa.String(length=10), nullable=False, server_default=''),
        sa.Column('receipt_url', sa.Text(), nullable=False, server_default=''),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='pending'),
        sa.Column('approved_by', sa.String(length=320), nullable=False, server_default=''),
        sa.Column('submitted_by', sa.String(length=320), nullable=False, server_default=''),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['item_id'], ['budget_items.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_production_expenses_project_id', 'production_expenses', ['project_id'])
    op.create_index('ix_production_expenses_item_id', 'production_expenses', ['item_id'])

    # -- Shoot Days --
    op.create_table('shoot_days',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('date', sa.String(length=10), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False, server_default=''),
        sa.Column('location', sa.String(length=500), nullable=False, server_default=''),
        sa.Column('call_time', sa.String(length=10), nullable=False, server_default=''),
        sa.Column('wrap_time', sa.String(length=10), nullable=False, server_default=''),
        sa.Column('scenes', JSON, nullable=False, server_default='[]'),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='planned'),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('weather', sa.String(length=100), nullable=False, server_default=''),
        sa.Column('report', JSON, nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_shoot_days_project_id', 'shoot_days', ['project_id'])

    # -- Production Tasks --
    op.create_table('production_tasks',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('title', sa.String(length=500), nullable=False),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('assignee', sa.String(length=320), nullable=False, server_default=''),
        sa.Column('department', sa.String(length=60), nullable=False, server_default=''),
        sa.Column('priority', sa.String(length=20), nullable=False, server_default='medium'),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='todo'),
        sa.Column('due_date', sa.String(length=10), nullable=False, server_default=''),
        sa.Column('phase', sa.String(length=20), nullable=False, server_default='production'),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_production_tasks_project_id', 'production_tasks', ['project_id'])


def downgrade() -> None:
    op.drop_table('production_tasks')
    op.drop_table('shoot_days')
    op.drop_table('production_expenses')
    op.drop_table('budget_items')
    op.drop_table('budget_categories')
    op.drop_table('production_budgets')
