"""Ability scores for matching malformed imports only, in STR DEX CON INT WIS CHA order.

Adapted from the System Reference Document 5.1 by Wizards of the Coast LLC,
https://dnd.wizards.com/resources/systems-reference-document
licensed under CC BY 4.0, https://creativecommons.org/licenses/by/4.0/
Numbers at right are pages in the repository copy of SRD_CC_v5.1.pdf.
Each stat block matched the imported monster name, physical scores and all
six printed modifiers. No runtime PDF dependency or writes to user records.
"""

ABILITIES = ("Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma")

SCORES = {
    "Acolyte": (10, 10, 10, 10, 14, 11),  # 395
    "Adult Silver Dragon": (27, 10, 25, 16, 13, 21),  # 302
    "Air Elemental": (14, 20, 14, 6, 10, 6),  # 306
    "Ancient Silver Dragon": (30, 10, 29, 18, 15, 23),  # 301
    "Androsphinx": (22, 10, 20, 16, 18, 23),  # 347
    "Ape": (16, 14, 14, 6, 12, 7),  # 366
    "Archmage": (10, 14, 12, 20, 15, 16),  # 395
    "Assassin": (11, 16, 14, 13, 11, 10),  # 396
    "Awakened Shrub": (3, 8, 11, 10, 10, 6),  # 366
    "Awakened Tree": (19, 6, 15, 10, 10, 7),  # 366
    "Axe Beak": (14, 12, 12, 2, 10, 5),  # 367
    "Baboon": (8, 14, 11, 4, 12, 6),  # 367
    "Badger": (4, 11, 12, 2, 12, 5),  # 367
    "Bandit": (11, 12, 12, 10, 10, 10),  # 396
    "Bandit Captain": (15, 16, 14, 14, 11, 14),  # 397
    "Bat": (2, 15, 8, 2, 12, 4),  # 367
    "Berserker": (16, 12, 17, 9, 11, 9),  # 397
    "Black Bear": (15, 10, 14, 2, 12, 7),  # 367
    "Black Pudding": (16, 5, 16, 1, 6, 1),  # 337
    "Blink Dog": (12, 17, 12, 10, 13, 11),  # 368
    "Blood Hawk": (6, 14, 10, 3, 14, 5),  # 368
    "Boar": (13, 11, 12, 2, 9, 5),  # 368
    "Brown Bear": (19, 10, 16, 2, 13, 7),  # 369
    "Camel": (16, 8, 14, 2, 8, 5),  # 369
    "Cat": (3, 15, 10, 3, 12, 7),  # 369
    "Clay Golem": (20, 9, 18, 3, 8, 1),  # 315
    "Cloud Giant": (27, 10, 22, 12, 16, 16),  # 312
    "Commoner": (10, 10, 10, 10, 10, 10),  # 398
    "Constrictor Snake": (15, 14, 12, 1, 10, 3),  # 369
    "Crab": (2, 11, 10, 1, 8, 2),  # 370
    "Crocodile": (15, 10, 13, 2, 10, 5),  # 370
    "Cult Fanatic": (11, 14, 12, 10, 13, 14),  # 398
    "Cultist": (11, 12, 10, 10, 11, 10),  # 398
    "Death Dog": (15, 14, 14, 3, 13, 6),  # 370
    "Deer": (11, 16, 11, 2, 14, 5),  # 371
    "Dire Wolf": (17, 15, 15, 3, 12, 7),  # 371
    "Djinni": (21, 15, 22, 15, 16, 20),  # 310
    "Draft Horse": (18, 10, 12, 2, 11, 7),  # 371
    "Dragon Turtle": (25, 10, 20, 10, 12, 12),  # 303
    "Drider": (16, 16, 18, 13, 14, 12),  # 304
    "Druid": (10, 12, 13, 12, 15, 11),  # 399
    "Dryad": (10, 12, 11, 14, 15, 18),  # 304
    "Duergar": (14, 11, 14, 11, 10, 9),  # 305
    "Dust Mephit": (5, 14, 10, 9, 11, 10),  # 330
    "Eagle": (6, 15, 10, 2, 14, 7),  # 371
    "Earth Elemental": (20, 8, 20, 5, 10, 5),  # 306
    "Efreeti": (22, 12, 24, 16, 15, 16),  # 310
    "Elephant": (22, 9, 17, 3, 11, 6),  # 371
    "Elk": (16, 10, 12, 2, 10, 6),  # 372
    "Ettercap": (14, 15, 13, 7, 12, 8),  # 308
    "Ettin": (21, 8, 17, 6, 10, 8),  # 308
    "Fire Elemental": (10, 17, 16, 6, 10, 7),  # 306
    "Fire Giant": (25, 9, 23, 10, 14, 13),  # 312
    "Flesh Golem": (19, 9, 18, 6, 10, 5),  # 316
    "Flying Snake": (4, 18, 11, 2, 12, 5),  # 372
    "Frog": (1, 13, 8, 1, 8, 3),  # 372
    "Frost Giant": (23, 9, 21, 9, 10, 12),  # 313
    "Gargoyle": (15, 11, 16, 6, 11, 7),  # 309
    "Gelatinous Cube": (14, 3, 20, 1, 6, 1),  # 337
    "Ghast": (16, 17, 10, 11, 10, 8),  # 311
    "Ghost": (7, 13, 10, 10, 12, 17),  # 311
    "Ghoul": (13, 15, 10, 7, 10, 6),  # 312
    "Giant Ape": (23, 14, 18, 7, 12, 7),  # 373
    "Giant Badger": (13, 10, 15, 2, 12, 5),  # 373
    "Giant Bat": (15, 16, 11, 2, 12, 6),  # 373
    "Giant Boar": (17, 10, 16, 2, 7, 5),  # 373
    "Giant Centipede": (5, 14, 12, 1, 7, 3),  # 374
    "Giant Constrictor Snake": (19, 14, 12, 1, 10, 3),  # 374
    "Giant Crab": (13, 15, 11, 1, 9, 3),  # 374
    "Giant Crocodile": (21, 9, 17, 2, 10, 7),  # 374
    "Giant Eagle": (16, 17, 13, 8, 14, 10),  # 375
    "Giant Elk": (19, 16, 14, 7, 14, 10),  # 375
    "Giant Fire Beetle": (8, 10, 12, 1, 7, 3),  # 375
    "Giant Frog": (12, 13, 11, 2, 10, 3),  # 376
    "Giant Goat": (17, 11, 12, 3, 12, 6),  # 376
    "Giant Hyena": (16, 14, 14, 2, 12, 7),  # 376
    "Giant Lizard": (15, 12, 13, 2, 10, 5),  # 377
    "Giant Octopus": (17, 13, 13, 4, 10, 4),  # 377
    "Giant Owl": (13, 15, 12, 8, 13, 10),  # 377
    "Giant Poisonous Snake": (10, 18, 13, 2, 10, 3),  # 378
    "Giant Rat": (7, 15, 11, 2, 10, 4),  # 378
    "Giant Scorpion": (15, 13, 15, 1, 9, 3),  # 378
    "Giant Sea Horse": (12, 15, 11, 2, 12, 5),  # 378
    "Giant Shark": (23, 11, 21, 1, 10, 5),  # 379
    "Giant Spider": (14, 16, 12, 2, 11, 4),  # 379
    "Giant Toad": (15, 13, 13, 2, 10, 3),  # 380
    "Giant Vulture": (15, 10, 15, 6, 12, 7),  # 380
    "Giant Wasp": (10, 14, 10, 1, 10, 3),  # 380
    "Giant Weasel": (11, 16, 10, 4, 12, 5),  # 381
    "Giant Wolf Spider": (12, 16, 13, 3, 12, 4),  # 381
    "Gibbering Mouther": (10, 8, 16, 3, 10, 6),  # 314
    "Gladiator": (18, 15, 16, 10, 12, 15),  # 399
    "Gnoll": (14, 12, 11, 6, 10, 7),  # 314
    "Goat": (12, 10, 11, 2, 10, 5),  # 381
    "Goblin": (8, 14, 10, 10, 8, 8),  # 315
    "Gorgon": (20, 11, 18, 2, 12, 7),  # 317
    "Gray Ooze": (12, 6, 16, 1, 6, 2),  # 338
    "Green Hag": (18, 12, 16, 13, 14, 14),  # 319
    "Grick": (14, 14, 11, 3, 14, 5),  # 318
    "Griffon": (18, 15, 16, 2, 13, 8),  # 318
    "Grimlock": (16, 12, 12, 9, 8, 6),  # 318
    "Guard": (13, 12, 12, 10, 11, 10),  # 399
    "Guardian Naga": (19, 18, 16, 16, 19, 18),  # 335
    "Gynosphinx": (18, 15, 16, 18, 18, 18),  # 348
    "Harpy": (12, 13, 12, 7, 10, 13),  # 321
    "Hawk": (5, 16, 8, 2, 14, 6),  # 382
    "Hell Hound": (17, 12, 14, 6, 13, 6),  # 322
    "Hill Giant": (21, 8, 19, 5, 9, 6),  # 313
    "Hippogriff": (17, 13, 13, 2, 12, 8),  # 322
    "Hobgoblin": (13, 12, 12, 10, 10, 9),  # 322
    "Homunculus": (4, 15, 11, 10, 10, 7),  # 322
    "Hunter Shark": (18, 13, 15, 1, 10, 4),  # 382
    "Hydra": (20, 12, 20, 2, 10, 7),  # 323
    "Hyena": (11, 13, 12, 2, 12, 5),  # 382
    "Ice Mephit": (7, 13, 10, 9, 11, 12),  # 331
    "Invisible Stalker": (16, 19, 14, 10, 15, 11),  # 323
    "Iron Golem": (24, 9, 20, 3, 11, 1),  # 317
    "Jackal": (8, 15, 11, 3, 12, 6),  # 382
    "Killer Whale": (19, 10, 13, 3, 12, 7),  # 383
    "Knight": (16, 11, 14, 11, 11, 15),  # 400
    "Kobold": (7, 15, 9, 8, 7, 8),  # 324
    "Kraken": (30, 11, 25, 22, 18, 20),  # 324
    "Lamia": (16, 13, 15, 14, 15, 16),  # 325
    "Lich": (11, 16, 16, 20, 14, 16),  # 325
    "Lion": (17, 15, 13, 3, 12, 8),  # 383
    "Lizard": (2, 11, 10, 1, 8, 3),  # 383
    "Lizardfolk": (15, 10, 13, 7, 12, 7),  # 326
    "Mage": (9, 14, 11, 17, 12, 11),  # 400
    "Magma Mephit": (8, 12, 12, 7, 10, 10),  # 331
    "Magmin": (7, 15, 12, 8, 11, 10),  # 329
    "Mammoth": (24, 9, 21, 3, 11, 6),  # 384
    "Manticore": (17, 16, 17, 7, 12, 8),  # 329
    "Mastiff": (13, 14, 12, 3, 12, 7),  # 384
    "Medusa": (10, 15, 16, 12, 13, 15),  # 330
    "Merfolk": (10, 13, 12, 11, 11, 12),  # 332
    "Merrow": (18, 10, 15, 8, 10, 9),  # 332
    "Mimic": (17, 12, 15, 5, 13, 8),  # 332
    "Minotaur": (18, 11, 16, 6, 16, 9),  # 333
    "Minotaur Skeleton": (18, 11, 15, 6, 8, 5),  # 346
    "Mule": (14, 10, 13, 2, 10, 5),  # 384
    "Mummy": (16, 8, 15, 6, 10, 12),  # 333
    "Mummy Lord": (18, 10, 17, 11, 18, 16),  # 334
    "Night Hag": (18, 15, 16, 16, 14, 16),  # 319
    "Nightmare": (18, 15, 16, 10, 13, 15),  # 336
    "Noble": (11, 12, 11, 12, 14, 16),  # 401
    "Ochre Jelly": (15, 6, 14, 2, 6, 1),  # 338
    "Octopus": (4, 15, 11, 3, 10, 4),  # 385
    "Ogre": (19, 8, 16, 5, 7, 7),  # 336
    "Ogre Zombie": (19, 6, 18, 3, 6, 5),  # 357
    "Oni": (19, 11, 16, 14, 12, 15),  # 336
    "Orc": (16, 12, 16, 7, 11, 10),  # 339
    "Otyugh": (16, 11, 19, 6, 13, 6),  # 339
    "Owl": (3, 13, 8, 2, 12, 7),  # 385
    "Owlbear": (20, 12, 17, 3, 12, 7),  # 340
    "Panther": (14, 15, 10, 3, 14, 7),  # 385
    "Pegasus": (18, 15, 16, 10, 15, 13),  # 340
    "Phase Spider": (15, 15, 12, 6, 10, 6),  # 385
    "Poisonous Snake": (2, 16, 11, 1, 10, 3),  # 386
    "Polar Bear": (20, 10, 16, 2, 13, 7),  # 386
    "Pony": (15, 10, 13, 2, 11, 7),  # 386
    "Priest": (10, 10, 12, 13, 16, 13),  # 401
    "Pseudodragon": (6, 15, 13, 10, 12, 10),  # 340
    "Purple Worm": (28, 7, 22, 1, 8, 4),  # 340
    "Quipper": (2, 16, 9, 1, 7, 2),  # 387
    "Rakshasa": (14, 17, 18, 13, 16, 20),  # 341
    "Rat": (2, 11, 9, 2, 10, 4),  # 387
    "Raven": (2, 14, 8, 2, 12, 6),  # 387
    "Reef Shark": (14, 13, 13, 1, 10, 4),  # 387
    "Remorhaz": (24, 13, 21, 4, 10, 5),  # 341
    "Rhinoceros": (21, 8, 15, 2, 12, 6),  # 388
    "Riding Horse": (16, 10, 12, 2, 11, 7),  # 388
    "Roc": (28, 10, 20, 3, 10, 9),  # 342
    "Roper": (18, 8, 17, 7, 16, 6),  # 342
    "Rust Monster": (13, 12, 13, 2, 13, 6),  # 343
    "Sahuagin": (13, 11, 12, 12, 13, 9),  # 343
    "Salamander": (18, 14, 15, 11, 10, 12),  # 344
    "Satyr": (12, 16, 11, 12, 10, 14),  # 344
    "Scorpion": (2, 11, 8, 1, 8, 2),  # 388
    "Scout": (11, 14, 12, 11, 13, 11),  # 401
    "Sea Hag": (16, 13, 16, 12, 12, 13),  # 320
    "Sea Horse": (1, 12, 8, 1, 10, 2),  # 389
    "Shadow": (6, 14, 13, 6, 10, 8),  # 344
    "Shambling Mound": (18, 8, 16, 5, 10, 5),  # 345
    "Shield Guardian": (18, 8, 18, 7, 10, 3),  # 345
    "Shrieker": (1, 1, 10, 1, 3, 1),  # 309
    "Silver Dragon Wyrmling": (19, 10, 17, 12, 11, 15),  # 303
    "Skeleton": (10, 14, 15, 6, 8, 5),  # 346
    "Specter": (1, 14, 11, 10, 10, 11),  # 346
    "Spider": (2, 14, 8, 1, 10, 2),  # 389
    "Spirit Naga": (18, 17, 14, 16, 15, 16),  # 335
    "Sprite": (3, 18, 10, 14, 13, 11),  # 348
    "Spy": (10, 15, 10, 12, 14, 16),  # 402
    "Steam Mephit": (5, 11, 10, 11, 10, 12),  # 332
    "Stirge": (4, 16, 11, 2, 8, 6),  # 349
    "Stone Giant": (23, 15, 20, 10, 12, 9),  # 313
    "Stone Golem": (22, 9, 20, 3, 11, 1),  # 317
    "Storm Giant": (29, 14, 20, 16, 18, 18),  # 313
    "Swarm of Bats": (5, 15, 10, 2, 12, 4),  # 389
    "Swarm of Insects": (3, 13, 10, 1, 7, 1),  # 390
    "Swarm of Poisonous Snakes": (8, 18, 11, 1, 10, 3),  # 390
    "Swarm of Quippers": (13, 16, 9, 1, 7, 2),  # 390
    "Swarm of Rats": (9, 11, 9, 2, 10, 3),  # 391
    "Swarm of Ravens": (6, 14, 8, 3, 12, 6),  # 391
    "Tarrasque": (30, 11, 30, 3, 11, 11),  # 350
    "Thug": (15, 11, 14, 10, 10, 11),  # 402
    "Tiger": (17, 15, 14, 3, 12, 8),  # 391
    "Treant": (23, 8, 21, 12, 16, 12),  # 351
    "Tribal Warrior": (13, 11, 12, 8, 11, 8),  # 403
    "Troll": (18, 13, 20, 7, 9, 7),  # 351
    "Unicorn": (18, 14, 15, 11, 17, 16),  # 351
    "Vampire": (18, 18, 18, 17, 15, 18),  # 352
    "Vampire Spawn": (16, 16, 16, 11, 10, 12),  # 354
    "Veteran": (16, 13, 14, 10, 11, 10),  # 403
    "Violet Fungus": (3, 1, 10, 1, 3, 1),  # 309
    "Vulture": (7, 10, 13, 2, 12, 4),  # 392
    "Warhorse": (18, 12, 13, 2, 12, 7),  # 392
    "Warhorse Skeleton": (18, 12, 15, 2, 8, 5),  # 346
    "Water Elemental": (18, 14, 18, 5, 10, 8),  # 307
    "Weasel": (3, 16, 8, 2, 12, 3),  # 392
    "Werebear": (19, 10, 17, 11, 12, 12),  # 327
    "Wereboar": (17, 10, 15, 10, 11, 8),  # 327
    "Wererat": (10, 15, 12, 11, 10, 8),  # 327
    "Weretiger": (17, 15, 16, 10, 13, 11),  # 328
    "Werewolf": (15, 13, 14, 10, 11, 10),  # 329
    "Wight": (15, 14, 16, 10, 13, 15),  # 354
    "Winter Wolf": (18, 13, 14, 7, 12, 8),  # 392
    "Wolf": (12, 15, 12, 3, 12, 6),  # 393
    "Worg": (16, 13, 13, 7, 11, 8),  # 393
    "Wraith": (6, 16, 16, 12, 14, 15),  # 355
    "Wyvern": (19, 10, 16, 5, 12, 6),  # 356
    "Xorn": (17, 10, 22, 11, 10, 11),  # 356
    "Young Silver Dragon": (23, 10, 21, 14, 11, 19),  # 303
    "Zombie": (13, 6, 16, 3, 6, 5),  # 356
}


