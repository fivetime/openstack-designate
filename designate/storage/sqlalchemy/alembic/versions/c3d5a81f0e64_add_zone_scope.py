#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

"""add zone scope

Revision ID: c3d5a81f0e64
Revises: f49c4409c8ba
Create Date: 2026-12-30 13:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3d5a81f0e64'
down_revision = 'f49c4409c8ba'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # It still has the name it had when zones were domains.
    old_name = next(
        c['name'] for c in sa.inspect(op.get_bind()).get_unique_constraints(
            'zones')
        if set(c['column_names']) == {'name', 'deleted', 'pool_id'})

    # Every zone there is gets the empty scope, so names stay unique in a pool.
    with op.batch_alter_table('zones') as batch_op:
        batch_op.add_column(sa.Column('scope', sa.String(36), nullable=False,
                                      server_default=''))
        batch_op.drop_constraint(old_name, type_='unique')
        batch_op.create_unique_constraint(
            'unique_zone_name', ['name', 'deleted', 'pool_id', 'scope'])
