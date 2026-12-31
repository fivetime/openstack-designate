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
from oslo_messaging.rpc import dispatcher as rpc_dispatcher
from oslo_utils import uuidutils

from designate import exceptions
from designate.network_api import fake as fake_network_api
from designate import objects
import designate.tests.functional

NAME = 'corp.internal.'
A = 'project-a'
B = 'project-b'


class PrivateZonesTest(designate.tests.functional.TestCase):
    def setUp(self):
        super().setUp()
        self.config(scheduler_filters=['attribute', 'in_doubt_default_pool'],
                    group='service:central')
        self.default_pool = self.storage.get_pool(
            self.admin_context, designate.tests.functional.default_pool_id)
        self.default_pool.attributes = objects.PoolAttributeList.from_list(
            [{'key': 'visibility', 'value': 'public'}])
        self.storage.update_pool(self.admin_context, self.default_pool)
        self.private_pool = self.new_pool('private', 'private')
        self.config(private_pool_ids=[self.private_pool.id],
                    group='service:central')
        self.r1, self.r2, self.r3 = (
            uuidutils.generate_uuid() for _ in range(3))
        self.addCleanup(fake_network_api.ROUTERS.clear)
        fake_network_api.ROUTERS.update({self.r1: A, self.r2: A, self.r3: B})

    def new_pool(self, name, visibility):
        # Those of designate-manage have no project either.
        pool = self.create_pool(name=name)
        pool.tenant_id = None
        pool.attributes = objects.PoolAttributeList.from_list(
            [{'key': 'visibility', 'value': visibility}])
        self.storage.update_pool(self.admin_context, pool)
        self.create_tsigkey(name='key-' + name, scope='POOL',
                            resource_id=pool.id)
        self.storage.create_pool_ns_record(
            self.admin_context, pool.id,
            objects.PoolNsRecord(priority=1, hostname='ns.%s.org.' % name))
        return pool

    def context_of(self, project):
        context = self.get_admin_context()
        context.project_id = project
        return context

    def create(self, project, router=None, name=NAME, private=True, **attrs):
        if private:
            attrs.setdefault('visibility', 'private')
        if router:
            attrs['router_id'] = router
        return self.create_zone(context=self.context_of(project), name=name,
                                attributes=attrs)

    def refused(self, exception, func, *args, **kwargs):
        exc = self.assertRaises(rpc_dispatcher.ExpectedException,
                                func, *args, **kwargs)
        self.assertEqual(exception, exc.exc_info[0])
        return str(exc.exc_info[1])

    # Who can have a name

    def test_two_projects(self):
        self.assertEqual(self.private_pool.id, self.create(A).pool_id)
        self.create(B)
        self.create('project-c', name='sub.' + NAME)
        self.create('project-c', name='internal.example.')
        self.create(B, name='x.internal.example.')

    def test_project_and_router_of_another_project(self):
        self.create(A)
        self.create(B, self.r3)

    def test_two_routers_of_a_project(self):
        self.create(A, self.r1)
        self.create(A, self.r2)

    def test_same_router_twice(self):
        first = self.create(A, self.r1)
        self.assertIn(first.id, self.refused(
            exceptions.DuplicateZone, self.create, A, self.r1))

    def test_same_project_twice(self):
        first = self.create(A)
        self.assertIn(first.id, self.refused(
            exceptions.DuplicateZone, self.create, A))

    def test_project_then_router(self):
        first = self.create(A)
        message = self.refused(
            exceptions.DuplicateZone, self.create, A, self.r1)
        self.assertIn(first.id, message)
        self.assertIn('all routers', message)

    def test_router_then_project(self):
        first = self.create(A, self.r1)
        message = self.refused(exceptions.DuplicateZone, self.create, A)
        self.assertIn(first.id, message)
        self.assertIn(self.r1, message)

    def test_two_private_pools_are_one_namespace(self):
        other = self.new_pool('private2', 'private')
        self.config(private_pool_ids=[self.private_pool.id, other.id],
                    group='service:central')
        self.config(scheduler_filters=['pool_id_attribute'],
                    group='service:central')
        self.create_zone(context=self.context_of(A), name=NAME,
                         attributes={'pool_id': self.private_pool.id})
        self.refused(exceptions.DuplicateZone, self.create_zone,
                     context=self.context_of(A), name=NAME,
                     attributes={'pool_id': other.id})

    def test_name_is_free_after_delete(self):
        zone = self.create(A, self.r1)
        self.central_service.delete_zone(self.context_of(A), zone.id)
        self.storage.delete_zone(self.context_of(A), zone.id)
        self.create(A)

    def test_database_refuses_two_in_one_scope(self):
        # What is left if two central services do not share their lock.
        values = {'name': NAME, 'email': 'a@example.org', 'type': 'PRIMARY',
                  'pool_id': self.private_pool.id}
        for scope in (A, B, self.r1):
            self.storage.create_zone(
                self.admin_context, objects.Zone.from_dict(
                    dict(values, tenant_id=A)), scope=scope)
        self.assertRaises(
            exceptions.DuplicateZone, self.storage.create_zone,
            self.admin_context, objects.Zone.from_dict(
                dict(values, tenant_id=A)), scope=self.r1)

    def test_scope_is_stored(self):
        for args, scope in (((A, self.r1), self.r1), ((B,), B)):
            zone = self.create(*args)
            self.assertEqual([zone.id], [z.id for z in self.storage.find_zones(
                self.get_admin_context(all_tenants=True), {'scope': scope})])

    # Parents and children

    def test_parent_is_in_the_same_scope(self):
        self.create(B)
        self.create(A, self.r1)
        parent = self.create(A, self.r2)
        child = self.create(A, self.r2, name='dev.' + NAME)
        self.assertEqual(parent.id, child.parent_zone_id)
        # Other networks of the project see the project's zone only, so it can
        # still have records below the name of the router's zone.
        wide = self.create(A, name='wide.internal.')
        narrow = self.create(A, self.r1, name='dev.wide.internal.')
        self.assertIsNone(narrow.parent_zone_id)
        self.create_recordset(wide, name='x.dev.wide.internal.',
                              context=self.context_of(A))

    def test_child_before_parent(self):
        child = self.create(A, self.r1, name='dev.' + NAME)
        other = self.create(B, name='dev.' + NAME)
        parent = self.create(A, self.r1)
        self.assertEqual(parent.id, self.storage.get_zone(
            self.context_of(A), child.id).parent_zone_id)
        self.assertIsNone(self.storage.get_zone(
            self.context_of(B), other.id).parent_zone_id)

    # The router

    def test_router_of_another_project(self):
        theirs = self.refused(exceptions.BadRequest, self.create, A, self.r3)
        nobodys = uuidutils.generate_uuid()
        unknown = self.refused(exceptions.BadRequest, self.create, A, nobodys)
        # Nothing tells whether the router exists.
        self.assertEqual(theirs, unknown.replace(nobodys, self.r3))

    def test_unknown_router(self):
        self.refused(exceptions.BadRequest, self.create, A,
                     uuidutils.generate_uuid())
        self.refused(exceptions.BadRequest, self.create, A, 'no-uuid')

    def test_router_id_has_one_spelling(self):
        # Databases compare without case, Parallax does not.
        self.refused(exceptions.BadRequest, self.create, A, self.r1.upper())

    def test_router_with_a_public_zone(self):
        self.config(scheduler_filters=['pool_id_attribute'],
                    group='service:central')
        self.refused(exceptions.BadRequest, self.create, A, self.r1,
                     private=False,
                     pool_id=designate.tests.functional.default_pool_id)

    def test_private_zone_never_gets_into_a_public_pool(self):
        # A pool without attributes matches every request.
        self.default_pool.attributes = objects.PoolAttributeList()
        self.storage.update_pool(self.admin_context, self.default_pool)
        self.refused(exceptions.BadRequest, self.create, A)

    def test_names_the_backend_serves(self):
        self.config(private_zone_suffixes=['internal.', 'Corp.Example'],
                    group='service:central')
        for name in ('a.internal.', 'a.b.INTERNAL.', 'x.corp.example.'):
            self.assertEqual(self.private_pool.id,
                             self.create(A, name=name).pool_id)
        for name in ('a.example.', 'a.xinternal.',
                     'internal.example.'):
            message = self.refused(exceptions.BadRequest, self.create, A,
                                   name=name)
            self.assertIn('below internal. or corp.example.', message)
        # Public zones are not limited.
        self.create(A, name='a.example.', private=False)

    def test_only_primary_zones(self):
        # mdns looks for the zone of a NOTIFY by its name in all pools, so a
        # secondary private zone would get those for somebody else's.
        self.refused(exceptions.BadRequest, self.create_zone,
                     context=self.context_of(A), name=NAME, type='SECONDARY',
                     attributes={'visibility': 'private'},
                     masters=[{'host': '192.0.2.9', 'port': 53}])

    # What cannot change

    def test_scope_cannot_change(self):
        context = self.context_of(A)
        for zone, router in ((self.create(A, self.r1), self.r2),
                             (self.create(A, self.r2), None),
                             (self.create(A, name='all.internal.'), self.r1)):
            zone = self.central_service.get_zone(context, zone.id)
            attrs = {'visibility': 'private'}
            if router:
                attrs['router_id'] = router
            zone.attributes = objects.ZoneAttributeList.from_dict(attrs)
            self.refused(exceptions.BadRequest,
                         self.central_service.update_zone, context, zone)

    def test_other_changes_are_possible(self):
        context = self.context_of(A)
        zone = self.central_service.get_zone(
            context, self.create(A, self.r1).id)
        zone.ttl = 1234
        self.assertEqual(
            1234, self.central_service.update_zone(context, zone).ttl)

    def test_transfer(self):
        zone = self.create(A)
        self.refused(exceptions.BadRequest, self.create_zone_transfer_request,
                     zone, context=self.context_of(A))
        # A request from before the pool was made a private one.
        self.config(private_pool_ids=[], group='service:central')
        request = self.create_zone_transfer_request(
            zone, context=self.context_of(A))
        self.config(private_pool_ids=[self.private_pool.id],
                    group='service:central')
        self.refused(exceptions.BadRequest, self.create_zone_transfer_accept,
                     request, context=self.context_of(B))
        self.assertEqual(A, self.storage.get_zone(
            self.context_of(A), zone.id).tenant_id)

    def test_pool_move(self):
        private, public = self.create(A), self.create(
            A, name='a.example.', private=False)
        for zone, pool in ((private, self.default_pool),
                           (public, self.private_pool)):
            self.refused(exceptions.BadRequest,
                         self.central_service.pool_move_zone,
                         self.context_of(A), zone.id, pool.id)
        self.refused(exceptions.BadRequest,
                     self.central_service.pool_move_zone,
                     self.context_of(A), private.id)

    # Public zones

    def test_public_zones_stay_unique(self):
        self.create(A, name='a.example.', private=False)
        self.refused(exceptions.DuplicateZone, self.create, B,
                     name='a.example.', private=False)
        self.refused(exceptions.IllegalChildZone, self.create, B,
                     name='b.a.example.', private=False)
        self.create(A, name='b.c.example.', private=False)
        self.refused(exceptions.IllegalParentZone, self.create, B,
                     name='c.example.', private=False)

    def test_public_and_private_do_not_meet(self):
        for first, second, name in ((True, False, 'a.example.'),
                                    (False, True, 'b.example.')):
            self.create(A, name=name, private=first)
            self.create(B, name=name, private=second)
            self.create(B, name='sub.' + name, private=second)

    def test_off_by_default(self):
        self.config(private_pool_ids=[], group='service:central')
        self.create(A)
        self.refused(exceptions.DuplicateZone, self.create, B)
        self.refused(exceptions.NoValidPoolFound, self.create, A, self.r1,
                     name='x.internal.')
