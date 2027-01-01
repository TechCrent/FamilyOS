"""The (i) texts for businesses, properties and shares: short, plain English, one example each. One list serves the phone, the
family web and the console, so they never differ. Users read "business" and "property", never anything else."""

INFO = [
    {"key": "business_private", "title": "A private business",
     "what": "A business that is yours alone. You run it, and nobody else in the family can see it, not even the console.",
     "when": "Choose this for a business you want to keep to yourself, or one you are not ready to share.",
     "when_not": "Don't choose it if the family owns the business together, or if others need to help run it without you adding them.",
     "example": "Your own shop that you run on the side."},
    {"key": "business_family", "title": "A family business",
     "what": "A business the family can see. An approver checks it is real before it shows to everyone.",
     "when": "Choose this when the family owns the business, or wants to know about it.",
     "when_not": "Don't choose it for something you want to keep private. You can ask to make a private one a family one later.",
     "example": "The family farm, or a shop the family runs together."},
    {"key": "property_private", "title": "A private property",
     "what": "A property that is yours alone. Nobody else in the family sees it, not even the console.",
     "when": "Choose this for a house, land or building that you own on your own.",
     "when_not": "Don't choose it for family land or a building the family shares.",
     "example": "A plot you bought in your own name."},
    {"key": "property_family", "title": "A family property",
     "what": "A property that belongs to the family. Everyone sees that it exists. Amounts stay hidden unless you are allowed to see them.",
     "when": "Choose this for land or buildings the family owns together.",
     "when_not": "Don't choose it for a property that belongs to one person only.",
     "example": "The family house in the village."},
    {"key": "property_business", "title": "A property of a business",
     "what": "A property that belongs to a business. It is private or family exactly as the business is.",
     "when": "Choose this when a business owns the building, such as a hotel or a shop.",
     "when_not": "Don't choose it if a person or the family owns the property, and the business only uses it.",
     "example": "The building a hotel stands in."},
    {"key": "share", "title": "A share",
     "what": "A share is money or value you put in, shown with proof. Everyone who is named confirms it.",
     "when": "Add a share when you paid for part of a business or property.",
     "when_not": "Don't add a share for work you did or for looking after it. That is a role.",
     "example": "You paid 20,000 towards the family shop."},
    {"key": "role", "title": "A role",
     "what": "A role says who looks after a business or property. It does not give anyone money or a say in the family's decisions.",
     "when": "Add a role for someone who runs it, keeps the records or collects the rent.",
     "when_not": "Don't use a role to record money someone put in. That is a share.",
     "example": "Ama collects the rent on the family house."},
    {"key": "investment", "title": "An investment",
     "what": "Money you put into something to get more back later, such as another business or a savings plan.",
     "when": "Record one when you put money in and expect it back with a return.",
     "when_not": "Don't use it for everyday spending, or for a loan to a person.",
     "example": "You put 5,000 into a cousin's bakery for a share of its profit."},
]


def info_list() -> list[dict]:
    return [dict(row) for row in INFO]