def combat_scores(name, record):
    """Preserve custom edits. Only the exact historical parser output is replaced."""
    saved = record["modDict"]
    scores = SCORES.get(name)
    if not scores or record.get("userGenerated") or record.get("name", name) != name:
        return saved
    # The importer took the first six unsigned numbers in the ability row,
    # including three modifiers, losing INT/WIS/CHA entirely.
    malformed = [n for score in scores[:3] for n in (score, abs((score - 10) // 2))]
    if saved != dict(zip(ABILITIES, malformed)):
        return saved
    return dict(zip(ABILITIES, scores))


# Combat subset of the SRD cited above. The legacy importer substituted 1d6 + 0.
# Each value is hit bonus, reach/range, dice count, die size, bonus and damage type.
WEAPONS = {
    "Adult Silver Dragon": {  # 302
        "Bite": (13, 10, 2, 10, 8, "Piercing"),
        "Claw": (13, 5, 2, 6, 8, "Slashing"),
        "Tail": (13, 15, 2, 8, 8, "Bludgeoning"),
    },
    "Fire Elemental": {"Touch": (6, 5, 2, 6, 3, "Fire")},  # 307
    "Fire Giant": {
        "Greatsword": (11, 10, 6, 6, 7, "Slashing"),
        "Rock": (11, 60, 4, 10, 7, "Bludgeoning"),
    },  # 313
    "Ghoul": {"Bite": (2, 5, 2, 6, 2, "Piercing"), "Claws": (4, 5, 2, 4, 2, "Slashing")},  # 312
    "Goblin": {"Scimitar": (4, 5, 1, 6, 2, "Slashing"), "Shortbow": (4, 80, 1, 6, 2, "Piercing")},  # 315
    "Mage": {"Dagger": (5, 20, 1, 4, 2, "Piercing")},  # 400
    "Ogre": {"Greatclub": (6, 5, 2, 8, 4, "Bludgeoning"), "Javelin": (6, 30, 2, 6, 4, "Piercing")},  # 336
    "Orc": {"Greataxe": (5, 5, 1, 12, 3, "Slashing"), "Javelin": (5, 30, 1, 6, 3, "Piercing")},  # 339
    "Veteran": {
        "Longsword": (5, 5, 1, 8, 3, "Slashing"),
        "Shortsword": (5, 5, 1, 6, 3, "Piercing"),
        "Heavy Crossbow": (3, 100, 1, 10, 1, "Piercing"),
    },  # 403
    "Wight": {
        "Life Drain": (4, 5, 1, 6, 2, "Necrotic"),
        "Longsword": (4, 5, 1, 8, 2, "Slashing"),
        "Longbow": (4, 150, 1, 8, 2, "Piercing"),
    },  # 354–355
}
SEQUENCES = {
    "Adult Silver Dragon": {"Claw": ("Bite", "Claw", "Claw")},
    "Veteran": {"Longsword": ("Longsword", "Longsword", "Shortsword")},
    "Fire Elemental": {"Touch": ("Touch", "Touch")},
    "Fire Giant": {"Greatsword": ("Greatsword", "Greatsword")},
    "Wight": {
        "Longsword": ("Longsword", "Longsword"),
        "Longbow": ("Longbow", "Longbow"),
        "Life Drain": ("Life Drain", "Longsword"),
    },
}


def restore_weapons(actor, name, data):
    """Limit repair to unchanged placeholder sets, leaving customized rosters alone."""
    from model.weapon import WeaponNew

    if name not in WEAPONS or combat_scores(name, data) == data["modDict"] or data.get("multiAttack"):
        return
    table = WEAPONS[name]
    expected = {"Life Drain"} if name == "Wight" else set(table)
    if {w.name for w in actor.weaponList} != expected or len(actor.weaponList) != len(expected):
        return
    if any(
        (w.attackMod, w.diceCount, w.diceType, w.dmgMod) != (table[w.name][0], [1], [6], 0)
        for w in actor.weaponList
    ):
        return
    actor.weaponList = []
    for key, (hit, reach, count, sides, bonus, kind) in table.items():
        weapon = WeaponNew(key, "Ranged" if reach > 15 else "Melee", reach, hit, [sides], [count], bonus)
        weapon.damage_type = kind
        actor.weaponList.append(weapon)
    actor.attack_sequences = SEQUENCES.get(name, {}).copy()
    actor.multiAttack = {key: len(seq) for key, seq in actor.attack_sequences.items()}
    actor.optRange = min(w.range for w in actor.weaponList) // 5
