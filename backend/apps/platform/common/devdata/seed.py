"""Fill the database with the synthetic family. Does not delete anything."""

from django.db import transaction

from .care import seed_care
from .catalogues import restore_system_catalogues
from .family import seed_family
from .holdings import seed_holdings
from .money import seed_money
from .people import seed_people
from .stories import seed_stories
from .system import seed_governance, seed_personal_and_system
from .today import seed_today


class World:
    def __init__(self):
        self.family = None
        self.branches = {}
        self.people = {}
        self.ada = None
        self.kwame = None
        self.console = None
        self.house = None
        self.plot = None
        self.business = None


@transaction.atomic
def seed_all() -> World:
    restore_system_catalogues()
    world = World()
    seed_family(world)
    seed_stories(world)
    seed_holdings(world)
    seed_money(world)
    seed_care(world)
    seed_people(world)
    seed_today(world)
    seed_governance(world)
    seed_personal_and_system(world)
    return world
