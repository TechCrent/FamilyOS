"""Family stories and archive items for the dev family."""

from apps.departments.families.models import ArchiveItem, HistoricalAccount
from apps.departments.families.services import add_account, add_item

STORIES = [
    ("kojo", "The first shop", "Efua Mensah", "Grandfather opened the shop with one table and a borrowed scale. On the first day he sold "
     "nothing but salt. By the end of the month people came from the next street to talk as much as to buy, and he kept a "
     "bench by the door for them."),
    ("abena", "The long walk to school", "Abena Appiah", "We left before sunrise with our sandals in our hands to save them. My brother told the "
     "same story every morning and changed the ending, so nobody ever wanted to be late."),
    ("yaw", "How the family choir began", "Akosua Owusu", "There were five of us and one hymn book. Yaw could not read music, so he learned every "
     "part by ear and taught it back to the rest of us in the kitchen."),
]
ITEMS = [
    ("photograph", "The shop on market day", "kojo", "About 1948", "A print from the front room, scanned."),
    ("letter", "Letter home from Akosua", "akosua", "1957", "Two pages, about the journey and the new house."),
    ("oral_history", "Abena remembers the choir", "abena", "2004", "Notes from an afternoon of talking."),
]


def seed_stories(world) -> None:
    for key, title, narrator, words in STORIES:
        if not HistoricalAccount.objects.filter(family_group=world.family, title=title).exists():
            add_account(account=world.ada, fg=world.family, data={
                "person_id": str(world.people[key].id), "title": title, "narrator": narrator, "text": words, "source": "Told at a family lunch"})
    for category, title, key, when, about in ITEMS:
        if not ArchiveItem.objects.filter(family_group=world.family, title=title).exists():
            add_item(account=world.ada, fg=world.family, data={
                "category": category, "title": title, "description": about, "date_text": when, "people_ids": [str(world.people[key].id)]})
