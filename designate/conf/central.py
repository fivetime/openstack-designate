# Copyright 2012 Hewlett-Packard Development Company, L.P. All Rights Reserved.
#
# Author: Kiall Mac Innes <kiall@hpe.com>
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.
from oslo_config import cfg

CENTRAL_GROUP = cfg.OptGroup(
    name='service:central',
    title="Configuration for Central Service"
)

CENTRAL_OPTS = [
    cfg.IntOpt('workers',
               help='Number of central worker processes to spawn'),
    cfg.IntOpt('threads', default=100,
               help='Number of central threads to spawn'),
    cfg.IntOpt('max_zone_name_len', default=255,
               help="Maximum zone name length"),
    cfg.IntOpt('max_recordset_name_len', default=255,
               help="Maximum recordset name length",
               deprecated_name='max_record_name_len'),
    cfg.StrOpt('managed_resource_email', default='hostmaster@example.com',
               help='E-Mail for Managed resources'),
    cfg.StrOpt('managed_resource_tenant_id',
               default="00000000-0000-0000-0000-000000000000",
               help="The Tenant ID that will own any managed resources."),
    cfg.IntOpt('min_ttl', help="Minimum TTL allowed", default=0),
    # TODO(betsy): Move to Pool Service once that is written
    cfg.StrOpt('default_pool_id',
               default='794ccc2c-d751-44fe-b57f-8894c9f5c842',
               help="The name of the default pool"),
    cfg.StrOpt('topic', default='central',
               help='RPC topic name for central'),
    cfg.ListOpt(
        'scheduler_filters',
        default=['default_pool'],
        help='Enabled Pool Scheduling filters'),
    cfg.ListOpt(
        'private_pool_ids',
        default=[],
        help='IDs of pools whose zones are only resolved in the networks of '
             'their own project, such as those of the Parallax backend. '
             'Zones in them have to be unique in a project, or for one router '
             'of it if they have a router_id attribute, and not overall. The '
             'nameservers of these pools must never answer anybody else.'),
    cfg.ListOpt(
        'private_zone_suffixes',
        default=[],
        help='Names below which zones in private pools have to be, such as '
             'internal. for the default of Parallax. A backend that refuses '
             'other names can only say so after the zone was created, which '
             'then stays in ERROR. Empty allows every name.'),
]


def register_opts(conf):
    conf.register_group(CENTRAL_GROUP)
    conf.register_opts(CENTRAL_OPTS, group=CENTRAL_GROUP)


def list_opts():
    return {
        CENTRAL_GROUP: CENTRAL_OPTS
    }
